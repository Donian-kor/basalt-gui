"""컨트롤러 레이어: 모델(config_io)과 뷰 사이를 Signal로 중재한다.

뷰는 모델을 직접 부르지 않고 컨트롤러의 메서드를 호출한다.
파일 읽기/쓰기, 헬스 체크, 서버 시작/끄기는 QThread 워커에서 돌려 UI를 멈추게 하지 않는다.

Signal 페이로드:
- loaded:  {"cfg": 설정dict, "bom": BOM여부, "backups": 백업 경로 목록,
            "models": 발견된 모델 팩 목록(models/xxx.basalt),
            "profiles": 발견된 프로필 목록(data/profiles/xxx.prof)}
- restored: loaded와 같은 dict
- saved:   (백업 경로, 저장한 설정dict, 변경 내역 문자열 목록)
- health:  상태 문자열("ok"/"down"/"http-500"/"stalled" 등)
- basalt_version: 실행 중 서버(/props) 또는 설치된 엔진(basalt --version)의 버전 문자열
- error:   (종류, 메시지) 튜플. 종류는 "load"/"save"/"restore"/"health"/"start"/"stop"
- busy_changed: 저장/되돌리기/서버 작업 중 여부(bool)
- server_started: {"status": "launched", ...} — 시작 명령을 서브프로세스로 넘긴 직후
- server_stopped: {"status": "stopped"/"already"/"needs_force"/"busy"/"cancelled", ...}
- state_update: /api/state/stream 의 state 프레임(JSON dict). 서버 상태 패널 갱신용
- log_line: /api/logs/stream 의 로그 한 줄(문자열)
- unloaded: POST /v1/unload 결과 dict
- cache_cleared: POST /v1/cache/clear 결과 dict (0.8.0 신설 라우트)
- pricing_saved: POST api/pricing 결과 dict({"status": "ok"/"error", ...})
- totals_reset: POST api/totals-reset 결과 dict({"status": "ok"/"error", ...})
"""

from __future__ import annotations

import copy
import ctypes
import json
import os
import re
import socket
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PySide6.QtCore import QObject, QThread, Signal

from . import bench, config_io
from .bench_worker import BenchWorker


class Worker(QThread):
    """한 작업을 돌리고 결과/오래를 Signal로 돌려주는 워커."""

    done = Signal(object)      # dict/str/tuple 등 파이썬 객체를 그대로 전달
    failed = Signal(str)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self._fn = fn
        self._args = args

    def run(self):
        try:
            self.done.emit(self._fn(*self._args))
        except Exception as e:  # noqa: BLE001 - 워커 예외로 UI가 죽지 않게
            self.failed.emit(str(e))


def _load_payload(path: str) -> dict:
    """설정을 읽고 BOM 여부·백업 목록·모델/프로필 목록을 묶어 돌려준다."""
    cfg, had_bom = config_io.load(path)
    backups = [str(p) for p in config_io.backups(path)]
    # 모델/프로필 상대경로는 Basalt 설치 폴더 기준이다(validate·bench와 동일).
    try:
        models = config_io.list_models(config_io.BASALT_ROOT)
    except Exception:  # noqa: BLE001 - 모델 목록 실패는 로드 실패로 보지 않는다
        models = []
    try:
        profiles = config_io.list_profiles(config_io.BASALT_ROOT)
    except Exception:  # noqa: BLE001 - 프로필 목록 실패는 로드 실패로 보지 않는다
        profiles = []
    return {"cfg": cfg, "bom": had_bom, "backups": backups,
            "models": models, "profiles": profiles}


def _save_payload(path: str, cfg: dict, diff_lines) -> tuple:
    """저장하고 (백업 경로, 저장한 설정 복사본, 변경 내역)을 돌려준다."""
    backup = config_io.save(path, cfg)
    return (backup, copy.deepcopy(cfg), list(diff_lines or []))


def _restore_payload(path: str, backup: str) -> dict:
    """백업으로 되돌리고 loaded와 같은 dict를 돌려준다(현재 파일은 BOM 없이 저장됨)."""
    cfg = config_io.restore(path, backup)
    backups = [str(p) for p in config_io.backups(path)]
    # 모델/프로필 상대경로는 Basalt 설치 폴더 기준이다(validate·bench와 동일).
    try:
        models = config_io.list_models(config_io.BASALT_ROOT)
    except Exception:  # noqa: BLE001 - 모델 목록 실패는 되돌리기 실패로 보지 않는다
        models = []
    try:
        profiles = config_io.list_profiles(config_io.BASALT_ROOT)
    except Exception:  # noqa: BLE001 - 프로필 목록 실패는 되돌리기 실패로 보지 않는다
        profiles = []
    return {"cfg": cfg, "bom": False, "backups": backups,
            "models": models, "profiles": profiles}


# -- 서버 시작/끄기 (기능 2) ------------------------------------------------
# 서버는 항상 설치 폴더(BASALT_ROOT)에서 띄운다. GUI가 어떤 설정 파일을 열고 있든
# 서버가 읽는 것은 기본 설정 파일이다.
#
# 콘솔 창: 서버 콘솔(cmd 창)은 숨기지 않고 보이는 그대로 둔다(수동 배치 실행과 같은
# 모양). CREATE_NEW_CONSOLE로 새 콘솔을 만들고 표준 입출력을 끊지 않아(리다이렉트
# 없음) 서버 로그가 그 창에 그대로 표시된다. 창을 닫으면 서버도 끝난다(배치 실행과
# 동일). GUI를 닫아도 서버는 산다(콘솔 프로세스는 부모 종료와 무관하게 살아남는다).
# 배치는 수동 실행용으로 남아 있다(끄기 로직은 양쪽 모두 인식).
_SERVE_BAT = config_io.BASALT_ROOT / "basalt-serve.bat"

# 실행 중인 서버 관련 프로세스 조회(powershell). $PID(조회 자기 자신)는 제외한다.
_PS_QUERY = "\n".join([
    "$ErrorActionPreference = 'SilentlyContinue'",
    "Get-CimInstance Win32_Process | Where-Object {",
    "  $_.CommandLine -and $_.ProcessId -ne $PID -and (",
    "    $_.CommandLine.ToLower().Contains('basalt-serve.bat') -or",
    r"    $_.CommandLine.ToLower() -match 'basalt\.exe[\" ]*\s+serve' -or",
    r"    $_.CommandLine.ToLower() -match 'basalt\s+serve')",
    "} | Select-Object ProcessId, Name, CommandLine | ConvertTo-Json -Compress",
])


