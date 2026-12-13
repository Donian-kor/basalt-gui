"""Basalt 설정 도우미 - 표시용 숫자·로그 포맷터.

상태 스트림/사용량 숫자를 웹 UI와 같은 형식으로 보여주기 위한 순수 함수들.
없음/끊김 값은 "-"로 표시한다.
"""

from __future__ import annotations

import re

from PySide6.QtGui import QColor


# 상태 스트림 숫자 표시 도우미(없음/끊김은 "-"로). 차트 없이 숫자만 보여준다.
def _fmt_num(v, digits: int = 1) -> str:
    """숫자를 소수점 자리수로 반올림해 문자열로(값이 없으면 '-')."""
    if isinstance(v, bool) or v is None:
        return "-"
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return str(v)


def _fmt_int(v) -> str:
    """정수 표시(없으면 '-')."""
    if isinstance(v, bool) or v is None:
        return "-"
    try:
        return f"{int(float(v)):,}"
    except (TypeError, ValueError):
        return str(v)


# 사용량(누계/가격) 표시 도우미 — 웹 UI(app.js)의 같은 함수와 동일한 형식.
def _kt(v) -> str:
    """웹 UI kt(): 41.2k, 262k (10만 이상은 정수 k)."""
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        return "0"
    if n >= 100000:
        return f"{round(n / 1000)}k"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(int(n))


def _big(v) -> str:
    """웹 UI big(): 100만 이상은 M(불필요한 .0 제거), 그 아래는 kt()."""
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        return "-"
    if n >= 1e6:
        return f"{n / 1e6:.1f}M".replace(".0M", "M")
    return _kt(n)


def _short(v) -> str:
    """웹 UI short(): 1.5K / 2.3M / 1.28B."""
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        return "0"
    if n >= 1e9:
        return f"{n / 1e9:.2f}B"
    if n >= 1e6:
        return f"{n / 1e6:.1f}M"
    if n >= 1e3:
        return f"{n / 1e3:.1f}K"
    return str(int(n))


def _usd(v) -> str:
    """웹 UI usd(): $0 / 작을수록 소수 4~2자리 / 100 이상은 천 단위 콤마."""
    if isinstance(v, bool) or v is None:
        return "$0"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "$0"
    if f == 0:
        return "$0"
    if f < 0.01:
        return f"${f:.4f}"
    if f < 1:
        return f"${f:.3f}"
    if f < 100:
        return f"${f:.2f}"
    return f"${f:,.2f}"


def _dur_ms(ms) -> str:
    """웹 UI dur(): 밀리초를 s/min/h 로(0 이하나 없으면 '-')."""
    try:
        m = float(ms or 0)
    except (TypeError, ValueError):
        return "-"
    if m <= 0:
        return "-"
    if m < 60000:
        return f"{round(m / 1000)} s"
    if m < 3600000:
        return f"{round(m / 60000)} min"
    return f"{m / 3600000:.1f} h"


def _price_str(v) -> str:
    """가격 숫자를 웹 UI처럼 깔끔하게(2.0 → '2', 2.5 → '2.5')."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    if f == int(f):
        return str(int(f))
    return f"{f:.6f}".rstrip("0").rstrip(".")


def _fmt_gib(v) -> str:
    """바이트를 GiB로(없거나 이상하면 '-')."""
    if isinstance(v, bool) or v is None:
        return "-"
    try:
        return f"{float(v) / (1024 ** 3):.1f}"
    except (TypeError, ValueError):
        return "-"


def _fmt_pct(v) -> str:
    """0~1 비율을 퍼센트로(이미 100 단위면 그대로)."""
    if isinstance(v, bool) or v is None:
        return "-"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{f * 100:.0f}%" if f <= 1.0 else f"{f:.0f}%"


def _is_warn(line: str) -> bool:
    """로그 줄이 경고 등급인지(컨트롤러가 '[warn]' '[error]' 태그를 붙인다)."""
    return any(f"[{lvl}]" in line for lvl in ("warn", "warning", "error", "critical"))


# 로그 등급별 글자 색(라이트 배경 #F8FAFC 위에서 대비 확보). 정보(info)는 기본색.
_LOG_COLORS = {
    "fatal": "#DC2626",
    "critical": "#DC2626",
    "error": "#DC2626",
    "warn": "#D97706",
    "warning": "#D97706",
    "debug": "#64748B",
    "trace": "#94A3B8",
}
_LOG_TAG_RE = re.compile(r"\[(\w+)\]")


def _log_level(line: str) -> str:
    """로그 줄의 첫 '[등급]' 태그에서 등급 이름을 뽑는다(태그 없으면 "")."""
    m = _LOG_TAG_RE.search(line)
    return m.group(1).lower() if m else ""


def _log_color(line: str) -> QColor | None:
    """등급에 맞는 글자 색. 지정 없는 등급(info 등)은 None(위젯 기본색)."""
    hexv = _LOG_COLORS.get(_log_level(line))
    return QColor(hexv) if hexv else None
