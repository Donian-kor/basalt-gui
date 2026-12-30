"""Basalt 설정 파일(basalt_config.json) 모델 레이어.

Qt에 의존하지 않는 순수 파이썬. 읽기/쓰기/검증/백업/BOM 방지/헬스체크를 담당한다.
BOM 주의: 0.9.0 엔진부터는 BOM이 붙은 설정 파일도 허용한다(0.8.0 이하와의 호환을 위해
우리 도구는 BOM을 떼어 메모리로 읽고, 항상 BOM 없는 UTF-8로 저장한다).
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

# 이 도구는 어느 폴더에 있어도 동작한다. 기본값은 Basalt 설치 폴더의 설정 파일.
# BASALT_ROOT는 설치 루트. 압축 해제 방식이라 설치 기록이 없으므로
# bin/basalt.exe를 표식으로 설치 폴더를 찾고, 못 찾으면 C:/basalt로 둔다.
_FALLBACK_ROOT = Path("C:/basalt")


def _is_basalt_root(path: Path) -> bool:
    """폴더에 bin/basalt.exe가 있으면 Basalt 설치 폴더로 본다."""
    return any((path / "bin" / name).is_file() for name in ("basalt.exe", "basalt"))


def _find_basalt_root(candidates=None) -> Path:
    """설치 폴더를 찾는다: BASALT_ROOT 환경 변수 > 후보 폴더 > PATH > 기본값."""
    env = os.environ.get("BASALT_ROOT")
    if env:
        return Path(env)
    if candidates is None:
        candidates = [Path("C:/basalt"), Path.home() / "basalt", Path("D:/basalt")]
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            candidates.append(Path(local_app_data) / "Basalt")
    for candidate in candidates:
        if _is_basalt_root(candidate):
            return candidate
    exe = shutil.which("basalt")
    if exe:
        exe_path = Path(exe)
        root = exe_path.parent.parent if exe_path.parent.name.lower() == "bin" else exe_path.parent
        if _is_basalt_root(root):
            return root
    return _FALLBACK_ROOT


BASALT_ROOT = _find_basalt_root()
DEFAULT_CONFIG = BASALT_ROOT / "basalt_config.json"

BACKUP_KEEP_LIMIT = 1   # 자동 백업은 최근 1개만 남긴다(파일명에 날짜·시각 포함).

# 이 기계(Ryzen 5 9600 / RTX 5060 8GB / 32GB)에서 이번 세션에 검증된 최적값.
# 값은 측정 로그 기반이며, 각 항목의 도움말(라벨 툴팁)에 근거가 적혀 있다.
MACHINE_OPTIMAL = {
    ("models", 0, "gpu"): "0",
    ("models", 0, "kv"): "nvfp4",
    ("models", 0, "max-context"): 122880,
    ("models", 0, "max-running"): 1,
    ("models", 0, "drafter"): "mtp",
    ("models", 0, "spec"): 8,
    ("models", 0, "fit-max-tokens"): True,
    ("models", 0, "vision"): "off",
    ("models", 0, "reasoning-budget-tokens"): 0,
    ("engine", "vram-reserve-mib"): 1024,
    ("engine", "ram-reserve-mib"): 4096,
    ("engine", "resident-budget-gib"): 9,
    ("engine", "checkpoint-pool-mib"): 2048,
    ("engine", "prefill-cpu-share"): 0.50,
    ("engine", "pool-workers"): 4,
    ("engine", "ple-io"): "direct",
    ("engine", "stall-seconds"): 300,
    ("server", "host"): "127.0.0.1",
    ("server", "port"): 8080,
    ("server", "open"): True,
}

# 메모리 여유 우선 프리셋: 속도를 내려주는 대신 VRAM/RAM을 가장 아낀다.
MEMORY_LEAN = {
    ("models", 0, "kv"): "nvfp4",
    ("models", 0, "max-context"): 61440,
    ("models", 0, "drafter"): "mtp",
    ("models", 0, "spec"): 0,
    ("models", 0, "vision"): "off",
    ("engine", "resident-budget-gib"): 5,
    ("engine", "ram-reserve-mib"): 4096,
    ("engine", "pool-workers"): 4,
}

# 0.8.0부터 q4_0은 Qwen4·Flash-Next에서 제거됐다(nvfp4의 다른 철자). 남아 있으면 경고한다.
FOUR_BIT_KV = {"nvfp4", "k8v4", "k8v5"}

# 다른 컴퓨터에서도 안전하게 권할 수 있는 공식 기본값/보편적인 선택만 모은다.
# 메모리 크기처럼 컴퓨터마다 달라지는 항목(resident-budget-gib, pool-workers 등)은
# 일부러 넣지 않는다. 그런 항목의 추천 버튼은 이 PC가 아닐 때 꺼진다.
UNIVERSAL_RECOMMENDATIONS = {
    ("models", 0, "gpu"): "0",
    ("models", 0, "kv"): "int8",
    ("models", 0, "max-running"): 1,
    ("models", 0, "spec"): 8,
    ("models", 0, "fit-max-tokens"): True,
    ("models", 0, "vision"): "off",
    ("models", 0, "reasoning-budget-tokens"): 0,
    ("engine", "ram-reserve-mib"): 2048,
    ("engine", "ple-io"): "direct",
    ("server", "host"): "127.0.0.1",
    ("server", "port"): 8080,
    ("server", "open"): False,
    ("server", "max-loaded-models"): 1,
    ("server", "max-queue"): 0,
    ("server", "queue-timeout"): 0.0,
}


# 엔진 기본값: 설정 파일에 키를 넣지 않았을 때 Basalt 엔진이 쓰는 값.
# Basalt 0.12.0 docs/configuration/index.md의 기본값 표에서 가져왔다.
# REMOVE_KEY는 "키를 지워 엔진이 직접 고르게 한다"는 뜻이다(auto·모델별 값·꺼짐).
class _RemoveKey:
    def __repr__(self) -> str:
        return "REMOVE_KEY"


REMOVE_KEY = _RemoveKey()

ENGINE_DEFAULTS = {
    # ---- 모델 (모델 파일 경로는 그대로 둔다) ----
    ("models", 0, "adapter"): REMOVE_KEY,          # LoRA/제어 벡터 없음
    ("models", 0, "gpu"): "0",
    ("models", 0, "gpu-mode"): REMOVE_KEY,         # 카드 한 장이면 없음
    ("models", 0, "gpu-share"): REMOVE_KEY,        # 모드별 자동
    ("models", 0, "kv"): "fp16",                   # Qwen4·Flash-Next 계열 기본
    ("models", 0, "max-context"): 8192,
    ("models", 0, "max-running"): 1,
    ("models", 0, "kv-pool"): REMOVE_KEY,          # 기본 켜짐(true)
    ("models", 0, "kv-resident"): REMOVE_KEY,      # 기본 0(끔)
    ("models", 0, "kv-disk"): REMOVE_KEY,          # 기본 꺼짐
    ("models", 0, "drafter"): REMOVE_KEY,          # 모델·카드 수에 따라 엔진이 고름
    ("models", 0, "spec"): REMOVE_KEY,             # 모델별 기본값
    ("models", 0, "suffix-draft"): 3,
    ("models", 0, "fit-max-tokens"): False,        # 기본 꺼짐
    ("models", 0, "vision"): "off",
    ("models", 0, "temperature"): REMOVE_KEY,      # 모델 파일의 sampling 기본값
    ("models", 0, "top-p"): REMOVE_KEY,
    ("models", 0, "top-k"): REMOVE_KEY,
    ("models", 0, "min-p"): REMOVE_KEY,
    ("models", 0, "presence-penalty"): REMOVE_KEY,
    ("models", 0, "frequency-penalty"): REMOVE_KEY,
    ("models", 0, "repetition-penalty"): REMOVE_KEY,
    ("models", 0, "penalty-last-n"): REMOVE_KEY,
    ("models", 0, "seed"): REMOVE_KEY,             # 요청마다 랜덤
    ("models", 0, "reasoning-budget-tokens"): 0,
    ("models", 0, "reasoning-effort"): REMOVE_KEY,  # 템플릿 기본
    ("models", 0, "answer-room"): "auto",
    ("models", 0, "thinking-max-codeblocks"): 0,
    ("models", 0, "thinking-loop-tokens"): 256,
    ("models", 0, "idle-unload"): 0,
    ("models", 0, "idle-sleep"): 0,
    ("models", 0, "media-cache"): False,
    ("models", 0, "vision-cache-mib"): 1024,
    ("models", 0, "grammar"): True,                # 기본 켜짐
    ("models", 0, "terse"): False,
    # ---- 엔진 ----
    ("engine", "vram-reserve-mib"): REMOVE_KEY,    # 모델별 여유값을 엔진이 고름
    ("engine", "ram-reserve-mib"): 2048,
    ("engine", "resident-budget-gib"): REMOVE_KEY,  # auto
    ("engine", "expert-cache"): REMOVE_KEY,        # auto
    ("engine", "checkpoint-pool-mib"): 4096,
    ("engine", "peer-reserve-mib"): REMOVE_KEY,    # 기본 600MiB
    ("engine", "mmap-experts"): False,
    ("engine", "expert-profile-save"): REMOVE_KEY,  # 기본 꺼짐
    ("engine", "expert-profile-save-every"): 10,
    ("engine", "prefill-cpu-share"): 0.6,
    ("engine", "pool-workers"): REMOVE_KEY,        # 자동
    ("engine", "pool-affinity"): "auto",
    ("engine", "ple-io"): "direct",
    ("engine", "stall-seconds"): 60,
    ("engine", "conversation-idle-seconds"): 0,
    ("engine", "conversation-cache-page-lock"): "on",
    ("engine", "conversation-cache-park-mode"): "auto",
    ("engine", "late-edit-checkpoint"): False,
    ("engine", "no-prompt-split"): False,
    ("engine", "draft-vocab"): REMOVE_KEY,         # 팩 기본값
    # ---- 서버 ----
    ("server", "host"): "127.0.0.1",
    ("server", "port"): 8080,
    ("server", "open"): False,
    ("server", "log-colors"): "auto",
    ("server", "web-host"): REMOVE_KEY,
    ("server", "web-port"): REMOVE_KEY,            # 한 포트로 함께 제공
    ("server", "listen-fd"): REMOVE_KEY,
    ("server", "max-loaded-models"): 1,
    ("server", "max-queue"): 0,
    ("server", "queue-timeout"): 0.0,
    ("server", "pool-spread"): False,
    ("server", "health-loading"): REMOVE_KEY,      # 200
    ("server", "totals-file"): REMOVE_KEY,         # <설정>.totals.json 자동
}


def _parse_gpu_query(text: str) -> tuple[str, int | None]:
    """nvidia-smi CSV 한 줄('이름, MiB')을 (이름, VRAM MiB)로 바꾼다."""
    for line in str(text or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0]:
            try:
                return parts[0], int(float(parts[1]))
            except ValueError:
                continue
    return "", None


def _is_reference_hardware(cpu_name, ram_gib, gpu_name, vram_mib) -> bool:
    """MACHINE_OPTIMAL을 측정했던 기준 PC(Ryzen 5 9600 / RTX 5060 8GB / 32GB)인지."""
    cpu = str(cpu_name or "").upper()
    gpu = str(gpu_name or "").upper()
    # 기준 PC의 CPU는 Ryzen 5 9600이지만, 같은 계열의 '9600X' 표기도 허용한다.
    # 'RYZEN'도 함께 확인해 숫자만 비슷한 다른 CPU(i5-9600K 등)가 끼어들지 않게 한다.
    return ("RYZEN" in cpu and "9600" in cpu
            and "RTX 5060" in gpu and "RTX 5060 TI" not in gpu
            and bool(vram_mib) and vram_mib <= 9000
            and bool(ram_gib) and ram_gib >= 30)


def _detect_cpu_name() -> str:
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                return str(value).strip()
        except Exception:  # noqa: BLE001
            pass
    return platform.processor() or platform.machine()


def _detect_ram_gib() -> float | None:
    if os.name == "nt":
        try:
            import ctypes

            class _MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemoryStatus()
            stat.dwLength = ctypes.sizeof(stat)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return stat.ullTotalPhys / (1024 ** 3)
        except Exception:  # noqa: BLE001
            pass
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / (1024 ** 3)
    except Exception:  # noqa: BLE001
        return None


def _detect_gpu() -> tuple[str, int | None]:
    candidates = [shutil.which("nvidia-smi")]
    if os.name == "nt":
        candidates.append(r"C:\Windows\System32\nvidia-smi.exe")
    exe = next((p for p in candidates if p and Path(p).is_file()), None)
    if not exe:
        return "", None
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        run = subprocess.run(
            [exe, "--query-gpu=name,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=3, **kwargs)
    except Exception:  # noqa: BLE001 - GPU를 못 읽으면 추천만 보수적으로 제한한다
        return "", None
    return _parse_gpu_query(run.stdout or run.stderr)


def detect_hardware() -> dict:
    """이 컴퓨터의 CPU/RAM/GPU를 읽어 기준 PC 여부를 판정한다(실패해도 예외 없음)."""
    try:
        cpu_name = _detect_cpu_name()
    except Exception:  # noqa: BLE001
        cpu_name = ""
    try:
        ram_gib = _detect_ram_gib()
    except Exception:  # noqa: BLE001
        ram_gib = None
    try:
        gpu_name, vram_mib = _detect_gpu()
    except Exception:  # noqa: BLE001
        gpu_name, vram_mib = "", None
    return {
        "cpu_name": cpu_name,
        "cpu_count": os.cpu_count(),
        "ram_gib": ram_gib,
        "gpu_name": gpu_name,
        "vram_mib": vram_mib,
        "is_reference": _is_reference_hardware(cpu_name, ram_gib, gpu_name, vram_mib),
    }

# 숫자여야 하는 필드: 경로 -> "int" | "float". 문자열 숫자가 아닌 값은 ConfigError.
_NUMERIC_FIELDS = {
    ("models", 0, "max-context"): "int",
    ("models", 0, "max-running"): "int",
    ("models", 0, "spec"): "int",
    ("models", 0, "suffix-draft"): "int",  # fields.py의 프롬프트 룩업 필드와 정합
    ("models", 0, "temperature"): "float",
    ("models", 0, "presence-penalty"): "float",
    ("models", 0, "repetition-penalty"): "float",
    ("models", 0, "penalty-last-n"): "int",
    ("models", 0, "reasoning-budget-tokens"): "int",
    ("models", 0, "thinking-max-codeblocks"): "int",
    ("models", 0, "top-p"): "float",
    ("models", 0, "top-k"): "int",
    ("models", 0, "min-p"): "float",
    ("models", 0, "frequency-penalty"): "float",
    ("models", 0, "seed"): "int",
    ("models", 0, "thinking-loop-tokens"): "int",
    ("models", 0, "idle-unload"): "int",
    ("models", 0, "idle-sleep"): "int",
    # kv-resident는 0.12.0부터 host/auto 문자열도 허용하므로 숫자 강제 목록에서 뺀다.
    ("models", 0, "vision-cache-mib"): "int",  # 0.11.0 신설: 미디어 임베딩 캐시 MiB
    ("engine", "vram-reserve-mib"): "int",
    ("engine", "ram-reserve-mib"): "int",
    ("engine", "resident-budget-gib"): "int",
    ("engine", "checkpoint-pool-mib"): "int",
    ("engine", "prefill-cpu-share"): "float",
    ("engine", "pool-workers"): "int",
    ("engine", "stall-seconds"): "int",
    ("engine", "conversation-idle-seconds"): "int",
    ("engine", "expert-profile-save-every"): "int",
    ("server", "port"): "int",
    ("server", "web-port"): "int",
    ("server", "max-loaded-models"): "int",
    ("server", "max-queue"): "int",
    ("server", "queue-timeout"): "float",
    ("server", "listen-fd"): "int",            # 0.11.0 신설(Linux 전용): 소켓 FD
}


class ConfigError(Exception):
    """설정 파일을 읽거나 쓸 수 없을 때."""


def _has_bom(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(3) == b"\xef\xbb\xbf"


def load(path: str | Path) -> tuple[dict, bool]:
    """JSON 설정을 읽는다. (설정, BOM 있었는지 여부)를 돌려준다.

    BOM이 붙은 파일도 utf-8-sig로 읽어 정상 로드한다(저장 시 BOM 없이 고쳐진다).
    구조가 이상하거나 숫자 필드에 숫자가 아닌 값이 있으면 한국어 ConfigError를 낸다.
    """
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"설정 파일이 없습니다: {p}")
    try:
        had_bom = _has_bom(p)
    except OSError as e:
        raise ConfigError(f"설정 파일을 읽을 수 없습니다: {p}\n{e}") from e
    try:
        # utf-8-sig는 처음의 BOM만 떼고 읽는다(BOM이 없으면 일반 utf-8과 같다).
        with open(p, encoding="utf-8-sig") as f:
            cfg = json.load(f)
    except json.JSONDecodeError as e:
        raise ConfigError(f"JSON 파싱 실패: {e}") from e
    except UnicodeDecodeError as e:
        raise ConfigError(f"설정 파일을 UTF-8로 읽을 수 없습니다: {e}") from e
    except OSError as e:
        raise ConfigError(f"설정 파일을 읽을 수 없습니다: {p}\n{e}") from e
    if not isinstance(cfg, dict):
        raise ConfigError("설정 파일 최상단은 객체({})여야 합니다")
    _validate_structure(cfg)
    _coerce_numeric_fields(cfg)
    return cfg, had_bom


def _validate_structure(cfg: dict) -> None:
    """models/engine/server 구조를 확인한다. 없는 engine/server는 빈 dict로 만든다."""
    models = cfg.get("models")
    if not isinstance(models, list) or not models:
        raise ConfigError(
            "설정 구조 오류: models는 비어 있지 않은 목록이어야 합니다. "
            "파일이 손상됐거나 다른 JSON 파일일 수 있습니다.")
    if not isinstance(models[0], dict):
        raise ConfigError(
            "설정 구조 오류: models의 첫 항목은 객체({})여야 합니다. "
            "파일이 손상됐거나 다른 JSON 파일일 수 있습니다.")
    for key in ("engine", "server"):
        if key not in cfg:
            cfg[key] = {}
        elif not isinstance(cfg[key], dict):
            raise ConfigError(
                f"설정 구조 오류: {key}는 객체({{}})여야 합니다. "
                "파일이 손상됐거나 다른 JSON 파일일 수 있습니다.")


def _coerce_numeric_fields(cfg: dict) -> None:
    """숫자 필드를 int/float로 맞춘다. '12k' 같은 문자열이면 ConfigError."""
    for path, kind in _NUMERIC_FIELDS.items():
        if not has_path(cfg, path):
            continue
        v = get_path(cfg, path)
        label = ".".join(str(p) for p in path)
        if isinstance(v, bool):
            raise ConfigError(f"설정값 오류: {label}에는 숫자가 아닌 값 {v!r}이(가) 있습니다.")
        if kind == "int":
            if isinstance(v, int):
                continue
            if isinstance(v, float) and v.is_integer():
                set_path(cfg, path, int(v))
                continue
            if isinstance(v, str):
                try:
                    set_path(cfg, path, int(v.strip()))
                    continue
                except ValueError:
                    pass
            raise ConfigError(
                f"설정값 오류: {label}에는 정수여야 합니다('12k' 같은 글자는 넣을 수 없습니다): {v!r}")
        else:  # float
            if isinstance(v, (int, float)):
                set_path(cfg, path, float(v))
                continue
            if isinstance(v, str):
                try:
                    set_path(cfg, path, float(v.strip()))
                    continue
                except ValueError:
                    pass
            raise ConfigError(
                f"설정값 오류: {label}에는 숫자여야 합니다('12k' 같은 글자는 넣을 수 없습니다): {v!r}")


def save(path: str | Path, cfg: dict, prune: bool = True) -> str:
    """백업 후 BOM 없는 UTF-8로 원자적으로 저장. 백업 파일 경로를 돌려준다.

    저장할 파일이 원래 없었으면 백업을 만들지 않았으므로 ""를 돌려준다.
    같은 폴더의 임시 파일에 먼저 쓰고 flush+fsync한 뒤 os.replace로 바꾼다.
    중간에 실패하면 임시 파일을 지우고 ConfigError를 내므로 파일이 반쯤 깨지지 않는다.
    저장에 성공하면 prune=True일 때 오래된 자동 백업을 BACKUP_KEEP_LIMIT개까지만 남긴다.
    """
    p = Path(path)
    now = datetime.now()
    # 초 단위에 밀리초(마이크로초 앞 3자리)를 붙여 같은 초의 두 저장이 덮어쓰지 않게 한다.
    stamp = now.strftime("%Y%m%d-%H%M%S-%f")[:-3]
    backup = p.with_name(f"{p.name}.bak-{stamp}")
    backup_made = False
    tmp_path: Path | None = None
    try:
        if p.exists():
            shutil.copy2(p, backup)
            backup_made = True
        fd, tmp_name = tempfile.mkstemp(
            dir=str(p.parent), prefix=f".{p.name}.", suffix=".tmp")
        tmp_path = Path(tmp_name)
        # encoding='utf-8' 은 BOM을 쓰지 않는다 (utf-8-sig만 BOM).
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, p)
        tmp_path = None
    except Exception as e:  # noqa: BLE001 - 디스크 오류를 ConfigError로 감싸 보여준다
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise ConfigError(f"저장 실패: {p}\n{e}") from e
    # 자동 백업이 무한히 쌓이지 않게 오래된 것부터 정리한다(실패해도 저장은 성공).
    # 방금 만든 백업을 최우선으로 남긴다(copy2가 원본 수정시각을 물려와
    # 수정시각 순으로는 기존 백업보다 오래된 것으로 보일 수 있기 때문).
    # 복원(restore)은 사용자가 고른 백업을 포함한 기존 복원 지점을 지우지 않는다.
    if prune:
        try:
            existing = backups(p)
            ordered = ([backup] if backup_made and backup in existing else []) + \
                [x for x in existing if x != backup]
            for old_backup in ordered[BACKUP_KEEP_LIMIT:]:
                try:
                    old_backup.unlink()
                except OSError:
                    pass
        except OSError:
            pass
    return str(backup) if backup_made else ""


def backups(path: str | Path) -> list[Path]:
    """백업 파일을 최신순으로. basalt_config.json.bak-* 패턴."""
    p = Path(path)

    def _mtime(x: Path) -> float:
        try:
            return x.stat().st_mtime
        except OSError:
            return 0.0

    items = sorted(p.parent.glob(f"{p.name}.bak-*"), key=_mtime, reverse=True)
    return [x for x in items if x.is_file()]


def restore(path: str | Path, backup: str | Path) -> dict:
    """백업 파일에서 설정을 읽어 현재 파일로 덮어쓴다(덮어쓰기 전 자동 백업).

    다른 백업(복원 지점)들은 정리하지 않고 그대로 남겨 여러 번 되돌릴 수 있게 한다.
    """
    p = Path(path)
    cfg, _had_bom = load(backup)
    save(p, cfg, prune=False)
    return cfg


def _list_files(root: str | Path, subdir: str, pattern: str) -> list[str]:
    """root/subdir 아래 pattern에 맞는 파일만 정렬된 상대경로 문자열로 돌려준다.

    폴더가 없거나 읽을 수 없으면 빈 목록. 폴더는 제외한다.
    """
    base = Path(root)
    try:
        entries = list((base / subdir).glob(pattern))
    except OSError:
        return []
    out: list[str] = []
    for p in entries:
        try:
            if not p.is_file():
                continue
            out.append(p.relative_to(base).as_posix())
        except (OSError, ValueError):
            continue
    return sorted(out)


def _is_later_pack_part(name: str) -> bool:
    """여러 파일로 나뉜 팩의 1번이 아닌 파트(NAME-02.basalt 등)인지(0.8.0부터)."""
    match = re.search(r"-(\d{2})\.basalt$", str(name or ""), re.IGNORECASE)
    return bool(match and match.group(1) != "01")


def list_models(root: str | Path) -> list[str]:
    """root/models 폴더 아래의 *.basalt 모델 팩을 정렬된 상대경로 문자열로 돌려준다.

    반환 예: ["models/qwen-coder-30b.basalt", ...] (항상 / 구분자, models/ 접두어).
    폴더가 없거나 읽을 수 없으면 빈 목록. 파일만 세고 폴더는 제외한다.
    나뉜 팩은 1번 파트(NAME-01.basalt)만 돌려준다(0.8.0부터 엔진이 1번만 받는다).
    """
    return [p for p in _list_files(root, "models", "*.basalt")
            if not _is_later_pack_part(p)]


def list_profiles(root: str | Path) -> list[str]:
    """root/data/profiles 폴더 아래의 *.prof 프로필을 정렬된 상대경로로 돌려준다.

    반환 예: ["data/profiles/qwen4exp-40x256.prof", ...] (항상 / 구분자).
    폴더가 없거나 읽을 수 없으면 빈 목록. 파일만 세고 폴더는 제외한다.
    """
    return _list_files(root, "data/profiles", "*.prof")


def _safe_int(v, default: int = 0) -> int:
    if isinstance(v, bool):
        return default
    try:
        return int(float(v)) if isinstance(v, str) else int(v)
    except (TypeError, ValueError):
        return default


_ADAPTER_KEYS = {"file", "scale", "layers", "mode", "decode-only"}


def _validate_adapter_item(item: dict, name: str) -> list[str]:
    """0.12.0 adapter 객체 하나의 형식을 검사한다."""
    out: list[str] = []
    file = item.get("file")
    if not isinstance(file, str) or not file.strip():
        out.append(f"{name}.file은 어댑터 파일 경로여야 합니다.")
    unknown = sorted(set(item) - _ADAPTER_KEYS)
    if unknown:
        out.append(f"{name}에 모르는 항목이 있습니다: {', '.join(unknown)}")
    if "scale" in item:
        scale = item.get("scale")
        if (isinstance(scale, bool) or not isinstance(scale, (int, float))
                or scale == 0):
            out.append(f"{name}.scale은 0이 아닌 숫자여야 합니다.")
    if "layers" in item:
        layers = item.get("layers")
        if (not isinstance(layers, (list, tuple)) or len(layers) != 2
                or any(isinstance(x, bool) or not isinstance(x, int) or x < 0
                       for x in layers)):
            out.append(f"{name}.layers는 [첫 레이어, 마지막 레이어] 정수 2개여야 합니다.")
    if "mode" in item and item.get("mode") not in ("add", "project"):
        out.append(f"{name}.mode는 add 또는 project여야 합니다.")
    if "decode-only" in item and not isinstance(item.get("decode-only"), bool):
        out.append(f"{name}.decode-only는 true 또는 false여야 합니다.")
    return out


def _validate_adapter(value, prefix: str = "adapter") -> list[str]:
    """0.12.0 adapter 값(경로·객체·목록)의 형식을 검사한다."""
    if isinstance(value, str):
        if not value.strip():
            return [f"{prefix}가 빈 문자열입니다. 비우려면 항목을 지우세요."]
        return []
    if isinstance(value, dict):
        return _validate_adapter_item(value, prefix)
    if isinstance(value, list):
        if not value:
            return [f"{prefix} 목록이 비어 있습니다. 비우려면 항목을 지우세요."]
        out: list[str] = []
        for i, item in enumerate(value):
            name = f"{prefix}[{i}]"
            if isinstance(item, str):
                if not item.strip():
                    out.append(f"{name}이 빈 문자열입니다.")
            elif isinstance(item, dict):
                out.extend(_validate_adapter_item(item, name))
            else:
                out.append(f"{name}은 파일 경로 또는 객체여야 합니다.")
        return out
    return [f"{prefix}는 파일 경로·객체·목록 중 하나여야 합니다."]


def validate(cfg: dict) -> list[str]:
    """저장 전 확인할 경고 문장들(한국어). 치명적 오류가 아니면 저장은 허용.

    구조가 이상해도 예외 없이 경고로 돌려준다(방어).
    """
    out: list[str] = []
    if not isinstance(cfg, dict):
        return ["설정 전체가 객체({})가 아닙니다. 저장 전에 파일을 확인하세요."]
    models = cfg.get("models")
    if not isinstance(models, list) or not models or not isinstance(models[0], dict):
        out.append("models 설정이 비어 있거나 잘못됐습니다. 파일 구조를 확인하세요.")
        m = {}
    else:
        m = models[0]
    kv = m.get("kv")
    spec = _safe_int(m.get("spec", 0) or 0)
    vision = m.get("vision")
    ctx = _safe_int(m.get("max-context", 0) or 0)
    eng = cfg.get("engine", {})
    if not isinstance(eng, dict):
        out.append("engine 설정이 잘못됐습니다. 파일 구조를 확인하세요.")
        eng = {}
    budget = _safe_int(eng.get("resident-budget-gib", 0) or 0)

    if kv == "q4_0":
        out.append("kv=q4_0은 0.8.0에서 Qwen4·Flash-Next에서 제거됐습니다. "
                   "같은 값을 쓰는 nvfp4로 바꾸세요.")
    elif kv in FOUR_BIT_KV:
        out.append("선택한 KV는 4-bit 계열입니다. 'KV 상주 셀'(kv-resident)과 함께 쓸 수 없습니다 — "
                   "4bit 계열을 쓰려면 kv-resident를 0(또는 항목 없음)으로 두세요.")
    if "kv-pool" in m:
        kv_pool = m.get("kv-pool")
        if kv_pool is False or kv_pool == "off":
            out.append("kv-pool=false(off)는 0.8.0에서 제거됐습니다. "
                       "true(on)나 \"full\", 토큰 수로 바꾸세요.")
        elif kv_pool is True or kv_pool == "on":
            pass
        elif kv_pool == "full":
            out.append("kv-pool=full: 슬롯마다 컨텍스트 전체를 시작부터 확보합니다. "
                       "시작이 무겁고 전문가 캐시가 줄어들 수 있습니다.")
        elif isinstance(kv_pool, int) and not isinstance(kv_pool, bool) and kv_pool >= 0:
            out.append("kv-pool에 토큰 수가 적혀 있습니다. 시작부터 그만큼의 KV를 확보하므로 "
                       "전문가 캐시가 줄고, 너무 크면 시작이 거부될 수 있습니다.")
        elif isinstance(kv_pool, str) and re.fullmatch(r"\d+(\.\d+)?[kKmM]?", kv_pool.strip()):
            out.append("kv-pool에 토큰 수가 적혀 있습니다. 시작부터 그만큼의 KV를 확보하므로 "
                       "전문가 캐시가 줄고, 너무 크면 시작이 거부될 수 있습니다.")
        else:
            out.append(f"kv-pool 값이 잘못됐습니다: {kv_pool!r} "
                       "(true, \"full\" 또는 토큰 수여야 합니다).")
    # 0.12.0: kv-resident는 셀 수(int/숫자 문자열) 또는 host/auto를 받는다.
    kvr_raw = m.get("kv-resident")
    kvr = 0
    kvr_mode = ""
    if kvr_raw is not None and kvr_raw != "":
        if isinstance(kvr_raw, bool):
            out.append(f"kv-resident 값이 잘못됐습니다: {kvr_raw!r} "
                       "(셀 수, host, auto, 0 중 하나여야 합니다).")
        elif isinstance(kvr_raw, (int, float)):
            if isinstance(kvr_raw, float) and not kvr_raw.is_integer():
                out.append(f"kv-resident 값이 잘못됐습니다: {kvr_raw!r} "
                           "(셀 수는 정수여야 합니다).")
            else:
                kvr = int(kvr_raw)
        elif isinstance(kvr_raw, str):
            text = kvr_raw.strip().lower()
            if text in ("host", "auto"):
                kvr_mode = text
            elif text in ("", "0"):
                kvr = 0
            elif re.fullmatch(r"[+-]?\d+", text):
                kvr = int(text)
            else:
                out.append(f"kv-resident 값이 잘못됐습니다: {kvr_raw!r} "
                           "(셀 수, host, auto, 0 중 하나여야 합니다).")
        else:
            out.append(f"kv-resident 값이 잘못됐습니다: {kvr_raw!r} "
                       "(셀 수, host, auto, 0 중 하나여야 합니다).")
    if kvr and kvr < 20480:
        out.append(f"kv-resident는 최소 20480입니다(현재 {kvr}). 0(또는 항목 없음)은 스트리밍을 쓰지 않습니다.")
    kv_disk = str(m.get("kv-disk") or "").strip()
    if kv_disk:
        if kv not in ("int8", "fp16"):
            out.append("kv-disk는 kv=int8 또는 fp16일 때만 동작합니다. kv를 int8(또는 fp16)로 바꾸세요.")
        if kvr < 20480:
            out.append("kv-disk는 kv-resident를 20480 이상 숫자로 직접 지정해야 합니다(host/auto는 안 됩니다).")
    # 0.12.0: 어댑터 설정(경로·객체·목록)의 형식을 검사한다.
    if isinstance(models, list):
        for idx, entry in enumerate(models):
            if isinstance(entry, dict) and "adapter" in entry:
                prefix = "adapter" if idx == 0 else f"models[{idx}].adapter"
                out.extend(_validate_adapter(entry.get("adapter"), prefix))
    vcm = m.get("vision-cache-mib")
    if vcm is not None and _safe_int(vcm) < 0:
        out.append("vision-cache-mib는 0 이상이어야 합니다(0 = 사용 후 폐기).")
    if spec in (0, 1):
        out.append(f"spec={spec}: 예측 드래프터를 로드하지 않습니다. "
                   "생성 속도가 느려질 수 있습니다.")
    # 0.9.0: 모델별 제약을 아는 만큼 미리 알린다(예: Mistral 5 Nano).
    gpu_mode = str(m.get("gpu-mode") or "").strip().lower()
    gpu_text = str(m.get("gpu") or "")
    if "," in gpu_text and not gpu_mode:
        out.append("gpu에 카드가 여러 장인데 gpu-mode가 없습니다. 서버가 시작을 거부합니다"
                   "(peer/split/pool 중 선택).")
    if gpu_mode == "split":
        out.append("gpu-mode=split: 일부 모델(예: Mistral 5 Nano)은 layer split을 거부합니다. "
                   "시작 오류가 나면 peer나 한 장으로 바꾸세요.")
    if gpu_mode == "tensor":
        # 0.11.0: 두 카드가 모든 레이어를 나눠 계산한다(지원 모델 한정).
        if "," not in gpu_text:
            out.append("gpu-mode=tensor: 카드 두 장이 필요합니다. gpu에 '0,1'처럼 두 장을 적으세요.")
        out.append("gpu-mode=tensor: Qwen4-35B-A3B·Mistral 5 Nano만 지원합니다(0.11.0). "
                   "RTX 50(sm_120) 두 장이 필요하고 Mistral 5 Nano는 한 슬롯·vision off 조건입니다.")
    if vision not in (None, "off", "dynamic"):
        out.append(f"vision={vision}: 일부 모델(예: Mistral 5 Nano)은 dynamic만 허용합니다"
                   "(cpu·GPU 번호는 거부).")
    idle_sleep = m.get("idle-sleep")
    if idle_sleep is not None and _safe_int(idle_sleep) > 0 and platform.system() != "Linux":
        out.append("idle-sleep은 Linux 전용입니다. Windows에서는 동작하지 않습니다.")
    idle = eng.get("conversation-idle-seconds")
    if idle is not None and _safe_int(idle) < 0:
        out.append("conversation-idle-seconds는 0 이상이어야 합니다(0 = 만료 안 함).")
    reserve = eng.get("peer-reserve-mib")
    if reserve is not None:
        values = reserve if isinstance(reserve, list) else [reserve]
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in values):
            out.append(f"peer-reserve-mib 값이 잘못됐습니다: {reserve!r} "
                       "(0 이상의 MiB 숫자 또는 카드별 숫자 목록이어야 합니다).")
    if vision == "off":
        out.append("vision=off: 이미지가 들어온 요청은 오류가 납니다. 이미지를 쓸 일이 "
                   "있으면 dynamic으로 두세요.")
    if ctx < 8192:
        out.append(f"max-context가 {ctx}로 엔진 기본(8192)보다 작습니다.")
    if budget <= 0:
        out.append("resident-budget-gib가 0이면 RAM 상주 전문가를 쓰지 않습니다(느려짐).")
    server = cfg.get("server", {})
    if not isinstance(server, dict):
        out.append("server 설정이 잘못됐습니다. 파일 구조를 확인하세요.")
        server = {}
    host = server.get("host")
    if host is not None:
        host_text = str(host).strip()
        if host_text and host_text not in ("127.0.0.1", "localhost"):
            out.append(f"서버 주소가 {host}입니다. 외부에서 접근될 수 있어 보안에 주의하세요.")
    web_port = server.get("web-port")
    if server.get("web-host") and not web_port:
        out.append("web-host만 있고 web-port가 없습니다. 서버가 시작을 거부합니다.")
    if web_port is not None and not (web_port == 0 and not isinstance(web_port, bool)):
        web_port_value = _safe_int(web_port)
        api_port = _safe_int(server.get("port", 8080) or 8080)
        if web_port_value == api_port:
            out.append("web-port가 port와 같습니다. 웹 포트 분리는 서로 다른 포트여야 합니다.")
        elif not (1 <= web_port_value <= 65535):
            out.append(f"web-port가 {web_port!r}이라 잘못됐습니다(1~65535여야 합니다).")
    max_loaded = server.get("max-loaded-models")
    if max_loaded is not None:
        max_loaded_value = _safe_int(max_loaded)
        model_count = len(models) if isinstance(models, list) else 0
        if max_loaded_value < 1:
            out.append("max-loaded-models는 1 이상이어야 합니다. 비우려면 이 항목을 지우세요.")
        elif max_loaded_value > 1 and model_count < 2:
            out.append("max-loaded-models가 2 이상인데 설정된 모델이 1개뿐입니다. "
                       "서로 다른 카드를 쓰는 모델이 2개 이상 있어야 시작됩니다.")
    max_queue = server.get("max-queue")
    if max_queue is not None and _safe_int(max_queue) < 0:
        out.append("max-queue는 0 이상이어야 합니다(0 = 제한 없음).")
    queue_timeout = server.get("queue-timeout")
    if queue_timeout is not None:
        try:
            if float(queue_timeout) < 0:
                out.append("queue-timeout은 0 이상이어야 합니다(0 = 제한 없음).")
        except (TypeError, ValueError):
            out.append(f"queue-timeout 값이 잘못됐습니다: {queue_timeout!r}")
    listen_fd = server.get("listen-fd")
    if listen_fd is not None and _safe_int(listen_fd) > 0 and platform.system() != "Linux":
        out.append("listen-fd는 Linux 전용입니다(systemd 소켓 활성화). Windows에서는 설정하지 마세요.")
    model_path = str(m.get("model", ""))
    if _is_later_pack_part(model_path):
        out.append("여러 파일로 나뉜 팩은 1번 파트(-01)만 고를 수 있습니다: "
                   f"{model_path}")
    if model_path:
        direct = BASALT_ROOT / model_path
        absolute = Path(model_path)
        if not direct.exists() and not absolute.exists():
            out.append(f"모델 파일을 찾을 수 없습니다: {model_path}")
    return out


def diff(before: dict, after: dict, watched: list[tuple]) -> list[str]:
    """wanted 키들의 변경 내역을 '항목: 이전 → 이후' 문자열로.
    models[0] 같은 리스트 경로도 get_path가 처리한다."""
    lines = []
    for path in watched:
        old, new = get_path(before, path), get_path(after, path)
        if old != new:
            label = ".".join(str(p) for p in path)
            lines.append(f"{label}: {old} → {new}")
    return lines


def get_path(cfg: dict, path: tuple):
    """('models', 0, 'kv') 같은 중첩 경로로 값을 읽는다(없으면 None)."""
    cur = cfg
    for p in path:
        if isinstance(cur, list):
            try:
                idx = int(p)
            except (TypeError, ValueError):
                return None
            if idx < 0 or idx >= len(cur):
                return None
            cur = cur[idx]
        elif isinstance(cur, dict):
            cur = cur.get(p)
        else:
            return None
        if cur is None:
            return None
    return cur


def has_path(cfg, path: tuple) -> bool:
    """경로가 설정에 실제로 있는지(값이 None인지와 무관하게) 확인한다."""
    cur = cfg
    for p in path:
        if isinstance(cur, list):
            try:
                idx = int(p)
            except (TypeError, ValueError):
                return False
            if idx < 0 or idx >= len(cur):
                return False
            cur = cur[idx]
        elif isinstance(cur, dict):
            if p not in cur:
                return False
            cur = cur[p]
        else:
            return False
    return True


def pop_path(cfg: dict, path: tuple) -> bool:
    """중첩 경로의 마지막 키를 지운다. 실제로 지웠으면 True(없으면 False)."""
    cur = cfg
    for p in path[:-1]:
        if isinstance(cur, list):
            try:
                idx = int(p)
            except (TypeError, ValueError):
                return False
            if idx < 0 or idx >= len(cur):
                return False
            cur = cur[idx]
        elif isinstance(cur, dict):
            if p not in cur:
                return False
            cur = cur[p]
        else:
            return False
    last = path[-1]
    if isinstance(cur, dict):
        if last in cur:
            del cur[last]
            return True
        return False
    if isinstance(cur, list):
        try:
            idx = int(last)
        except (TypeError, ValueError):
            return False
        if 0 <= idx < len(cur):
            del cur[idx]
            return True
    return False


def set_path(cfg: dict, path: tuple, value) -> None:
    """중첩 경로에 값을 쓴다. 없는 구조는 필요에 맞게 만들어 넣는다(방어)."""
    cur = cfg
    for i, p in enumerate(path[:-1]):
        next_p = path[i + 1]
        if isinstance(cur, list):
            try:
                idx = int(p)
            except (TypeError, ValueError):
                return
            while len(cur) <= idx:
                cur.append({})
            if not isinstance(cur[idx], (dict, list)):
                cur[idx] = [] if isinstance(next_p, int) else {}
            cur = cur[idx]
        elif isinstance(cur, dict):
            if p not in cur or not isinstance(cur[p], (dict, list)):
                cur[p] = [] if isinstance(next_p, int) else {}
            cur = cur[p]
        else:
            return
    last = path[-1]
    if isinstance(cur, list):
        try:
            idx = int(last)
        except (TypeError, ValueError):
            return
        while len(cur) <= idx:
            cur.append(None)
        cur[idx] = value
    elif isinstance(cur, dict):
        cur[last] = value


def health(host: str, port: int, timeout: float = 3.0) -> str:
    """서버 /health 확인. 응답이 오면 'ok', 꺼져 있으면 'down', 연결했으나 무응답이면 'stalled'."""
    url = f"http://{host}:{port}/health"
    try:
        with urlopen(url, timeout=timeout) as r:
            if r.status == 200:
                return "ok"
            return f"http-{r.status}"
    except HTTPError as e:
        return f"http-{e.code}"
    except socket.timeout:
        return "stalled"
    except URLError as e:
        if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)):
            return "stalled"
        return "down"
    except Exception:
        return "down"