def _ps_processes() -> list[dict]:
    """powershell(CIM)로 프로세스 목록을 조회한다. 10초 타임아웃."""
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_QUERY],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("프로세스 조회(powershell)가 10초 안에 끝나지 않았습니다.") from e
    except OSError as e:
        raise RuntimeError(f"powershell 실행 실패: {e}") from e
    raw = (r.stdout or "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"프로세스 조회 결과를 해석할 수 없습니다: {e}") from e
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    return []


def _find_server_procs() -> dict:
    """{"bat": [cmd/배치 PID...], "serve": [basalt.exe serve PID...]} 조회."""
    out: dict[str, list[int]] = {"bat": [], "serve": []}
    for item in _ps_processes():
        try:
            pid = int(item.get("ProcessId"))
        except (TypeError, ValueError):
            continue
        cl = str(item.get("CommandLine") or "").lower()
        if "basalt-serve.bat" in cl:
            out["bat"].append(pid)
        elif re.search(r"basalt\.exe[\" ]*\s+serve", cl) or re.search(r"basalt\s+serve", cl):
            out["serve"].append(pid)
    return out


def _taskkill(pid: int, force: bool, tree: bool = False) -> tuple[bool, str]:
    """taskkill 한 번. force=False는 /F 없이 WM_CLOSE 요청(점진적, Defender 친화적)."""
    cmd = ["taskkill", "/PID", str(pid)]
    if tree:
        cmd.append("/T")
    if force:
        cmd.append("/F")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=10,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()


def _port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    """TCP 접속이 되면 포트가 살아 있는 것으로 본다(해제 확인용)."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _wait_port_closed(host: str, port: int, timeout: float,
                      cancel_event: threading.Event | None = None,
                      interval: float = 0.2) -> str:
    """포트가 닫히는 순간을 감지할 때까지 timeout 동안 짧게 폴링한다.

    고정 sleep으로 유예 시간을 통째로 기다리면 서버가 이미 꺼진 뒤에도
    GUI가 '실행 중'으로 남는다. 닫힘을 감지하면 즉시 반환해 상태를 바로 반영한다.
    반환: "closed"(닫힘) / "cancelled"(취소 신호) / "open"(시간 초과).
    """
    timeout = max(0.0, float(timeout))
    deadline = time.monotonic() + timeout
    probe_timeout = min(0.5, max(0.05, timeout))
    while True:
        if cancel_event is not None and cancel_event.is_set():
            return "cancelled"
        if not _port_open(host, port, timeout=probe_timeout):
            return "closed"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "open"
        time.sleep(min(interval, remaining))


# -- 서버 콘솔 창 닫기(정상 종료) --------------------------------------------
# taskkill을 /F 없이 실행하면 Windows가 대상 프로세스에 "창 닫기 메시지"를
# 보내지만, 콘솔 프로그램(basalt.exe serve)은 받을 창이 없어 아무 효과가 없다.
# (→ 정상 종료가 항상 실패해 매번 강제종료 확인창이 뜨던 원인)
# GUI가 띄운 서버 콘솔은 제목이 "Basalt 서버"이므로 그 창을 직접 닫는다.
# 창이 닫히면 Windows가 CTRL_CLOSE_EVENT로 서버에 종료 기회를 준다(약 5초).
WM_CLOSE = 0x0010


def _find_console_window(title: str) -> int:
    """제목이 정확히 일치하는 최상위 창 핸들을 찾는다(없으면 0). Windows 전용."""
    if os.name != "nt":
        return 0
    from ctypes import wintypes  # 콘솔 프로그램 아닌 환경 import 오류 방지용 지연 import
    user32 = ctypes.windll.user32
    found: list[int] = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _on_window(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == title:
                found.append(hwnd)
        return True  # True를 반환해야 다음 창을 계속 본다

    user32.EnumWindows(proto(_on_window), 0)
    return found[0] if found else 0


def _close_window(hwnd: int) -> bool:
    """창에 WM_CLOSE를 보낸다(비동기). 전송에 성공하면 True."""
    if not hwnd or os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
    except OSError:
        return False


def _close_server_console() -> bool:
    """'Basalt 서버' 제목의 서버 콘솔 창을 찾아 닫는다(정상 종료 신호).

    창을 찾아 닫기 요청을 보냈으면 True. 창이 없으면 False(배치 수동 실행 등).
    """
    hwnd = _find_console_window(_console_title())
    if not hwnd:
        return False
    return _close_window(hwnd)


def _clean_basalt_version(text) -> str:
    """'basalt 0.7.3'·'v0.7.3' 같은 버전 표시를 숫자만 남긴다."""
    value = str(text or "").strip()
    if value.lower().startswith("basalt "):
        value = value[7:].strip()
    lines = value.splitlines()
    value = lines[0].strip() if lines else ""
    if len(value) > 1 and value[0] in "vV" and value[1].isdigit():
        value = value[1:]
    return value


def _installed_basalt_version() -> str:
    """설치된 엔진 바이너리의 버전을 읽는다(서버가 꺼져 있을 때 사용)."""
    exe = config_io.BASALT_ROOT / "bin" / "basalt"
    if os.name == "nt":
        exe = exe.with_suffix(".exe")
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        run = subprocess.run(
            [str(exe), "--version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=5, **kwargs)
    except Exception:  # noqa: BLE001 - 버전 확인 실패는 기능 오류로 보지 않는다
        return ""
    return _clean_basalt_version(run.stdout or run.stderr)


def _basalt_version_payload(host: str, port: int) -> str:
    """실행 중 서버의 /props 버전을 우선하고, 없으면 설치본 버전을 돌려준다."""
    try:
        req = Request(f"http://{host}:{int(port)}/props",
                      headers={"Accept": "application/json"})
        with urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        if isinstance(data, dict):
            basalt = data.get("basalt")
            if isinstance(basalt, dict):
                version = _clean_basalt_version(basalt.get("version"))
                if version:
                    return version
            version = _clean_basalt_version(data.get("build_info"))
            if version:
                return version
    except Exception:  # noqa: BLE001 - 서버가 없으면 설치본 버전으로 대체한다
        pass
    return _installed_basalt_version()


BASALT_RELEASES_REPO = "jesdga95/basalt"
BASALT_RELEASES_API = (
    f"https://api.github.com/repos/{BASALT_RELEASES_REPO}/releases/latest"
)


def _parse_version_nums(text) -> tuple:
    """'0.11.0' / 'v0.11.0'을 비교 가능한 숫자 튜플로 바꾼다(실패 시 빈 튜플)."""
    cleaned = _clean_basalt_version(text)
    if not cleaned:
        return ()
    parts = []
    for piece in cleaned.replace("-", ".").split("."):
        if not piece:
            break
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            # 숫자가 아닌 조각이 앞에 오면 더 이상 버전으로 보지 않는다.
            if parts:
                break
            return ()
        parts.append(int(digits))
    return tuple(parts)


def _is_newer_version(latest: str, current: str) -> bool:
    """latest가 current보다 새 버전이면 True."""
    latest_nums = _parse_version_nums(latest)
    current_nums = _parse_version_nums(current)
    if not latest_nums or not current_nums:
        return False
    size = max(len(latest_nums), len(current_nums))
    latest_nums = latest_nums + (0,) * (size - len(latest_nums))
    current_nums = current_nums + (0,) * (size - len(current_nums))
    return latest_nums > current_nums


def _latest_basalt_release_payload() -> dict:
    """원본 Basalt 저장소의 최신 릴리즈(latest 배지) 정보를 한 번 조회한다."""
    req = Request(
        BASALT_RELEASES_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "basalt-gui",
        },
    )
    with urlopen(req, timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    if not isinstance(data, dict):
        return {}
    tag = str(data.get("tag_name") or "").strip()
    url = str(data.get("html_url") or "").strip()
    version = _clean_basalt_version(tag)
    if not tag or not url or not version:
        return {}
    return {"tag": tag, "version": version, "url": url}


BASALT_RELEASES_REPO = "jesdga95/basalt"
BASALT_RELEASES_API = (
    f"https://api.github.com/repos/{BASALT_RELEASES_REPO}/releases/latest"
)


def _parse_version_nums(text) -> tuple:
    """'0.11.0' / 'v0.11.0'을 비교 가능한 숫자 튜플로 바꾼다(실패 시 빈 튜플)."""
    cleaned = _clean_basalt_version(text)
    if not cleaned:
        return ()
    parts = []
    for piece in cleaned.replace("-", ".").split("."):
        if not piece:
            break
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            # 숫자가 아닌 조각이 앞에 오면 더 이상 버전으로 보지 않는다.
            if parts:
                break
            return ()
        parts.append(int(digits))
    return tuple(parts)


def _is_newer_version(latest: str, current: str) -> bool:
    """latest가 current보다 새 버전이면 True."""
    latest_nums = _parse_version_nums(latest)
    current_nums = _parse_version_nums(current)
    if not latest_nums or not current_nums:
        return False
    size = max(len(latest_nums), len(current_nums))
    latest_nums = latest_nums + (0,) * (size - len(latest_nums))
    current_nums = current_nums + (0,) * (size - len(current_nums))
    return latest_nums > current_nums


def _latest_basalt_release_payload() -> dict:
    """원본 Basalt 저장소의 최신 릴리즈(latest 배지) 정보를 한 번 조회한다."""
    req = Request(
        BASALT_RELEASES_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "basalt-gui",
        },
    )
    with urlopen(req, timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    if not isinstance(data, dict):
        return {}
    tag = str(data.get("tag_name") or "").strip()
    url = str(data.get("html_url") or "").strip()
    version = _clean_basalt_version(tag)
    if not tag or not url or not version:
        return {}
    return {"tag": tag, "version": version, "url": url}


def _console_title() -> str:
    """서버 콘솔(cmd 창)의 타이틀. 보이는 창에서 무엇인지 바로 알 수 있게 쓴다."""
    return "Basalt 서버"


def _start_command() -> tuple[str, str, int]:
    """서버 시작 명령 구성. (전체 명령줄 문자열, 작업 폴더, creationflags)를 돌려준다.

    cmd 껍데기에 타이틀을 입혀 CREATE_NEW_CONSOLE로 bin\\basalt.exe를 띄운다.
    콘솔 창은 숨기지 않고 보이는 그대로 둔다(수동 배치 실행과 같은 모양).
    GUI를 닫아도 서버는 산다(콘솔 프로세스는 부모 종료와 무관하게 살아남는다).
    작업 폴더는 배치의 `cd /d %~dp0`와 동일하게 BASALT_ROOT이다.

    명령줄은 원시 문자열로 조립한다: list 형식이면 내부 따옴표가 \\\"로 깨져
    cmd가 경로를 잘못 해석한다. /c "..." 형식은 첫·끝 따옴표를 Strip하고
    사이를 그대로 실행하므로 exe 경로에 공백이 있어도 안전하다.
    """
    exe = config_io.BASALT_ROOT / "bin" / "basalt.exe"
    cmdline = (f'cmd.exe /c "title {_console_title()}&& "{exe}" '
               f'serve --config basalt_config.json"')
    flags = subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP
    return (cmdline, str(config_io.BASALT_ROOT), flags)


# -- 서버 상태 스트림(기능 3) ------------------------------------------------
# SSE(Server-Sent Events)는 한 연결로 계속 밀리는 텍스트 프레임이다.
# 프레임 형태: "event: <이름>\n" + "data: <JSON 한 줄>\n" + 빈 줄.
SSE_READ_TIMEOUT = 2.0     # 읽기 타임아웃(초). 이 시간마다 깨어나 중단 신호를 확인한다.
SSE_HEADER_TIMEOUT = 10.0  # 응답 헤더를 기다리는 전체 시간 상한(초). 넘기면 끊긴 것으로 보고 재연결을 센다.
SSE_MAX_RETRIES = 12       # 끊김 시 재연결 횟수 상한(지수 백오프로 늘어난다)
SSE_BACKOFF_MAX = 30.0     # 재연결 대기 상한(초)

# 로그 줄의 경고 등급(뷰의 [경고] 필터 기준). 그 외(info 등)는 전체에서만 본다.
WARN_LEVELS = ("warn", "warning", "error", "critical")


def _sse_headers(api_key: str) -> dict:
    """SSE 요청 헤더. 서버가 키를 요구할 때만 Authorization을 붙인다."""
    headers = {"Accept": "text/event-stream", "Cache-Control": "no-cache"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _format_log_line(item) -> str:
    """로그 항목 dict를 '시간 [등급] 출처: 내용' 한 줄로 만든다(한 줄 문자열)."""
    if not isinstance(item, dict):
        return ""
    msg = str(item.get("msg") or "")
    lvl = str(item.get("lvl") or "info")
    src = str(item.get("src") or "")
    t = item.get("t")
    if isinstance(t, (int, float)) and not isinstance(t, bool):
        stamp = datetime.fromtimestamp(float(t)).strftime("%H:%M:%S")
    else:
        stamp = "--:--:--"
    head = f"{stamp} [{lvl}]"
    return f"{head} {src}: {msg}" if src else f"{head} {msg}"


def _parse_sse_frame(line: str) -> tuple[str, str | None]:
    """SSE 프레임 라인을 파싱한다. (event 이름, data 텍스트 또는 None)

    data가 None이면 data 줄이 아니라는 뜻이다(주석·event·기타 필드).
    빈 data 줄은 ""로 돌려줘 다중 행 data 결합에서 자리(빈 줄)를 지킨다.
    """
    if line.startswith(":"):
        return "", None  # 주석/keep-alive 줄
    field, _, value = line.partition(":")
    if field == "event":
        return value.strip(), None
    elif field == "data":
        # SSE 규칙상 "data: " 뒤의 한 칸 공백은 제외한다.
        return "", value[1:] if value.startswith(" ") else value
    return "", None


def _parse_http_response_header(header_bytes: bytes) -> tuple[int, str]:
    """HTTP 응답 헤더를 파싱하여 상태 코드와 메시지를 반환한다."""
    header_str = header_bytes.decode("utf-8", "replace")
    parts = header_str.splitlines()[0].split() if header_str.splitlines() else []
    code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    reason = " ".join(parts[2:]) if len(parts) > 2 else ""
    return code, reason


def _send_sse_request(sock, host: str, port: int, path: str, api_key: str) -> None:
    """SSE 요청을 전송한다."""
    req_lines = [f"GET {path} HTTP/1.0", f"Host: {host}:{port}", "Connection: close"]
    for key, value in _sse_headers(api_key).items():
        req_lines.append(f"{key}: {value}")
    sock.sendall(("\r\n".join(req_lines) + "\r\n\r\n").encode("utf-8"))


def _receive_http_header(sock, stop_event: threading.Event,
                         timeout: float = SSE_HEADER_TIMEOUT) -> tuple[bytes, bytearray]:
    """HTTP 헤더와 같은 수신 패킷에 딸려 온 본문 앞부분을 함께 반환한다.

    헤더가 timeout 안에 오지 않으면 빈 헤더를 반환한다(무한 대기 방지).
    호출자는 이를 끊긴 연결로 보고 재연결 횟수를 센다.
    """
    buf = bytearray()
    head_end = -1
    sep_len = 0
    deadline = time.monotonic() + timeout
    while not stop_event.is_set() and head_end < 0 and time.monotonic() < deadline:
        i1 = buf.find(b"\r\n\r\n")
        i2 = buf.find(b"\n\n")
        if i1 >= 0 and (i2 < 0 or i1 <= i2):
            head_end, sep_len = i1, 4
        elif i2 >= 0:
            head_end, sep_len = i2, 2
        else:
            try:
                chunk = sock.recv(65536)
            except (TimeoutError, socket.timeout):
                continue
            if not chunk:
                break
            buf.extend(chunk)
    if stop_event.is_set() or head_end < 0:
        return b"", bytearray()
    # 헤더만 반환하면 같은 recv에 도착한 첫 SSE 프레임이 유실되므로 남은 바이트도 넘긴다.
    return bytes(buf[:head_end]), bytearray(buf[head_end + sep_len:])


def _process_sse_frames(sock, stop_event: threading.Event,
                        chunked: bool, raw: bytearray):
    """소켓 본문을 SSE 프레임으로 디코딩해 순서대로 넘겨준다."""
    event_name = ""
    data_lines: list[str] = []
    body = bytearray()
    chunk_left = None
    skip_crlf = 0
    finished = False
    eof = False
    while not stop_event.is_set() and not eof and not finished:
        try:
            chunk = sock.recv(65536)
        except (TimeoutError, socket.timeout):
            chunk = None  # 유휴: 버퍼를 유지한 채 같은 연결을 계속 읽는다.
        if chunk == b"":
            eof = True
        elif chunk:
            raw.extend(chunk)

        # 수신 버퍼(raw)에서 HTTP 청크를 풀어 SSE 본문(body)에 모은다.
        if chunked:
            while True:
                if skip_crlf:
                    if not raw:
                        break
                    take = min(len(raw), skip_crlf)
                    del raw[:take]
                    skip_crlf -= take
                    continue
                if chunk_left is None:
                    nl = raw.find(b"\n")
                    if nl < 0:
                        break
                    size_line = bytes(raw[:nl]).strip()
                    del raw[:nl + 1]
                    if not size_line:
                        continue
                    try:
                        chunk_left = int(size_line.split(b";")[0], 16)
                    except ValueError:
                        finished = True
                        break
                    if chunk_left == 0:
                        # 마지막 청크 뒤의 trailer를 빈 줄까지 소비한다.
                        while True:
                            nl = raw.find(b"\n")
                            if nl < 0:
                                break
                            trailer = bytes(raw[:nl]).strip()
                            del raw[:nl + 1]
                            if not trailer:
                                finished = True
                                break
                        break
                    continue
                if not raw:
                    break
                take = min(len(raw), chunk_left)
                body.extend(raw[:take])
                del raw[:take]
                chunk_left -= take
                if chunk_left == 0:
                    skip_crlf = 2
                    chunk_left = None  # 다음 청크의 크기 줄을 읽을 수 있게 되돌린다.

        else:
            body.extend(raw)
            raw.clear()

        # 완성된 SSE 줄을 모아 빈 줄에서 프레임 하나를 완성한다.
        while True:
            nl = body.find(b"\n")
            if nl < 0:
                break
            line = bytes(body[:nl]).rstrip(b"\r").decode("utf-8", "replace")
            del body[:nl + 1]
            if line == "":
                if data_lines:
                    # SSE 규칙: 다중 행 data는 LF로 결합한다(그냥 붙이면 내용이 달라진다).
                    try:
                        data = json.loads("\n".join(data_lines))
                    except json.JSONDecodeError:
                        data = None  # 깨진 JSON은 None으로 알리고 스트림은 계속한다.
                    yield event_name or "message", data
                event_name, data_lines = "", []
                continue
            parsed_event, parsed_data = _parse_sse_frame(line)
            if parsed_event:
                event_name = parsed_event
            if parsed_data is not None:
                data_lines.append(parsed_data)


def _sse_frames(host: str, port: int, path: str, api_key: str,
                stop_event: threading.Event, on_status, on_socket=None):
    """SSE 연결에서 (event 이름, JSON data) 프레임을 차례로 넘겨준다(제너레이터).

    소켓 타임아웃은 '아직 데이터 없음'으로 처리해 유휴 로그 스트림도 유지한다.
    프레임이 오기 전 끊긴 연결만 실패로 세어 지수 백오프로 재연결하며,
    인증 오류(401/403)는 재시도하지 않는다. 한 번이라도 연결(200)된 적이 있으면
    서버가 잠시 꺼져 있어도 재시도 횟수 상한 없이 다시 연결을 시도한다.
    on_socket이 주어지면 현재 소켓을 넘겨준다(정지 시 다른 스레드가 닫을 수 있게).
    """
    delay = 1.0
    failures = 0
    ever_connected = False
    port = int(port)

    def _fail_text(prefix: str) -> str:
        if ever_connected:
            return f"{prefix} (재시도 {failures}회)"
        return f"{prefix} ({failures}/{SSE_MAX_RETRIES})"

    while not stop_event.is_set():
        received = False
        sock = None
        try:
            sock = socket.create_connection((host, port), timeout=5.0)
            if on_socket is not None:
                on_socket(sock)
            _send_sse_request(sock, host, port, path, api_key)
            sock.settimeout(SSE_READ_TIMEOUT)
            header_bytes, raw = _receive_http_header(sock, stop_event)
            if stop_event.is_set():
                return
            if not header_bytes:
                failures += 1
                on_status(_fail_text("연결 실패(OSError)"))
            else:
                code, _reason = _parse_http_response_header(header_bytes)
                if code in (401, 403):
                    on_status(f"인증 오류 {code} — API 키 필요")
                    return
                if code != 200:
                    failures += 1
                    on_status(_fail_text(f"HTTP 오류 {code}"))
                else:
                    ever_connected = True
                    on_status("연결됨")
                    header = header_bytes.decode("utf-8", "replace").lower()
                    chunked = "chunked" in header
                    for event, data in _process_sse_frames(
                            sock, stop_event, chunked, raw):
                        received = True
                        failures = 0
                        delay = 1.0
                        yield event, data
                    if stop_event.is_set():
                        return
                    if not received:
                        failures += 1
                    on_status("끊김 — 재연결 대기")
        except (OSError, ValueError) as e:
            if stop_event.is_set():
                return
            failures += 1
            on_status(_fail_text(f"연결 실패({type(e).__name__})"))
        finally:
            if on_socket is not None:
                on_socket(None)
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        if stop_event.is_set():
            return
        if failures >= SSE_MAX_RETRIES and not ever_connected:
            on_status(f"재연결 {SSE_MAX_RETRIES}회 실패 — 중단")
            return
        waited = 0.0
        while not stop_event.is_set() and waited < delay:
            time.sleep(0.1)
            waited += 0.1
        delay = min(delay * 2, SSE_BACKOFF_MAX)


class SseWorker(QThread):
    """SSE 스트림을 읽어 프레임을 Signal로 보내는 워커(UI 블로킹 없음)."""

    frame = Signal(object)    # (event 이름, JSON data) 튜플
    status = Signal(str)      # 연결 상태 문자열(뷰의 연결 상태 라벨용)

    def __init__(self, path: str, host: str, port: int, api_key: str = "",
                 parent=None):
        super().__init__(parent)
        self._path = path
        self._host = str(host)
        self._port = int(port)
        self._api_key = str(api_key or "")
        self._stop = threading.Event()
        self._sock_lock = threading.Lock()
        self._sock = None

    @staticmethod
    def _shutdown_socket(sock):
        """블록 중인 recv를 깨우도록 소켓을 닫는다(이미 닫혔으면 무시)."""
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def _register_sock(self, sock):
        """현재 사용 중인 소켓을 기억한다(정지가 이미 요청됐으면 곧바로 닫는다)."""
        with self._sock_lock:
            self._sock = sock
            closing = sock is not None and self._stop.is_set()
        if closing:
            self._shutdown_socket(sock)

    def stop(self):
        """읽기 루프를 멈추고 사용 중인 소켓을 닫아 즉시 깨운다."""
        self._stop.set()
        with self._sock_lock:
            sock = self._sock
        if sock is not None:
            self._shutdown_socket(sock)

    def run(self):
        try:
            for event, data in _sse_frames(
                    self._host, self._port, self._path, self._api_key,
                    self._stop, self.status.emit, self._register_sock):
                if self._stop.is_set():
                    break
                self.frame.emit((event, data))
        except Exception as e:  # noqa: BLE001 - 워커 예외로 UI가 죽지 않게
            self.status.emit(f"오류: {e}")
        finally:
            self.status.emit("연결 종료")


def _unload_payload(host: str, port: int, api_key: str = "") -> dict:
    """POST /v1/unload 로 모델을 내리게 한다(결과 dict를 돌려준다)."""
    url = f"http://{host}:{port}/v1/unload"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = Request(url, data=b"{}", headers=headers, method="POST")
    with urlopen(req, timeout=15) as r:
        body = r.read().decode("utf-8", "replace")
    return {"status": "ok", "code": getattr(r, "status", 200), "body": body[:800]}


def _cache_clear_payload(host: str, port: int, api_key: str = "") -> dict:
    """POST /v1/cache/clear 로 대화 캐시를 비우게 한다(0.8.0 신설 라우트)."""
    url = f"http://{host}:{port}/v1/cache/clear"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = Request(url, data=b"{}", headers=headers, method="POST")
    with urlopen(req, timeout=15) as r:
        body = r.read().decode("utf-8", "replace")
    return {"status": "ok", "code": getattr(r, "status", 200), "body": body[:800]}


def _post_json_payload(host: str, port: int, path: str, body: dict,
                       api_key: str = "") -> dict:
    """JSON POST 공통 처리. HTTP 오류는 서버 메시지를 담은 error dict로 돌려준다."""
    url = f"http://{host}:{port}{path}"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    data = json.dumps(body).encode("utf-8")
    req = Request(url, data=data, headers=headers, method="POST")
    try:
        with urlopen(req, timeout=15) as r:
            return {"status": "ok", "code": getattr(r, "status", 200)}
    except HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        msg = ""
        try:
            msg = str((json.loads(raw).get("error") or {}).get("message") or "")
        except (ValueError, AttributeError):
            pass
        return {"status": "error", "code": e.code,
                "message": msg or f"오류 {e.code}"}


def _pricing_payload(host: str, port: int, body: dict, api_key: str = "") -> dict:
    """POST api/pricing 로 API 가격을 저장한다(웹 UI의 저장과 동일)."""
    return _post_json_payload(host, port, "/api/pricing", body, api_key)


def _totals_reset_payload(host: str, port: int, api_key: str = "") -> dict:
    """POST api/totals-reset 으로 누계를 0으로 만든다(이전 누계는 서버가 .prev.json에 보관)."""
    return _post_json_payload(host, port, "/api/totals-reset", {}, api_key)


def _json_from_output(text: str):
    """도구 출력에서 첫 JSON 값(객체/배열)을 찾아 파싱한다. 로그 줄이 섞여도 견딘다."""
    raw = str(text or "").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # 시작 후보({/[)마다 raw_decode로 한 번만 시도한다: 뒤에 섞인 로그 줄은 무시하고
    # 첫 완결 JSON 값만 뽑아낸다(후보 위치마다 문자열 나머지를 재파싱하던 O(n²) 회피).
    decoder = json.JSONDecoder()
    for m in re.finditer(r"[{[]", raw):
        try:
            obj, _end = decoder.raw_decode(raw, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, (dict, list)):
            return obj
    return None


def _run_process(cmd: list[str], cwd: str, timeout: float,
                 cancel_event: threading.Event | None = None,
                 creationflags: int = 0) -> subprocess.CompletedProcess:
    """서브프로세스를 실행한다. cancel_event가 오면 즉시 죽이고 RuntimeError를 낸다."""
    if cancel_event is None:
        return subprocess.run(
            cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout,
            creationflags=creationflags)
    proc = subprocess.Popen(
        cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        creationflags=creationflags)
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                stdout, stderr = proc.communicate(timeout=0.2)
                return subprocess.CompletedProcess(cmd, proc.returncode,
                                                   stdout, stderr)
            except subprocess.TimeoutExpired:
                if cancel_event.is_set():
                    raise RuntimeError("작업이 취소되었습니다.")
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(cmd, timeout)
    except BaseException:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        raise


def _run_basalt(*args: str, timeout: float,
                cancel_event: threading.Event | None = None) -> subprocess.CompletedProcess:
    """Basalt 설치 폴더에서 basalt.exe를 콘솔 창 없이 실행한다."""
    exe = config_io.BASALT_ROOT / "bin" / "basalt.exe"
    if not exe.is_file():
        raise RuntimeError(f"엔진 실행 파일을 찾을 수 없습니다: {exe}")
    return _run_process(
        [str(exe), *args], str(config_io.BASALT_ROOT), timeout, cancel_event,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)


def _config_check_payload(config_path: str,
                          cancel_event: threading.Event | None = None) -> dict:
    """basalt.exe config check <file> --json 결과를 dict로 돌려준다."""
    r = _run_basalt("config", "check", str(config_path), "--json", timeout=120,
                    cancel_event=cancel_event)
    data = _json_from_output(r.stdout)
    if not isinstance(data, dict):
        data = {"ok": r.returncode == 0, "errors": [],
                "raw": (str(r.stdout or "") + str(r.stderr or "")).strip()}
    data["exit_code"] = r.returncode
    return data


def _gpu_plan_payload(model: str, gpu: str = "", gpu_mode: str = "",
                      gpu_share: str = "", max_context=None, kv: str = "",
                      cancel_event: threading.Event | None = None) -> dict:
    """basalt serve MODEL --gpu-plan의 JSON 메모리 계획을 dict로 돌려준다.

    팩을 한 번 읽어 계획만 계산하고 종료한다(모델을 로드하지 않는다).
    max_context/kv를 주면 시작할 때와 같은 조건으로 계산한다.
    """
    cmd = ["serve", str(model), "--gpu-plan"]
    if gpu.strip():
        cmd += ["--gpu", gpu.strip()]
    if gpu_mode.strip():
        cmd += ["--gpu-mode", gpu_mode.strip()]
    if gpu_share.strip():
        cmd += ["--gpu-share", gpu_share.strip()]
    try:
        ctx = int(max_context or 0)
    except (TypeError, ValueError):
        ctx = 0
    if ctx > 0:
        cmd += ["--max-context", str(ctx)]
    if kv.strip():
        cmd += ["--kv", kv.strip()]
    r = _run_basalt(*cmd, timeout=600, cancel_event=cancel_event)
    data = _json_from_output(r.stdout)
    if not isinstance(data, dict):
        data = {"raw": str(r.stdout or "").strip()}
    data["exit_code"] = r.returncode
    if r.returncode != 0:
        data["stderr"] = str(r.stderr or "").strip()[-4000:]
    return data


def _start_payload() -> dict:
    """서버를 새 콘솔 창(보이는 cmd)으로 띄우고 즉시 돌아온다(모델 로드는 수십 초, 폴링은 뷰 몫).

    표준 입출력을 리다이렉트하지 않아 서버 로그가 새 콘솔 창에 그대로 표시된다.
    """
    root = config_io.BASALT_ROOT
    exe = root / "bin" / "basalt.exe"
    if not exe.is_file():
        raise RuntimeError(f"서버 실행 파일을 찾을 수 없습니다: {exe}")
    config_path = root / "basalt_config.json"
    if not config_path.is_file():
        raise RuntimeError(f"설정 파일을 찾을 수 없습니다: {config_path}")
    cmd, cwd, flags = _start_command()
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, creationflags=flags)
    except OSError as e:
        raise RuntimeError(f"서버 시작 실패: {e}") from e
    # "_proc": 콘솔(cmd) 프로세스 핸들. 서버가 에러로 즉시 종료돼 창이 자동으로
    # 닫힌 경우 뷰의 폴링이 조기 종료를 감지하는 데 쓴다(시그널로 전달된다).
    return {"status": "launched", "mode": "new-console",
            "cmd": cmd, "cwd": cwd, "flags": int(flags), "_proc": proc}


def _stop_payload(host: str, port: int, force: bool = False, pids: dict | None = None,
                  cancel_event: threading.Event | None = None) -> dict:
    """서버를 점진적으로 끈다(Defender 친화적: 먼저 /F 없이, 확인 후 강제).

    순서: 0) "Basalt 서버" 콘솔 창 닫기(CTRL_CLOSE_EVENT로 정상 종료 기회)
    → 1) 배치/cmd 창 점진 종료 → 2) supervisor 점진 종료 → 3) 강제 종료 확인.

    반환 status:
    - already      포트가 닫혀 있어 이미 꺼져 있음(프로세스를 건드리지 않음)
    - stopped      끄기 성공
    - needs_force  정상 종료 실패 → 뷰에서 확인받고 force=True, pids로 재호출
    - busy         강제 종료 후에도 포트 점유(작업 관리자 안내 필요)
    - cancelled    shutdown 등으로 중단됨
    """
    def alive() -> bool:
        return _port_open(host, port)

    def cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    if cancelled():
        return {"status": "cancelled", "detail": "작업이 중단되었습니다."}
    state = config_io.health(host, port, timeout=3.0)
    procs = _find_server_procs()
    if state == "down" and not procs["bat"] and not procs["serve"]:
        # 헬스가 꺼져 있어도 basalt 프로세스가 살아 있으면(포트 어긋남 등)
        # '이미 꺼짐'으로 끝내지 않고 아래 종료 절차를 계속한다.
        return {"status": "already", "state": state, "detail": "서버가 이미 꺼져 있습니다."}

    if force and pids:
        # 정상 종료를 이미 시도해 본 뒤 확인받은 상태 → supervisor에 /T /F 한 번만.
        # 확인창을 오래 열어 둔 사이 PID가 바뀌었을 수 있으니 현재 basalt 서버 PID만 죽인다.
        live_serve = set(procs["serve"])
        serve_pids = []
        for x in (pids.get("serve") or []):
            try:
                pid = int(x)
            except (TypeError, ValueError):
                continue
            if pid in live_serve:
                serve_pids.append(pid)
        killed = []
        for pid in serve_pids:
            ok, msg = _taskkill(pid, force=True, tree=True)
            killed.append({"pid": pid, "ok": ok, "msg": msg[:120]})
        wait = _wait_port_closed(host, port, 1.0, cancel_event)
        if wait == "cancelled":
            return {"status": "cancelled", "detail": "작업이 중단되었습니다."}
        if wait == "closed":
            return {"status": "stopped", "detail": "강제 종료로 서버를 껐습니다.",
                    "pids": pids, "killed": killed, "forced": True}
        return {"status": "busy", "detail": "강제 종료 후에도 포트가 점유되어 있습니다.",
                "pids": pids, "killed": killed}

    notes: list[str] = []
    if not procs["bat"] and not procs["serve"]:
        notes.append("명령줄에서 basalt 서버 프로세스를 찾지 못했습니다"
                     "(다른 방식으로 실행한 서버일 수 있습니다).")
    # 0) GUI로 띄운 서버 콘솔 창("Basalt 서버")을 닫는다. 콘솔 프로그램은
    #    taskkill(WM_CLOSE)로 종료 신호를 받을 창이 없어 아래 1~2단계가
    #    효과가 없다. 창을 닫으면 Windows가 CTRL_CLOSE_EVENT로 종료 기회를
    #    주고(약 5초), 그 안에 꺼지면 정상 종료로 본다.
    if _close_server_console():
        # Windows 콘솔 닫기 유예(약 5초)보다 살짝 길게 잡되, 포트가 닫히면 즉시 끝낸다.
        wait = _wait_port_closed(host, port, 6.0, cancel_event)
        if wait == "cancelled":
            return {"status": "cancelled", "detail": "작업이 중단되었습니다."}
        if wait == "closed":
            return {"status": "stopped", "detail": "서버를 껐습니다(콘솔 창 닫기).",
                    "pids": procs}
        notes.append("콘솔 창을 닫았지만 포트가 아직 살아 있습니다.")
    # 1) cmd/배치 창 정상 종료(WM_CLOSE → 배치 체인이 함께 정리됨) 후 최대 3초 대기
    if procs["bat"]:
        for pid in procs["bat"]:
            _taskkill(pid, force=False)
        wait = _wait_port_closed(host, port, 3.0, cancel_event)
        if wait == "cancelled":
            return {"status": "cancelled", "detail": "작업이 중단되었습니다."}
        if wait == "closed":
            return {"status": "stopped", "detail": "서버를 껐습니다(콘솔 창 종료).", "pids": procs}
        notes.append("콘솔 창을 닫았지만 포트가 아직 살아 있습니다.")
    # 2) supervisor(basalt.exe serve) 정상 종료 시도 후 최대 3초 대기
    if procs["serve"]:
        for pid in procs["serve"]:
            _taskkill(pid, force=False)
        wait = _wait_port_closed(host, port, 3.0, cancel_event)
        if wait == "cancelled":
            return {"status": "cancelled", "detail": "작업이 중단되었습니다."}
        if wait == "closed":
            return {"status": "stopped", "detail": "서버를 껐습니다(정상 종료).", "pids": procs}
        notes.append("supervisor 정상 종료에 실패했습니다.")
    # 3) 아직 살아 있으면 강제 종료 여부를 뷰에서 확인받는다
    if alive():
        return {"status": "needs_force", "detail": "일반 종료로는 서버가 꺼지지 않았습니다.",
                "pids": procs, "notes": notes}
    return {"status": "stopped", "detail": "서버를 껐습니다.", "pids": procs}


class Controller(QObject):
    """뷰 <-> 모델 중재자 (Signal/Slot)."""

    loaded = Signal(object)    # {"cfg", "bom", "backups", "models", "profiles"} dict
    saved = Signal(object)     # (백업 경로, 저장한 설정dict, 변경 내역 목록)
    restored = Signal(object)  # loaded와 같은 dict
    health = Signal(object)
    basalt_version = Signal(str)  # 현재 Basalt 버전("0.7.3" 등, 실패 시 "")
    release_info = Signal(dict)   # 원본 Basalt 최신 릴리즈 정보(없으면 빈 dict)
    error = Signal(object)     # (종류, 메시지) 튜플
    busy_changed = Signal(bool)
    server_started = Signal(object)  # {"status": "launched", ...} dict
    server_stopped = Signal(object)  # {"status": "stopped"/"already"/... , ...} dict
    state_update = Signal(dict)      # /api/state/stream 의 state 프레임
    log_line = Signal(str)           # /api/logs/stream 의 로그 한 줄
    unloaded = Signal(dict)          # POST /v1/unload 결과
    cache_cleared = Signal(dict)     # POST /v1/cache/clear 결과
    pricing_saved = Signal(dict)     # POST api/pricing 결과
    totals_reset = Signal(dict)      # POST api/totals-reset 결과
    stream_status = Signal(str)      # 스트림 연결 상태 문자열(라벨 표시용)
    # 벤치마크(기능 4): 진행 줄과 측정 결과 한 건. 실패는 error 시그널(kind="bench")로 보낸다.
    bench_line = Signal(str)
    bench_result = Signal(dict)
    # 0.9.0 도구: 공식 설정 검사 결과와 --gpu-plan 메모리 계획 결과(JSON dict).
    config_check = Signal(dict)
    gpu_plan = Signal(dict)

    # 서버 시작/재시작은 기본 설정 파일을 열 때만 허용한다. 서버는 항상
    # 기본 설정 파일로 뜨므로, 다른 파일을 고치다 실수로
    # 19GB 모델을 띄우는 사고를 막는 안전장치다.
    _SERVER_GUARD = (f"서버 시작/재시작은 기본 설정 파일({config_io.DEFAULT_CONFIG})을"
                     " 열고 있을 때만 사용할 수 있습니다.\n"
                     f"(서버는 항상 {config_io.BASALT_ROOT} 폴더의 설정으로 실행됩니다)")

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = str(path)
        self._workers: list[Worker] = []
        self._busy = False  # 저장/되돌리기 동시 실행 방지
        self._server_busy = False      # 시작/끄기/재시작 동시 실행 방지
        self._restart_pending = False  # 끄기 성공 후 시작으로 이어지는 재시작 체인
        self._last_start_proc = None   # 마지막으로 띄운 서버 콘솔(cmd) 프로세스(조기 종료 감지용)
        self._last_host = "127.0.0.1"  # check()로 확인한 마지막 주소(끄기 검증에 사용)
        self._last_port = 8080
        self._version_busy = False     # 버전 조회 중복 실행 방지
        self._release_check_busy = False  # 최신 릴리즈 확인 중복 실행 방지
        self._health_busy = False      # 헬스 확인 중복 실행 방지(폴링 간격보다 응답이 느릴 수 있다)
        # 서버 상태 스트림 워커(주소/키가 같으면 다시 만들지 않는다).
        self._streams: list[SseWorker] = []
        self._stream_keys: dict[str, tuple] = {}  # 경로 -> (host, port, key)
        # 벤치마크 워커(한 번에 하나만 실행한다).
        self._bench_worker: BenchWorker | None = None
        self._bench_busy = False
        # 공식 설정 검사/메모리 계획 중복 실행 방지.
        self._config_check_busy = False
        self._gpu_plan_busy = False
        # 끄기 작업 중단 신호: shutdown()이 설정하면 _stop_payload가 다음 단계에서 그만둔다.
        self._op_cancel = threading.Event()

    # -- 내부 ---------------------------------------------------------------
    def _submit(self, kind, fn, done_signal, *args):
        # 워커는 컨트롤러를 부모로 만들어 앱 종료 시 고아 스레드가 남지 않게 한다.
        w = Worker(fn, *args, parent=self)
        w.done.connect(lambda result: self._handle_done(kind, result, done_signal))
        w.failed.connect(lambda msg: self._handle_failed(kind, msg))
        w.finished.connect(lambda: self._on_worker_finished(w))
        self._workers.append(w)
        w.start()
        return w

    def _handle_done(self, kind, result, done_signal):
        if kind == "health":
            self._health_busy = False
            done_signal.emit(result)
            return
        if kind == "version":
            self._version_busy = False
            done_signal.emit(result if isinstance(result, str) else str(result or ""))
            return
        if kind == "release":
            self._release_check_busy = False
            done_signal.emit(result if isinstance(result, dict) else {})
            return
        if kind == "config_check":
            self._config_check_busy = False
            done_signal.emit(result)
            return
        if kind == "gpu_plan":
            self._gpu_plan_busy = False
            done_signal.emit(result)
            return
        if kind in ("save", "restore"):
            self._busy = False
            self.busy_changed.emit(False)
            done_signal.emit(result)
            return
        if kind == "start":
            # 시작 요청은 Popen 즉시 반환. 이후 상태 전환은 뷰의 헬스 폴링이 담당.
            res = result if isinstance(result, dict) else {}
            self._last_start_proc = res.get("_proc")
            self._server_release()
            done_signal.emit(result)
            return
        if kind == "stop":
            res = result if isinstance(result, dict) else {}
            status = res.get("status")
            if status == "needs_force":
                # busy를 유지한 채 뷰에 확인을 맡긴다(계속→force_stop, 취소→cancel_server_op).
                done_signal.emit(result)
                return
            if status in ("stopped", "already") and self._restart_pending:
                # 재시작 체인: 끄기 성공 → 곧바로 시작 워커(뷰엔 시작 결과만 전달).
                self._restart_pending = False
                self._submit_start()
                return
            self._server_release()
            done_signal.emit(result)
            return
        done_signal.emit(result)

    def _handle_failed(self, kind, msg):
        if kind == "version":
            # 버전 표시에 실패해도 오류창은 띄우지 않는다.
            self._version_busy = False
            return
        if kind == "release":
            # 업데이트 확인 실패는 조용히 무시한다(오프라인이어도 정상 사용).
            self._release_check_busy = False
            return
        if kind in ("save", "restore"):
            self._busy = False
            self.busy_changed.emit(False)
        elif kind in ("start", "stop"):
            self._server_release()
        elif kind == "health":
            self._health_busy = False
        elif kind == "config_check":
            self._config_check_busy = False
        elif kind == "gpu_plan":
            self._gpu_plan_busy = False
        self.error.emit((kind, str(msg)))

    def _on_worker_finished(self, w):
        try:
            if w in self._workers:
                self._workers.remove(w)
        except RuntimeError:
            pass
        try:
            w.deleteLater()
        except RuntimeError:
            pass

    def shutdown(self):
        """종료 시 모든 워커가 실제로 끝날 때까지 기다린다(여러 번 불러도 안전)."""
        # 종료 중 끄기 완료 신호가 재시작 체인을 다시 만들지 않게 먼저 끊는다.
        self._restart_pending = False
        self._op_cancel.set()
        for w in list(self._workers):
            try:
                if w.isRunning():
                    # Worker.run은 event loop 없이 함수를 실행하므로 quit()은 효과가 없다.
                    # 실행 중인 QThread가 파괴되지 않도록 실제 종료를 기다린다.
                    w.wait()
            except RuntimeError:
                pass
        self._op_cancel.clear()
        self._workers = []
        self._busy = False
        self._server_busy = False
        self._version_busy = False
        self._release_check_busy = False
        self._health_busy = False
        # 실행 중인 벤치마크가 있으면 프로세스를 죽이고 끝날 때까지 기다린다.
        if self._bench_worker is not None:
            try:
                self._bench_worker.cancel()
                if self._bench_worker.isRunning():
                    self._bench_worker.wait(5000)
            except RuntimeError:
                pass
            self._bench_worker = None
        self._bench_busy = False
        self.stop_streams()

    # -- 서버 상태 스트림(뷰가 호출) ------------------------------------------
    def _on_state_frame(self, frame):
        # state 프레임의 data(JSON dict)만 그대로 보낸다.
        if isinstance(frame, tuple) and len(frame) == 2:
            _event, data = frame
            if isinstance(data, dict):
                self.state_update.emit(data)

    def _on_log_frame(self, frame):
        # 로그 프레임의 data는 {"lines": [{id,t,src,lvl,msg}, ...]} 형태다.
        if isinstance(frame, tuple) and len(frame) == 2:
            _event, data = frame
            if not isinstance(data, dict):
                return
            for item in (data.get("lines") or []):
                line = _format_log_line(item)
                if line:
                    self.log_line.emit(line)

    def state_stream(self, host: str, port: int, api_key: str = "") -> bool:
        """/api/state/stream 워커를 시작한다(같은 주소/키면 기존 것을 쓴다)."""
        return self._start_stream("/api/state/stream", str(host), int(port),
                                  str(api_key or ""), self._on_state_frame)

    def log_stream(self, host: str, port: int, api_key: str = "") -> bool:
        """/api/logs/stream 워커를 시작한다(같은 주소/키면 기존 것을 쓴다)."""
        return self._start_stream("/api/logs/stream", str(host), int(port),
                                  str(api_key or ""), self._on_log_frame)

    def _start_stream(self, path: str, host: str, port: int,
                      api_key: str, handler) -> bool:
        key = (host, port, api_key)
        if self._stream_keys.get(path) == key and any(
                w.isRunning() for w in self._streams if w._path == path):
            return False  # 이미 같은 대상으로 수신 중
        self._stop_stream(path)
        w = SseWorker(path, host, port, api_key, parent=self)
        w.frame.connect(handler)
        w.status.connect(self.stream_status)
        # 끊긴 스트림은 알아서 재연결하므로 finished로 명단에서만 빼 둔다.
        w.finished.connect(lambda w=w: self._on_stream_finished(w))
        self._streams.append(w)
        self._stream_keys[path] = key
        w.start()
        return True

    def _on_stream_finished(self, w):
        try:
            if w in self._streams:
                self._streams.remove(w)
        except RuntimeError:
            pass
        try:
            w.deleteLater()
        except RuntimeError:
            pass

    def _stop_stream(self, path: str) -> None:
        """같은 경로의 스트림 워커를 멈추고 명단에서 뺀다."""
        for w in [w for w in list(self._streams) if w._path == path]:
            try:
                w.stop()
            except RuntimeError:
                pass
            if w.isRunning():
                w.wait()
            try:
                self._streams.remove(w)
            except ValueError:
                pass
        self._stream_keys.pop(path, None)

    def stop_streams(self) -> None:
        """모든 스트림 워커를 멈춘다(종료/주소 변경 시). 여러 번 불러도 안전하다."""
        for w in list(self._streams):
            try:
                w.stop()
            except RuntimeError:
                pass
        for w in list(self._streams):
            if w.isRunning():
                w.wait()
        self._streams = []
        self._stream_keys = {}

    def unload_model(self, host: str, port: int, api_key: str = "") -> bool:
        """POST /v1/unload 로 모델을 내리게 한다(워커에서 실행)."""
        self._submit("unload", _unload_payload, self.unloaded,
                     str(host), int(port), str(api_key or ""))
        return True

    def clear_cache(self, host: str, port: int, api_key: str = "") -> bool:
        """POST /v1/cache/clear 로 대화 캐시를 비운다(워커에서 실행)."""
        self._submit("cache_clear", _cache_clear_payload, self.cache_cleared,
                     str(host), int(port), str(api_key or ""))
        return True

    def save_pricing(self, host: str, port: int, body: dict, api_key: str = "") -> bool:
        """POST api/pricing 로 가격을 저장한다(워커에서 실행)."""
        self._submit("pricing", _pricing_payload, self.pricing_saved,
                     str(host), int(port), dict(body), str(api_key or ""))
        return True

    def reset_totals(self, host: str, port: int, api_key: str = "") -> bool:
        """POST api/totals-reset 으로 누계를 0으로 만든다(워커에서 실행)."""
        self._submit("totals_reset", _totals_reset_payload, self.totals_reset,
                     str(host), int(port), str(api_key or ""))
        return True

    # -- 뷰가 호출하는 동작 -------------------------------------------------
    def load(self):
        self._submit("load", _load_payload, self.loaded, self.path)

    def save(self, cfg: dict, diff_lines=None):
        if self._busy:
            self.error.emit(("save", "이미 작업 중입니다."))
            return False
        self._busy = True
        self.busy_changed.emit(True)
        # 저장 시점의 스냅샷을 넘긴다(저장 중 화면 편집이 결과를 바꾸지 않는다).
        snapshot = copy.deepcopy(cfg)
        self._submit("save", _save_payload, self.saved,
                     self.path, snapshot, list(diff_lines or []))
        return True

    def check(self, host: str, port: int):
        # 마지막 확인 주소를 기억한다(끄기/재시작 워커가 포트 상태 검증에 씀).
        if host:
            self._last_host = str(host)
        try:
            self._last_port = int(port)
        except (TypeError, ValueError):
            pass
        if self._health_busy:
            # 이전 확인이 끝나기 전엔 새로 만들지 않는다(워커가 쌓이지 않게).
            return
        self._health_busy = True
        self._submit("health", config_io.health, self.health, host, port)

    def fetch_version(self, host: str, port: int) -> bool:
        """현재 Basalt 버전을 백그라운드로 조회한다(이미 조회 중이면 건너뜀)."""
        if self._version_busy:
            return False
        self._version_busy = True
        self._submit("version", _basalt_version_payload, self.basalt_version,
                     str(host), int(port))
        return True

    def fetch_latest_release(self) -> bool:
        """원본 Basalt 저장소의 최신 릴리즈를 한 번 조회한다(중복 조회 방지)."""
        if self._release_check_busy:
            return False
        self._release_check_busy = True
        self._submit("release", _latest_basalt_release_payload, self.release_info)
        return True

    def check_config(self) -> bool:
        """공식 basalt config check --json을 백그라운드로 실행한다(결과는 config_check 시그널)."""
        if self._config_check_busy:
            return False
        self._config_check_busy = True
        self._submit("config_check", _config_check_payload, self.config_check,
                     self.path, self._op_cancel)
        return True

    def preview_gpu_plan(self, model: str, gpu: str = "", gpu_mode: str = "",
                         gpu_share: str = "", max_context=None, kv: str = "") -> bool:
        """basalt serve MODEL --gpu-plan을 백그라운드로 실행한다(결과는 gpu_plan 시그널)."""
        if self._gpu_plan_busy:
            return False
        self._gpu_plan_busy = True
        self._submit("gpu_plan", _gpu_plan_payload, self.gpu_plan,
                     str(model), str(gpu or ""), str(gpu_mode or ""),
                     str(gpu_share or ""), max_context, str(kv or ""),
                     self._op_cancel)
        return True

    def restore(self, backup: str):
        if self._busy:
            self.error.emit(("restore", "이미 작업 중입니다."))
            return False
        self._busy = True
        self.busy_changed.emit(True)
        self._submit("restore", _restore_payload, self.restored, self.path, backup)
        return True

    # -- 서버 시작/끄기(뷰가 호출) ------------------------------------------
    def _server_acquire(self) -> bool:
        if self._server_busy:
            return False
        self._server_busy = True
        self.busy_changed.emit(True)
        return True

    def _server_release(self):
        self._server_busy = False
        self._restart_pending = False
        self.busy_changed.emit(False)

    def _host_port(self) -> tuple[str, int]:
        return self._last_host, self._last_port

    def _default_config_open(self) -> bool:
        try:
            return Path(self.path).resolve() == config_io.DEFAULT_CONFIG.resolve()
        except OSError:
            return False

    def _submit_start(self):
        # 이전 시작의 죽은 콘솔 핸들이 새 폴링의 조기 종료 감지를 오도하지 않게 비운다.
        self._last_start_proc = None
        self._submit("start", _start_payload, self.server_started)

    def start_console_dead(self) -> tuple[bool, int | None]:
        """마지막으로 띄운 서버 콘솔(cmd)이 종료됐는지 확인한다.

        반환: (죽었음 여부, 종료 코드). 추적 중인 프로세스가 없으면 (False, None).
        서버가 에러로 즉시 끝나 콘솔 창이 자동으로 닫힌 경우, 뷰의 폴링이
        90초 대기 없이 이 값으로 실패를 감지해 버튼 상태를 복구한다.
        """
        proc = self._last_start_proc
        if proc is None:
            return False, None
        try:
            rc = proc.poll()
        except Exception:  # noqa: BLE001 - 감지 실패가 폴링 자체를 막지 않게 한다
            return False, None
        return rc is not None, rc

    def start_server(self) -> bool:
        """서버를 백그라운드로 띄우고 즉시 돌아온다(상태 전환은 뷰 폴링)."""
        if not self._default_config_open():
            self.error.emit(("start", self._SERVER_GUARD))
            return False
        if not self._server_acquire():
            self.error.emit(("start", "이미 서버 작업이 진행 중입니다."))
            return False
        self._submit_start()
        return True

    def stop_server(self, force: bool = False, pids: dict | None = None,
                    host: str | None = None, port: int | None = None) -> bool:
        """서버를 점진적으로 끈다. host/port를 주면 그 대상을 확인한다(테스트용)."""
        if host is None or port is None:
            h, p = self._host_port()
            host = h if host is None else host
            port = p if port is None else port
        if not self._server_acquire():
            self.error.emit(("stop", "이미 서버 작업이 진행 중입니다."))
            return False
        self._submit("stop", _stop_payload, self.server_stopped,
                     str(host), int(port), bool(force), dict(pids or {}),
                     self._op_cancel)
        return True

    def restart_server(self) -> bool:
        """끄기 → 시작을 순서대로 묶어 실행한다(busy 플래그 공유)."""
        if not self._default_config_open():
            self.error.emit(("start", self._SERVER_GUARD))
            return False
        if not self._server_acquire():
            self.error.emit(("start", "이미 서버 작업이 진행 중입니다."))
            return False
        self._restart_pending = True
        host, port = self._host_port()
        self._submit("stop", _stop_payload, self.server_stopped,
                     host, port, False, {}, self._op_cancel)
        return True

    def force_stop(self, pids: dict | None = None) -> bool:
        """needs_force 확인(계속) → supervisor에 /T /F. busy는 needs_force 때부터 유지 중."""
        if not self._server_busy and not self._server_acquire():
            self.error.emit(("stop", "이미 서버 작업이 진행 중입니다."))
            return False
        host, port = self._host_port()
        self._submit("stop", _stop_payload, self.server_stopped,
                     host, port, True, dict(pids or {}), self._op_cancel)
        return True

    def cancel_server_op(self) -> None:
        """needs_force 확인(취소) → 대기 중인 서버 작업을 포기한다."""
        self._restart_pending = False
        self._server_busy = False
        self.busy_changed.emit(False)
        self.server_stopped.emit({"status": "cancelled",
                                  "detail": "강제 종료가 취소되었습니다."})

    # -- 벤치마크(기능 4, 뷰가 호출) ------------------------------------------
    def run_bench(self, model: str, community: bool = False, submitter: str = "",
                  community_dir_path: str | None = None,
                  host: str | None = None, port: int | None = None,
                  use_config: str | None = None,
                  decode_timing: bool = False,
                  quality_ref: str | None = None,
                  quality_smoke: bool = False) -> bool:
        """basalt-bench를 워커에서 실행한다(진행 줄은 bench_line, 결과는 bench_result)."""
        if self._bench_busy:
            self.error.emit(("bench", "이미 벤치마크가 실행 중입니다."))
            return False
        # host/port는 서버 점유 검사용. 지정이 없으면 마지막으로 확인한 주소를 쓴다.
        host = self._last_host if host is None else str(host)
        port = self._last_port if port is None else int(port)
        try:
            cmd = bench.build_command(model, community, submitter,
                                      community_dir_path, use_config,
                                      decode_timing,
                                      quality_ref=quality_ref,
                                      quality_smoke=quality_smoke)
        except ValueError as e:
            self.error.emit(("bench", str(e)))
            return False
        # 이력에 남길 이름: 설정 모드에서는 설정 파일 이름을 쓴다.
        label = model or (Path(str(use_config)).name if use_config else "")
        self._bench_busy = True
        self._bench_worker = BenchWorker(cmd, label, community, submitter,
                                         host, port,
                                         quality_ref=str(quality_ref or ""),
                                         quality_smoke=quality_smoke,
                                         parent=self)
        self._bench_worker.line.connect(self.bench_line)
        self._bench_worker.result.connect(self._on_bench_result)
        self._bench_worker.failed.connect(self._on_bench_failed)
        self._bench_worker.finished.connect(self._on_bench_finished)
        # 다른 워커(Worker/SseWorker)와 같이 끝나면 Qt 객체를 정리한다(누수 방지).
        self._bench_worker.finished.connect(self._bench_worker.deleteLater)
        self._bench_worker.start()
        return True

    def cancel_bench(self) -> bool:
        """실행 중인 벤치를 중단시킨다(워커가 프로세스를 죽이고 실패로 보고한다)."""
        if not self._bench_busy or self._bench_worker is None:
            return False
        self._bench_worker.cancel()
        return True

    def bench_busy(self) -> bool:
        return self._bench_busy

    def _on_bench_result(self, entry: dict):
        self._bench_release()
        self.bench_result.emit(entry)

    def _on_bench_failed(self, message: str):
        self._bench_release()
        self.error.emit(("bench", str(message)))

    def _on_bench_finished(self):
        self._bench_release()

    def _bench_release(self):
        self._bench_busy = False
        self._bench_worker = None
