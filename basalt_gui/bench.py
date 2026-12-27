"""Basalt 설정 도우미 - 벤치마크(기능 4) 로직 레이어.

basalt-bench 실행 명령 만들기, 출력 파싱, 측정 이력 보관을 담당한다.
Qt를 쓰지 않아 단위 테스트가 가능하며, 워커(스레드)는 bench_worker가 맡는다.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path

from . import config_io

# 이력/로그를 보관할 앱 폴더(%APPDATA%\BasaltGUI\bench).
HISTORY_LIMIT = 20   # 보관할 이력 건수 상한
LOG_LIMIT = 20       # 보관할 원시 로그 파일 개수 상한
LOG_MAX_LINES = 2000  # 한 로그 파일에서 기억하는 최대 줄 수

# 표 한 행: "| pp16384 | 7260 | - | - |" / "| tg conv | 90 | 68.0 | 2.64 |"
_ROW_RE = re.compile(
    r"^\s*\|\s*([^|]+?)\s*\|\s*([0-9.]+)\s*\|\s*([0-9.]+|-)\s*\|\s*([0-9.]+|-)\s*\|?\s*$")
# "basalt-bench  build fc721dec25  power limit 145 W"
_BUILD_RE = re.compile(r"\bbuild\s+(\w+)\s+power limit\s+([0-9.]+\s*W)", re.IGNORECASE)
# "community-1: prefill 16K ... decode ..." 한 줄 요약
_SUMMARY_RE = re.compile(r"^\s*(community-\d+:.*)$")
# "the run was written to .../01dbae9cf1ae.json"
_ROWFILE_RE = re.compile(r"run was written to\s+(\S+)")
# 품질 테스트(quality suite) 요약 줄들.
# "KLD mean 0.012345 +/- 0.000678  (naive +/- 0.000123)"
_QUALITY_KLD_RE = re.compile(r"KLD mean\s+([0-9.]+)\s*\+/-\s*([0-9.]+)")
# "same top-1 95.00 +/- 0.12%   mean dp ..."
_QUALITY_TOP1_RE = re.compile(r"same top-1\s+([0-9.]+)\s*\+/-\s*([0-9.]+)%")
# "PPL 3.1234 +/- 0.01   base PPL 3.10 +/- 0.01   ln(PPL/base) ...   ratio 1.007 +/- 0.003"
_QUALITY_PPL_RE = re.compile(
    r"PPL\s+([0-9.]+)(?:\s*\+/-\s*[0-9.]+)?\s+base PPL\s+([0-9.]+).*?ratio\s+([0-9.]+)")

# 표의 원본 라벨 → 화면에 보여줄 이름(무엇을 측정한 것인지 바로 읽히게)
_ROW_LABELS = {
    "pp16384": "프롬프트 읽기 · 16K",
    "pp32768": "프롬프트 읽기 · 32K",
    "pp65536": "프롬프트 읽기 · 64K",
    "pp131072": "프롬프트 읽기 · 128K",
    "tg conv": "생성 · 대화",
    "tg struct": "생성 · 구조화 출력",
    "tg prose": "생성 · 일반 서술",
}

# 예전 이력에 저장된 영문 라벨 → 원본 이름(표시할 때 한글로 되돌린다).
_LEGACY_LABELS = {
    "prefill 16K": "pp16384", "prefill 32K": "pp32768",
    "prefill 64K": "pp65536", "prefill 128K": "pp131072",
    "decode conv": "tg conv", "decode struct": "tg struct",
    "decode prose": "tg prose",
}

# 측정 항목별 설명(표 행 툴팁).
_ROW_HELP = {
    "pp16384": "16K 토큰 프롬프트를 한 번에 읽는 속도(프리필)입니다.",
    "pp32768": "32K 토큰 프롬프트를 한 번에 읽는 속도(프리필)입니다.",
    "pp65536": "64K 토큰 프롬프트를 한 번에 읽는 속도(프리필)입니다.",
    "pp131072": "128K 토큰 프롬프트를 한 번에 읽는 속도(프리필)입니다.",
    "tg conv": "대화형 텍스트를 생성하는 속도(디코드)입니다. 오른쪽의 MTP 수락율·드래프트 길이가 함께 나옵니다.",
    "tg struct": "구조화 출력(JSON 등)을 생성하는 속도입니다.",
    "tg prose": "일반 서술문을 생성하는 속도입니다.",
}


def bench_exe() -> Path:
    """설치 폴더의 basalt-bench 실행 파일 경로."""
    exe = config_io.BASALT_ROOT / "bin" / "basalt-bench"
    if os.name == "nt":
        exe = exe.with_suffix(".exe")
    return exe


def community_dir() -> Path | None:
    """커뮤니티 행 파일을 쓸 폴더(설치 폴더에 docs/community가 있을 때만)."""
    d = config_io.BASALT_ROOT / "docs" / "community"
    return d if d.is_dir() else None


def build_command(model: str, community: bool, submitter: str,
                  community_dir_path: str | None = None,
                  use_config: str | None = None,
                  decode_timing: bool = False,
                  quality_ref: str | None = None,
                  quality_smoke: bool = False) -> list[str]:
    """벤치마크 실행 명령을 만든다. 조건에 맞지 않으면 ValueError.

    use_config가 있으면 --model 대신 --config로 그 설정 파일(단일 모델 serve 설정)을 쓴다.
    0.9.0부터: --config는 --community와 함께 쓸 수 없다.
    decode_timing(0.9.0 --decode-timing)은 첫 토큰까지의 시간을 단계별로 보고한다.
    quality_ref가 있으면 품질 테스트(--quality FILE)를, quality_smoke면 smoke 구간(--smoke)을 붙인다.
    """
    exe = str(bench_exe())
    quality = str(quality_ref or "").strip()
    if quality:
        quality_path = Path(quality)
        if not quality_path.is_absolute():
            # 모델 경로와 같은 규칙: 상대경로는 Basalt 설치 폴더 기준이다.
            quality_path = config_io.BASALT_ROOT / quality_path
        if not quality_path.is_file():
            raise ValueError(f"품질 reference 파일을 찾을 수 없습니다: {quality_path}")
        if community:
            raise ValueError(
                "커뮤니티 제출 모드에서는 품질 테스트(--quality)를 함께 실행할 수 없습니다.")
    elif quality_smoke:
        raise ValueError("smoke는 품질 reference 파일을 골랐을 때만 쓸 수 있습니다.")
    config = str(use_config or "").strip()
    if config:
        config_path = Path(config)
        if not config_path.is_file():
            raise ValueError(f"설정 파일을 찾을 수 없습니다: {config_path}")
        if community:
            raise ValueError("--config 모드는 커뮤니티 제출 모드와 함께 쓸 수 없습니다.")
        cmd = [exe, "--config", str(config_path)]
    else:
        model = str(model or "").strip()
        if not model:
            raise ValueError("모델 팩 파일(.basalt)을 선택하세요.")
        model_path = Path(model)
        if not model_path.is_absolute():
            # 설정의 모델 경로는 Basalt 설치 폴더 기준 상대경로(models/...)다.
            model_path = config_io.BASALT_ROOT / model_path
        if not model_path.exists():
            raise ValueError(f"모델 팩 파일을 찾을 수 없습니다: {model}")
        cmd = [exe, "--model", str(model_path)]
        if community:
            name = str(submitter or "").strip()
            if not name:
                raise ValueError("커뮤니티 제출용 이름(submitter)을 입력하세요.")
            if " " in name:
                raise ValueError("submitter 이름에는 공백을 넣을 수 없습니다(최대 40자).")
            if len(name) > 40:
                raise ValueError("submitter 이름은 40자 이하여야 합니다.")
            cmd += ["--community", "--submitter", name]
            # 행 파일을 쓸 폴더를 직접 지정할 때만 붙인다(기본은 엔진이 아는 곳).
            target = str(community_dir_path or "").strip()
            if target:
                cmd += ["--community-dir", target]
    if quality:
        cmd += ["--quality", str(quality_path)]
        if quality_smoke:
            cmd.append("--smoke")
    if decode_timing:
        cmd.append("--decode-timing")
    return cmd


def server_busy_reason(host: str, port: int) -> str | None:
    """서버가 떠 있으면 GPU를 쓰므로 벤치를 막아야 한다. 문제가 없으면 None."""
    state = config_io.health(host, port, timeout=3.0)
    if state != "down":
        return (f"서버가 실행 중입니다({state}). 벤치마크는 GPU를 혼자 써야 하므로 "
                "먼저 서버를 끄고 실행하세요.")
    return None


def parse_rows(text: str) -> list[dict]:
    """출력 표에서 측정 행을 뽑는다. [{label, name, tps, accept, draft}]."""
    rows: list[dict] = []
    for line in str(text or "").splitlines():
        m = _ROW_RE.match(line)
        if not m:
            continue
        name = m.group(1).strip()
        if name.lower() in ("test", "---"):  # 표 머리/구분선은 건너뛴다
            continue
        try:
            tps = float(m.group(2))
            accept = None if m.group(3) == "-" else float(m.group(3))
            draft = None if m.group(4) == "-" else float(m.group(4))
        except ValueError:
            continue  # 다중 점 등 숫자로 해석되지 않는 행은 그 행만 건너뛴다
        rows.append({"label": _ROW_LABELS.get(name, name), "name": name,
                     "tps": tps, "accept": accept, "draft": draft,
                     "help": _ROW_HELP.get(name, "")})
    return rows


def row_name(row: dict) -> str:
    """행의 원본 이름(pp16384, tg conv ...). 예전 이력의 영문 라벨도 되돌린다."""
    name = str(row.get("name") or "")
    return name or _LEGACY_LABELS.get(str(row.get("label") or ""), "")


def row_display_name(row: dict) -> str:
    """행의 화면 표시 이름. 예전에 저장된 영문 라벨도 한글로 보여준다."""
    name = row_name(row)
    if name in _ROW_LABELS:
        return _ROW_LABELS[name]
    return str(row.get("label") or name or "-")


def row_help(row: dict) -> str:
    """행의 설명(예전 이력처럼 저장된 설명이 없으면 원본 이름으로 찾는다)."""
    return str(row.get("help") or _ROW_HELP.get(row_name(row), ""))


def parse_output(text: str) -> dict:
    """basalt-bench 출력 전체에서 표·빌드/전력·요약·행 파일·품질 결과를 뽑는다."""
    text = str(text or "")
    version, power = "", ""
    m = _BUILD_RE.search(text)
    if m:
        version = m.group(1)
        power = m.group(2).replace(" ", "")
    summary = ""
    for line in text.splitlines():
        m = _SUMMARY_RE.match(line)
        if m:
            summary = m.group(1).strip()
            break
    row_file = ""
    m = _ROWFILE_RE.search(text)
    if m:
        row_file = m.group(1)
    # 실패 원인을 요약에 바로 보여줄 수 있게 마지막 오류 줄을 뽑는다.
    error = ""
    for line in text.splitlines():
        if "error" in line.lower():
            error = line.strip()
    # 품질 테스트(quality suite)의 요약 숫자들(없으면 빈 dict).
    quality: dict = {}
    m = _QUALITY_KLD_RE.search(text)
    if m:
        quality["kld"] = float(m.group(1))
        quality["kld_err"] = float(m.group(2))
    m = _QUALITY_TOP1_RE.search(text)
    if m:
        quality["top1"] = float(m.group(1))
        quality["top1_err"] = float(m.group(2))
    m = _QUALITY_PPL_RE.search(text)
    if m:
        quality["ppl"] = float(m.group(1))
        quality["ppl_base"] = float(m.group(2))
        quality["ppl_ratio"] = float(m.group(3))
    return {"rows": parse_rows(text), "version": version, "power": power,
            "summary": summary, "row_file": row_file, "error": error,
            "quality": quality}


def quality_summary(quality: dict) -> str:
    """품질 결과를 한 줄로: 'KLD 0.0123 · top-1 95.00% · PPL 비율 1.0076'."""
    q = quality if isinstance(quality, dict) else {}
    parts = []
    if isinstance(q.get("kld"), (int, float)):
        parts.append(f"KLD {q['kld']:.4f}")
    if isinstance(q.get("top1"), (int, float)):
        parts.append(f"top-1 {q['top1']:.2f}%")
    if isinstance(q.get("ppl_ratio"), (int, float)):
        parts.append(f"PPL 비율 {q['ppl_ratio']:.4f}")
    return " · ".join(parts)


def quality_rows(quality: dict) -> list[dict]:
    """품질 결과를 결과 표의 행으로: [{label, value, help}] (value는 문자열)."""
    q = quality if isinstance(quality, dict) else {}
    rows = []
    if isinstance(q.get("kld"), (int, float)):
        value = f"{q['kld']:.4f}"
        if isinstance(q.get("kld_err"), (int, float)):
            value += f" ± {q['kld_err']:.4f}"
        rows.append({
            "label": "품질 · KLD (평균)", "value": value,
            "help": "KLD(평균) = BF16 원본과의 다음 토큰 확률 분포 차이(KL divergence)입니다.\n"
                    "0이면 원본과 같은 분포이고, 낮을수록 좋습니다.\n"
                    "평균이라 일부 토큰의 큰 차이에 민감합니다(중앙값·p99도 로그에 표시)."})
    if isinstance(q.get("top1"), (int, float)):
        value = f"{q['top1']:.2f}%"
        if isinstance(q.get("top1_err"), (int, float)):
            value += f" ± {q['top1_err']:.2f}%"
        rows.append({
            "label": "품질 · top-1 일치율", "value": value,
            "help": "top-1 일치율 = 1등으로 예측한 토큰이 원본의 1등과 같은 비율입니다.\n"
                    "높을수록 좋습니다. 1등이 같아도 확률값은 다를 수 있습니다."})
    if isinstance(q.get("ppl_ratio"), (int, float)):
        rows.append({
            "label": "품질 · PPL 비율", "value": f"{q['ppl_ratio']:.4f}",
            "help": "PPL 비율 = 테스트 PPL ÷ 원본 PPL입니다.\n"
                    "1이면 원본과 같은 혼란도, 1보다 크면 원본보다 덜 확신한다는 뜻입니다.\n"
                    "1에 가까울수록 좋습니다."})
    for row in rows:
        row["help"] += "\n± 는 대화 단위 부트스트랩 오차 막대(측정 흔들림)입니다."
    return rows


def parse_community_row(text: str) -> dict | None:
    """커뮤니티 모드에서 출력한 JSON 행(COMMUNITY ROW: 뒤의 {...})을 파싱한다."""
    lines = str(text or "").splitlines()
    start = -1
    for i, line in enumerate(lines):
        if "COMMUNITY ROW" in line:
            start = i
            break
    if start < 0:
        return None
    block: list[str] = []
    for line in lines[start + 1:]:
        if not block and not line.lstrip().startswith("{"):
            continue  # 표와 행 사이의 빈 줄은 넘긴다
        block.append(line)
        if line.rstrip() == "}":
            break
    if not block:
        return None
    try:
        data = json.loads("\n".join(block))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def app_dir() -> Path:
    r"""이력/로그를 보관할 앱 폴더(%APPDATA%\BasaltGUI\bench, 없으면 만든다)."""
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / "BasaltGUI" / "bench"
    d.mkdir(parents=True, exist_ok=True)
    return d


def history_path() -> Path:
    return app_dir() / "bench-history.json"


def _atomic_write_text(path: Path, text: str) -> None:
    """텍스트를 원자적으로 쓴다(같은 폴더 임시 파일 → os.replace).

    config_io 저장과 같은 관례. 중간에 실패해도 기존 파일이 반쯤 잘린 채
    남지 않게 flush+fsync 후 교체하고, 실패 시 임시 파일을 지운다.
    """
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _write_history(history: list[dict]) -> None:
    """이력 파일을 원자적으로 쓴다(_atomic_write_text, config_io 저장과 같은 관례)."""
    _atomic_write_text(history_path(),
                       json.dumps(history, ensure_ascii=False, indent=1))


def logs_dir() -> Path:
    d = app_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _normalize_history_row(row: dict) -> dict:
    """표 포맷터가 숫자를 `:.1f` 등으로 찍다 깨지지 않게 숫자 필드를 보정한다."""
    row = dict(row)
    for key in ("tps", "accept", "draft"):
        v = row.get(key)
        if key in row and (isinstance(v, bool) or not isinstance(v, (int, float))):
            row[key] = None
    return row


def _load_history_data() -> tuple[list[dict], str | None]:
    """이력을 읽어 (목록, 읽기 실패 사유)를 돌려준다.

    파일이 없거나 JSON이 깨진 것은 빈 목록으로 본다. 그 밖의 OSError
    (잠금·권한 등)는 사유를 함께 돌려줘 호출자가 기존 이력을 덮어쓰지 않게 한다.
    """
    p = history_path()
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], None
    except OSError as e:
        return [], f"{type(e).__name__}: {e}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return [], None
    if not isinstance(data, list):
        return [], None
    out = []
    for x in data:
        if not isinstance(x, dict):
            continue
        # 손상 파일에서도 포맷터가 AttributeError/ValueError를 내지 않게 내부 구조를 보정한다.
        rows = x.get("rows")
        if not isinstance(rows, list):
            x = {**x, "rows": []}
        else:
            x = {**x, "rows": [_normalize_history_row(r) for r in rows
                               if isinstance(r, dict)]}
        if not isinstance(x.get("quality"), dict):
            x = {**x, "quality": {}}
        out.append(x)
    return out, None


def load_history() -> list[dict]:
    """저장된 이력을 읽는다(없거나 깨졌으면 빈 목록)."""
    history, _error = _load_history_data()
    return history


def history_with_logs(history: list[dict]) -> list[dict]:
    """로그 파일이 사라진 측정 기록을 뺀 목록을 돌려준다(다시 열어 볼 수 없는 기록).

    log_path가 없는 기록은 결과 표만으로도 볼 수 있으므로 남긴다.
    """
    out = []
    for entry in history:
        log_path = str(entry.get("log_path") or "")
        if not log_path or Path(log_path).exists():
            out.append(entry)
    return out


def append_history(entry: dict, limit: int = HISTORY_LIMIT) -> list[dict]:
    """이력 앞에 새 기록을 넣고 상한만 남겨 저장한다(최신이 0번)."""
    existing, error = _load_history_data()
    if error is not None:
        # 일시적 읽기 실패를 '이력 없음'으로 오해해 기존 이력을 통째로 덮지 않는다.
        raise OSError(
            f"벤치 이력 파일을 읽을 수 없어 저장을 중단했습니다({error})")
    history = [entry] + existing
    history = history[:max(1, int(limit))]
    _write_history(history)
    return history


def delete_history_entry(entry: dict) -> bool:
    """이력 한 건을 지우고 그 로그 파일도 실제로 삭제한다.

    같은 기록인지는 ts·model·log_path로 판단한다. 이력에 없던 항목이면 False.
    로그 파일이 이미 없어도 이력 삭제는 성공으로 본다.
    """
    def key(e: dict) -> tuple:
        return (str(e.get("ts") or ""), str(e.get("model") or ""),
                str(e.get("log_path") or ""))

    history = load_history()
    target = key(entry)
    kept = [e for e in history if key(e) != target]
    if len(kept) == len(history):
        return False
    _write_history(kept)
    log_path = target[2]
    if log_path:
        try:
            Path(log_path).unlink()
        except FileNotFoundError:
            pass
    return True


def save_log(text: str, when: datetime | None = None) -> str:
    """원시 출력을 로그 파일로 저장하고 경로를 돌려준다(오래된 것은 정리)."""
    when = when or datetime.now()
    lines = str(text or "").splitlines()
    if len(lines) > LOG_MAX_LINES:
        # 앞·뒤를 반씩 남긴다. 결과 표는 출력 끝에 있으므로 뒤쪽을 반드시 보존한다.
        # 생략 마커 한 줄을 포함해도 총 줄 수가 LOG_MAX_LINES를 넘지 않게 나눈다.
        keep = LOG_MAX_LINES - 1
        head_n = keep // 2
        tail_n = keep - head_n
        dropped = len(lines) - LOG_MAX_LINES
        lines = (lines[:head_n]
                 + [f"... (중간 {dropped}줄은 생략) ..."]
                 + lines[-tail_n:])
    p = logs_dir() / f"bench-{when:%Y%m%d-%H%M%S}.log"
    # 같은 초에 여러 번 저장돼도 덮어쓰지 않게 뒤에 번호를 붙인다.
    n = 2
    while p.exists():
        p = logs_dir() / f"bench-{when:%Y%m%d-%H%M%S}-{n}.log"
        n += 1
    # 원시 로그도 이력과 같이 원자적으로 쓴다(쓰다 끊겨도 반쯤 잘리지 않게).
    _atomic_write_text(p, "\n".join(lines))
    # 이름순이 아닌 쓴 시각(mtime) 순으로 오래된 것을 지운다(같은 초에 여러 개가
# 생기면 이름의 숫자 순서와 실제 순서가 달라질 수 있으므로).
    old = sorted(logs_dir().glob("bench-*.log"),
                 key=lambda p: p.stat().st_mtime, reverse=True)
    for f in old[LOG_LIMIT:]:
        try:
            f.unlink()
        except OSError:
            pass
    return str(p)


def make_entry(model: str, community: bool, submitter: str, parsed: dict,
               exit_code: int, log_path: str,
               quality_ref: str = "", quality_smoke: bool = False) -> dict:
    """이력 한 건을 만든다(표시/재조회에 쓰는 정보만 담는다)."""
    return {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "model": str(model or ""),
        "community": bool(community),
        "submitter": str(submitter or ""),
        "exit_code": int(exit_code),
        "version": parsed.get("version", ""),
        "power": parsed.get("power", ""),
        "summary": parsed.get("summary", ""),
        "error": parsed.get("error", ""),
        "rows": parsed.get("rows", []),
        "quality": parsed.get("quality", {}),
        "quality_ref": str(quality_ref or ""),
        "quality_smoke": bool(quality_smoke),
        "row_file": parsed.get("row_file", ""),
        "log_path": log_path,
    }


def format_entry_label(entry: dict) -> str:
    """이력 목록에 보여줄 한 줄 라벨."""
    ts = str(entry.get("ts") or "")
    stamp = ""
    if len(ts) >= 16:
        stamp = f"{ts[5:10]} {ts[11:16]}"
    model = Path(str(entry.get("model") or "")).name or "모델"
    # 새 라벨/원본 이름 모두 인식한다(예전 이력과의 호환).
    decode = next((r for r in entry.get("rows", [])
                   if r.get("name") == "tg conv"
                   or r.get("label") in ("decode conv", "생성 · 대화")), None) or {}
    tps = decode.get("tps")
    if isinstance(tps, (int, float)):
        speed = f"decode {tps:.0f} t/s"
    elif entry.get("quality"):
        # 품질 테스트만 돌린 기록은 속도 행이 없다 - 품질 숫자를 보여준다.
        speed = quality_summary(entry["quality"]) or "품질 완료"
    else:
        speed = "완료"
    tag = entry.get("submitter") or ("community" if entry.get("community") else "일반")
    if entry.get("quality_ref"):
        tag += " · 품질"
    return f"[{stamp}] {model} · {speed} · {tag}"


def elapsed_text(seconds: float) -> str:
    """측정에 걸린 시간을 'm분 ss초' 형태로."""
    total = int(max(0.0, float(seconds)))
    if total < 60:
        return f"{total}초"
    return f"{total // 60}분 {total % 60}초"


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def stamp() -> float:
    """테스트에서 시간을 고정할 수 있게 분리한 현재 시각(초).

    경과시간 계산에만 쓰이므로 시스템 시각 변경에 흔들리지 않는 단조 시계를 쓴다.
    """
    return time.monotonic()