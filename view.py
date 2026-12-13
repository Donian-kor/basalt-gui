"""Basalt 설정 도우미 - PySide6 뷰 + 앱 시작점.

초보자용: 모든 항목에 한글 설명(라벨에 마우스를 올리면)과 이 기계에서 검증된 추천값 버튼.
저장은 항상 백업 후 BOM 없는 UTF-8로(엔진이 BOM을 거부하는 문제 방지).
백업 목록 같은 디스크 I/O는 컨트롤러 Signal로 받고, 폼 값 계산만 모델 순수 함수를 쓴다.
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
from dataclasses import dataclass, field as dc_field
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QDoubleValidator, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHeaderView,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import config_io
from controller import Controller

# 디자인 토큰(pyside6-gui-design): 라이트 테마, 대비 4.5:1 이상
C_PRIMARY = "#2563EB"
STYLESHEET = f"""
QWidget {{
    font-family: "Segoe UI", "Malgun Gothic", sans-serif;
    font-size: 10pt;
    color: #1E293B;
}}
QMainWindow, QDialog {{ background-color: #F1F5F9; }}
QLabel, QCheckBox {{ background: transparent; }}
QLabel[hint="true"] {{ color: #64748B; }}
QLabel[title="true"] {{ font-size: 18pt; font-weight: 700; color: #0F172A; }}
QLabel[strong="true"] {{ font-weight: 600; color: #0F172A; }}
QFrame#headerCard, QFrame#bannerCard {{
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    background-color: #FFFFFF;
}}
QFrame#bannerCard {{ background-color: #EFF6FF; border-color: #BFDBFE; }}
QLabel#serverBadge {{
    border-radius: 9px;
    padding: 7px 14px;
    font-size: 13pt;
    font-weight: 700;
}}
QLabel#serverBadge[state="ok"] {{
    color: #166534; background-color: #DCFCE7; border: 1px solid #86EFAC;
}}
QLabel#serverBadge[state="down"] {{
    color: #991B1B; background-color: #FEE2E2; border: 1px solid #FCA5A5;
}}
QLabel#serverBadge[state="checking"] {{
    color: #92400E; background-color: #FEF3C7; border: 1px solid #FCD34D;
}}
QTabWidget::pane {{
    border: 1px solid #DCE3EC;
    border-radius: 8px;
    background-color: #F8FAFC;
    top: -1px;
}}
QTabBar::tab {{
    background: #E2E8F0;
    color: #475569;
    border: 1px solid transparent;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 9px 18px;
    margin-right: 4px;
    min-width: 92px;
    font-weight: 600;
}}
QTabBar::tab:hover {{ background: #DBEAFE; color: #1D4ED8; }}
QTabBar::tab:selected {{
    background: #FFFFFF;
    color: {C_PRIMARY};
    border-color: #CBD5E1;
}}
QGroupBox {{
    border: 1px solid #DFE6EF;
    border-radius: 9px;
    margin-top: 12px;
    padding-top: 10px;
    background-color: #FFFFFF;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #334155;
    background-color: #F8FAFC;
}}
QGroupBox[metric="true"] {{ margin-top: 10px; padding-top: 6px; }}
QGroupBox[metric="true"]::title {{ color: #64748B; font-weight: 600; }}
QLabel[metricValue="true"] {{
    color: #0F172A;
    font-size: 17pt;
    font-weight: 700;
    padding: 4px 2px 8px 2px;
}}
QPushButton {{
    background-color: {C_PRIMARY};
    color: white;
    border: 1px solid {C_PRIMARY};
    border-radius: 7px;
    padding: 5px 12px;
    min-height: 18px;
    font-weight: 600;
}}
QPushButton:hover {{ background-color: #1D4ED8; border-color: #1D4ED8; }}
QPushButton:pressed {{ background-color: #1E40AF; border-color: #1E40AF; }}
QPushButton:focus {{ border: 2px solid #60A5FA; }}
QPushButton:disabled {{ background-color: #CBD5E1; border-color: #CBD5E1; color: #64748B; }}
QPushButton[flat="true"] {{
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #CBD5E1;
    padding: 5px 11px;
}}
QPushButton[flat="true"]:hover {{ background-color: #F1F5F9; border-color: #94A3B8; }}
QPushButton[flat="true"]:pressed {{ background-color: #E2E8F0; }}
QPushButton[flat="true"]:disabled {{ background-color: #F1F5F9; color: #94A3B8; }}
QPushButton[flat="true"]:checked {{ background-color: #DBEAFE; color: #1D4ED8; border-color: #60A5FA; }}
QPushButton[danger="true"] {{ background-color: #DC2626; border-color: #DC2626; color: white; }}
QPushButton[danger="true"]:hover {{ background-color: #B91C1C; border-color: #B91C1C; }}
QPushButton[danger="true"]:disabled {{ background-color: #F1F5F9; border-color: #CBD5E1; color: #94A3B8; }}
QPushButton[recommend="true"] {{
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 7px;
    padding: 0px;
}}
QPushButton[recommend="true"]:hover {{ background-color: #DBEAFE; border-color: #60A5FA; }}
QPushButton[recommend="true"]:disabled {{ background-color: #F1F5F9; border-color: #E2E8F0; color: #94A3B8; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 4px 8px;
    min-height: 18px;
    background-color: #FFFFFF;
    selection-background-color: #BFDBFE;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: #94A3B8; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 2px solid {C_PRIMARY};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: #F1F5F9; color: #94A3B8;
}}
QComboBox::drop-down {{ border: none; width: 24px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; height: 14px; }}
QTableWidget, QPlainTextEdit {{
    border: 1px solid #DFE6EF;
    border-radius: 6px;
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    gridline-color: #E8EDF3;
    selection-background-color: #DBEAFE;
    selection-color: #1E293B;
}}
QPlainTextEdit {{
    font-family: "Consolas", "Malgun Gothic", monospace;
    padding: 6px;
}}
QHeaderView::section {{
    background-color: #F1F5F9;
    color: #334155;
    border: none;
    border-right: 1px solid #E2E8F0;
    border-bottom: 1px solid #CBD5E1;
    padding: 6px 4px;
    font-weight: 700;
}}
QTableWidget::item {{ padding: 4px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ width: 11px; background: #F1F5F9; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #94A3B8; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: #64748B; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar:horizontal {{ height: 11px; background: #F1F5F9; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #94A3B8; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
QStatusBar {{ background: #FFFFFF; border-top: 1px solid #E2E8F0; }}
QToolTip {{
    background-color: #0F172A; color: #FFFFFF; border: none; padding: 6px;
}}
"""


@dataclass
class Field:
    """폼 한 행의 정의."""

    path: tuple                       # 설정 안의 위치, 예: ("models", 0, "kv")
    label: str                        # 한글 라벨
    kind: str                         # line | combo | int | float | check
    help: str = ""                    # 라벨 툴팁 도움말(근거 포함)
    rec: object = None                # 이 기계 추천값(없으면 None)
    opts: tuple = ()                  # combo 선택지
    lo: int = 0
    hi: int = 100
    step: int = 1
    decimals: int = 2


MODEL_PATH = ("models", 0, "model")  # 특수 처리: 찾아보기 버튼 + 발견 팩 드롭다운
PROFILE_PATH = ("engine", "expert-profile-save")  # 특수 처리: 프로필 드롭다운 + 찾아보기
POLL_INTERVAL_MS = 2000              # 시작 후 헬스 폴링 간격
POLL_MAX_TICKS = 45                  # 2초 × 45 = 90초

FIELDS: list[Field] = [
    # ---- 모델 (models[0]) ----
    Field(MODEL_PATH, "모델 파일", "line",
          ".basalt 팩 경로. C:\\basalt 기준 상대경로(models/...) 또는 절대경로.\n"
          "models 폴더에서 찾은 팩 중에서 고릅니다. 폴더 밖 파일은 찾아보기 버튼으로 고를 수 있습니다."),
    Field(("models", 0, "gpu"), "GPU", "line", "0 = 첫 번째 그래픽카드.", "0"),
    Field(("models", 0, "kv"), "KV 저장", "combo",
          "KV(대화 기억)를 어떻게 저장할지.\n"
          "nvfp4 = 4bit, 메모리 최소(이 기기 실측 KV 283MB)\n"
          "int8 = 8bit(문서 권장), fp16 = 최고 품질/2배 메모리\n"
          "4bit 계열은 --kv-resident 옵션과 병행 불가.",
          "nvfp4", ("fp16", "int8", "nvfp4", "q4_0", "k8v4", "k8v5")),
    Field(("models", 0, "max-context"), "컨텍스트 상한", "int",
          "한 대화가 기억할 수 있는 최대 토큰 수.\n"
          "올리면 MTP 행+KV가 늘어 전문가 캐시가 줄어듭니다\n"
          "(245760 실험: 캐시 -160슬롯, 짧은 응답 속도 -20~25%).\n"
          "거의 만차인 프롬프트는 400 에러가 날 수 있습니다.\n"
          "이 기기 세션이 80k까지 측정되어 122880 권장.",
          122880, lo=1024, hi=1048576, step=1024),
    Field(("models", 0, "max-running"), "동시 슬롯", "int",
          "동시에 처리할 요청 수. 1 = 카드 전체를 한 요청에 몰아줌(이 기기 최적).\n"
          "2슬롯 이상은 전문가 캐시를 나눠 써서 느려집니다.",
          1, lo=1, hi=64),
    Field(("models", 0, "drafter"), "예측 드래프터", "combo",
          "다음 토큰을 미리 예측하는 장치.\n"
          "mtp = 모델 원본 예측 레이어. 장기 생성 +25%(실측), VRAM 472MB.\n"
          "dflash2 = 별도 소형 예측기. VRAM 273MB로 가볍지만 pinned RAM 243MB,\n"
          "속도는 -12~23%(짧은 응답 서는 비슷).",
          "mtp", ("mtp", "dflash2")),
    Field(("models", 0, "spec"), "예측 창 (spec)", "int",
          "한 번에 검증할 예측 토큰 수. 0 또는 1 = 예측 끔(드래프터 미로드, VRAM -445MB).\n"
          "2 이상 = 예측+검증. 이 기기 실측: 끔 51~53 -> 8에서 68~80 tok/s(+26~57%).",
          8, lo=0, hi=16),
    Field(("models", 0, "fit-max-tokens"), "생성분 맞춤", "check",
          "프롬프트+생성이 컨텍스트를 넘지 않도록 맞춥니다. 켜두세요.", True),
    Field(("models", 0, "vision"), "이미지 인코더", "combo",
          "off = 이미지 안 쓸 때(pinned RAM 864MB 절약, 이 기기 실측)\n"
          "dynamic = 엔진 내부 GPU 실행, cpu = 별도 프로세스, 숫자 = 해당 GPU 사이드카.\n"
          "이미지를 보내는 일이 있으면 off로 두면 오류가 납니다.",
          "off", ("off", "dynamic", "cpu", "0", "1")),
    Field(("models", 0, "temperature"), "온도", "float",
          "샘플링 온도. 취향 값(0.65가 무난).", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "presence-penalty"), "반복 패널티", "float",
          "반복 억제 강도. 취향 값.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "repetition-penalty"), "재반복 패널티", "float",
          "이미 나온 토큰의 반복을 억제합니다. 1.0이면 끄기.\n"
          "presence-penalty와 별개입니다. 취향 값.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "penalty-last-n"), "패널티 범위", "int",
          "패널티를 적용할 최근 토큰 수.", None, lo=0, hi=4096),
    Field(("models", 0, "reasoning-budget-tokens"), "추론 예산 (토큰)", "int",
          "답변 전 생각(추론) 토큰 상한. 0 = 고정 제한 없음.\n"
          "제한이 없으면 answer-room(auto, 기본값)이 답변 공간을 자동 확보하며 thinking을 동적으로 제한합니다.\n"
          "요청이 개별 예산을 지정하면 그쪽이 우선합니다.",
          0, lo=0, hi=1048576, step=256),
    Field(("models", 0, "thinking-max-codeblocks"), "생각 코드블록 제한", "int",
          "답변 전 생각(추론) 구간에서 완성된 코드블록(```) 개수 상한.\n"
          "이 개수에 도달하면 생각을 닫고 답변으로 넘어갑니다. 0 = 끄기.\n"
          "코드 초안을 반복해 쓰는 무한 루프를 막는 안전장치입니다. 공식 예시는 6~8개입니다.",
          None, lo=0, hi=1048576),
    # ---- 엔진 (engine) ----
    Field(("engine", "vram-reserve-mib"), "VRAM 예비 (MiB)", "int",
          "Windows(WDDM)가 쓰는 몫을 남겨둡니다. 모델이 더 필요하면 올립니다.\n"
          "1024면 8GB 카드에서 안전.", 1024, lo=0, hi=4096, step=256),
    Field(("engine", "ram-reserve-mib"), "RAM 가드 (MiB)", "int",
          "여유 RAM이 이보다 낮아지면 요청이 최대 30초 대기하고, 심각하면 실패합니다.\n"
          "32GB 기기에서는 4096 권장(이하로 낮추면 프롬프트 읽다 죽을 위험).",
          4096, lo=0, hi=32768, step=256),
    Field(("engine", "resident-budget-gib"), "RAM 예산 (GiB)", "int",
          "RAM에 고정해 둘 전문가(GPU 캐시에 못 담은 전문가) 상한.\n"
          "0.7.2부터 초과 시 안전 최대치로 자동 축소 + 경고(0.7.1은 거부 후 재부팅 루프).\n"
          "이 기기: 9가 완전 적용(예산 10 시대엔 RAM-low 경고 134회 -> 9에서 0회).",
          9, lo=0, hi=64),
    Field(("engine", "checkpoint-pool-mib"), "체크포인트 풀 (MiB)", "int",
          "프롬프트 체크포인트(빠른 재사용)를 담아두는 풀.\n"
          "80k 대화 = 체크포인트 5개 x 63MB.", 2048, lo=128, hi=16384, step=256),
    Field(PROFILE_PATH, "프로필 저장 경로", "line",
          "전문가 배치 프로필을 저장할 경로(빠른 재부팅용).\n"
          "data/profiles 폴더의 .prof 파일 중에서 고릅니다. 폴더 밖 파일은 찾아보기로 고를 수 있습니다.", None),
    Field(("engine", "prefill-cpu-share"), "프리필 CPU 비율", "float",
          "프롬프트를 읽는 동안 CPU가 전문가를 계산하게 하는 비율.\n"
          "0.5가 프로브 기준 균형.", 0.50, lo=0, hi=1, step=0.05),
    Field(("engine", "pool-workers"), "CPU 풀 워커", "int",
          "CPU 전문가 풀 워커 수. Ryzen 5 9600X(6코어/12스레드)에서 4가 균형.",
          4, lo=1, hi=16),
    Field(("engine", "ple-io"), "n-gram 읽기", "combo",
          "n-gram 테이블 읽기 방식. direct = SSD에서 직접(기본), ram = 캐시 경유.",
          "direct", ("direct", "ram")),
    Field(("engine", "stall-seconds"), "응답 제한 (초)", "int",
          "엔진이 이 시간 동안 응답이 없으면 죽은 것으로 봅니다.", 300, lo=30, hi=3600),
    # ---- 서버 (server) ----
    Field(("server", "host"), "서버 주소", "line",
          "127.0.0.1 = 이 컴퓨터에서만 접속(권장).", "127.0.0.1"),
    Field(("server", "port"), "포트", "int", "서버 포트. 8080이 기본.", 8080, lo=1, hi=65535),
    Field(("server", "open"), "시작 시 브라우저", "check",
          "서버 시작 시 상태 페이지를 엽니다.", True),
]

SECTIONS = [
    ("모델", ("models", 0)),
    ("엔진", ("engine",)),
    ("서버", ("server",)),
]


def _field_tooltip(f: Field) -> str:
    """설정 파일의 영문 키를 첫 줄에 둔 항목 툴팁을 만든다."""
    parts: list[str] = []
    for part in f.path:
        if isinstance(part, int) and parts:
            parts[-1] += f"[{part}]"
        else:
            parts.append(str(part))
    key = ".".join(parts)
    return f"{key}\n{f.help}" if f.help else key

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


# --- 창 크기·위치 기억(껏다켜도 유지) ---------------------------------------
# 프로젝트 폴더 밖 사용자 영역에 둔다(설정 파일과 섞이지 않게).
def _window_state_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "BasaltGui", "window.json")


def _gui_log_path() -> str:
    """GUI 로그를 계속 덧붙여 쓸 파일 경로."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "BasaltGui", "basalt_gui.log")


def _read_window_json() -> dict:
    """창 상태 파일 전체를 읽는다. 없거나 망가졌으면 {}."""
    try:
        with open(_window_state_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - 기억 실패가 앱 시작을 막지 않는다
        return {}


def _write_window_json(data: dict):
    """창 상태 파일을 임시 파일 후 교체로 쓴다(실패해도 앱에 영향 없음)."""
    try:
        path = _window_state_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def _load_window_geometry() -> bytes | None:
    """저장된 창 형태(바이트열)를 돌려준다. 파일이 없거나 망가졌으면 None."""
    try:
        geo = _read_window_json().get("geometry")
        if isinstance(geo, str):
            return bytes.fromhex(geo)
    except Exception:  # noqa: BLE001
        pass
    return None


def _save_window_geometry(geo: bytes):
    """창 형태를 저장한다(표 열 너비 등 다른 키 보존).

    geo는 QByteArray(saveGeometry() 결과) 또는 원시 bytes 모두 받는다.
    """
    try:
        data = _read_window_json()
        hexv = (geo.toHex().data().decode("ascii")
                if hasattr(geo, "toHex") else bytes(geo).hex())
        data["geometry"] = hexv
        _write_window_json(data)
    except Exception:  # noqa: BLE001
        pass


# 표 열 너비 기본값(사용자가 드래그로 조절하면 아래에 저장·복원된다).
_TABLE_DEFAULT_WIDTHS = {
    "slots": [90, 110, 90, 230, 110, 90, 170, 130],
    "hw": [210, 90, 75, 135, 160, 140, 250],
    "req": [130, 280, 85, 95, 105, 95, 95, 125],
}


def _load_table_widths() -> dict:
    """저장된 표 열 너비를 검증해 돌려준다. 없거나 망가진 항목은 제외한다."""
    try:
        tables = _read_window_json().get("tables")
        if not isinstance(tables, dict):
            return {}
        valid = {}
        for name, defaults in _TABLE_DEFAULT_WIDTHS.items():
            widths = tables.get(name)
            if (isinstance(widths, list) and len(widths) == len(defaults)
                    and all(type(width) is int and width >= 0 for width in widths)):
                valid[name] = widths
        return valid
    except Exception:  # noqa: BLE001
        return {}


def _save_table_widths(widths: dict):
    """표 열 너비를 저장한다(창 기하 등 다른 키 보존)."""
    try:
        data = _read_window_json()
        data["tables"] = widths
        _write_window_json(data)
    except Exception:  # noqa: BLE001
        pass


def _bold_header(header: QHeaderView):
    """표 제목(열 제목 행)을 굵게 만든다."""
    f = header.font()
    f.setBold(True)
    header.setFont(f)


def _set_button_icon(button: QPushButton, icon: QStyle.StandardPixmap,
                     accessible_name: str, icon_only: bool = False):
    """표준 아이콘과 접근성 이름을 적용하고, 보조 버튼은 같은 크기로 맞춘다."""
    button.setIcon(button.style().standardIcon(icon))
    button.setAccessibleName(accessible_name)
    if icon_only:
        button.setText("")
        button.setFixedSize(30, 30)
        button.setProperty("iconOnly", "true")
        if not button.toolTip():
            button.setToolTip(accessible_name)


def _make_metric_card(title: str, tooltip: str) -> tuple[QGroupBox, QLabel]:
    """상태 탭에서 핵심 숫자 하나를 보여주는 작은 카드를 만든다."""
    box = QGroupBox(title)
    box.setProperty("metric", "true")
    box.setToolTip(tooltip)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(10, 4, 10, 8)
    value = QLabel("-")
    value.setProperty("metricValue", "true")
    value.setAlignment(Qt.AlignmentFlag.AlignCenter)
    value.setAccessibleName(title)
    layout.addWidget(value)
    return box, value


class MainWindow(QMainWindow):
    def __init__(self, controller: Controller, path: str):
        super().__init__()
        self.ctrl = controller
        self.path = path
        self.cfg: dict = {}
        self.inputs: dict[tuple, QWidget] = {}
        # 로드 성공 전까지는 저장을 막는다(실패한 설정으로 덮어쓰기 방지).
        self.load_ok = False
        self._last_good_path = path
        self._orig_paths: set[tuple] = set()   # 로드된 파일에 원래 있던 경로들
        self.clamped: dict[tuple, object] = {}  # 범위 밖이라 자동 조정된 원래값
        self._unknown_combo: dict[tuple, str] = {}  # 선택지에 없던 콤보 값
        self._busy_ui = False
        self._close_after_save = False
        self._pending_after_save = None
        self._health_state = ""              # 마지막 헬스 결과(""/"ok"/"down"/...)
        self._server_op: str | None = None   # "starting"/"stopping"/"restarting"
        self._model_combo: QComboBox | None = None
        self._model_browse: QPushButton | None = None
        self._model_packs: list[str] = []
        self._profile_combo: QComboBox | None = None
        self._profile_browse: QPushButton | None = None
        self._profile_files: list[str] = []
        self._poll_left = 0
        self.start_btn: QPushButton | None = None
        self.stop_btn: QPushButton | None = None
        self.preset_btns: list[QPushButton] = []
        self.rec_btns: list[tuple[QPushButton, Field]] = []
        self.save_btn: QPushButton | None = None
        self.restore_btn: QPushButton | None = None
        self.bom_label: QLabel | None = None
        # 시작 요청 후 2초 간격 헬스 폴링(최대 90초). 시작 대기 중에만 돈다.
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_tick)
        # 서버 상태 탭(기능 3) 상태: 마지막으로 확인한 주소·누적 로그 버퍼.
        self._server_host: str | None = None
        self._server_port: int = 8080
        self._log_buffer: list[str] = []       # 탭2가 숨었을 때 쌓아 두는 로그 줄
        self._last_log_line: str = ""
        self._log_filter: str = "all"
        self._log_file_path: str = _gui_log_path()
        self._log_file_handle = None
        self._log_file_started: bool = False
        # 탭 위젯은 _build()에서 만든다. 시그널이 조립 중에 올 수도 있으니 미리 잡아 둔다.
        self.tabs: QTabWidget | None = None
        self.inner_tabs: QTabWidget | None = None

        self.setWindowTitle("Basalt 설정 도우미")
        self.setMinimumSize(880, 560)
        self.resize(1060, 620)
        # 사용자가 조정한 창 크기·위치를 기억해 다음에 시작할 때 복원한다.
        geo = _load_window_geometry()
        if geo:
            self.restoreGeometry(geo)
        # 리사이즈/이동 후 0.8초 뒤 저장(강제 종료에도 크기가 lost되지 않게).
        self._geo_timer = QTimer(self)
        self._geo_timer.setSingleShot(True)
        self._geo_timer.setInterval(800)
        self._geo_timer.timeout.connect(self._save_window_state)
        # 표 열 너비는 드래그 후 0.4초 뒤 저장(조절한 상태를 껏다 켜도 유지).
        self._tables_ready = False
        self._table_width_timer = QTimer(self)
        self._table_width_timer.setSingleShot(True)
        self._table_width_timer.setInterval(400)
        self._table_width_timer.timeout.connect(self._save_table_widths_now)

        self._build()
        self._tables_ready = True  # 빌드 중 폭 설정은 저장을(trigger)하지 않는다
        self._connect()
        self.ctrl.load()

    # -- UI 조립 ------------------------------------------------------------
    def _build(self):
        central = QWidget()
        self._build_settings_tab(central)
        # 메인 윈도우를 탭으로 감싼다: 탭1은 기존 설정 화면(그대로), 탭2는 서버 상태.
        tabs = QTabWidget()
        tabs.addTab(central, "설정")
        tabs.addTab(self._build_status_tab(), "서버 상태")
        # 탭2가 숨겨질 때는 무거운 표 갱신을 건너뛴다(라벨만 갱신).
        tabs.currentChanged.connect(self._on_main_tab_changed)
        self.tabs = tabs
        # 앱 제목과 서버 상태를 한 카드에 배치해 어디에서든 현재 상태를 읽게 한다.
        header = QFrame()
        header.setObjectName("headerCard")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(16, 8, 16, 8)
        header_row.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Basalt 설정 도우미")
        title.setProperty("title", "true")
        title_col.addWidget(title)
        subtitle = QLabel("설정 저장 · 서버 제어 · 상태와 로그를 한곳에서 관리합니다")
        subtitle.setProperty("hint", "true")
        title_col.addWidget(subtitle)
        self.version_label = QLabel("Basalt 버전 확인 중…")
        self.version_label.setProperty("hint", "true")
        self.version_label.setAccessibleName("현재 Basalt 버전")
        title_col.addWidget(self.version_label)
        header_row.addLayout(title_col, 1)
        self.server_big_label = QLabel("● 서버 확인 중…")
        self.server_big_label.setObjectName("serverBadge")
        self.server_big_label.setAccessibleName("서버 상태")
        self.server_big_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.server_big_label.setMinimumWidth(190)
        self._set_server_big_state("")
        header_row.addWidget(self.server_big_label)
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(10, 10, 10, 8)
        outer_layout.setSpacing(8)
        outer_layout.addWidget(header)
        outer_layout.addWidget(tabs, 1)
        self.setCentralWidget(outer)

    def _build_settings_tab(self, central: QWidget):
        """탭1 '설정': 배너·경로·프리셋·서버섹션·모델|엔진 폼·되돌리기·저장."""
        outer = QVBoxLayout(central)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)

        banner_card = QFrame()
        banner_card.setObjectName("bannerCard")
        banner_row = QHBoxLayout(banner_card)
        banner_row.setContentsMargins(12, 5, 12, 5)
        banner = QLabel(
            "체크(✓) 추천 버튼은 이 컴퓨터에서 검증된 값을 넣습니다. "
            "저장 후 서버를 다시 시작해야 적용됩니다. "
            "항목에 마우스를 올리면 설명을 볼 수 있어요.")
        banner.setWordWrap(True)
        banner_row.addWidget(banner)
        outer.addWidget(banner_card)

        # BOM이 붙은 파일을 읽었을 때만 보인다(저장하면 자동으로 제거된다).
        self.bom_label = QLabel("이 파일에는 BOM이 붙어 있어 저장 시 자동으로 제거됩니다.")
        self.bom_label.setStyleSheet("color: #92400E; font-weight: 600;")
        self.bom_label.setVisible(False)
        outer.addWidget(self.bom_label)

        file_box = QGroupBox("설정 파일 · 프리셋")
        file_col = QVBoxLayout(file_box)
        file_col.setContentsMargins(10, 4, 10, 8)
        file_col.setSpacing(8)
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_label = QLabel("파일 경로")
        path_label.setMinimumWidth(64)
        path_row.addWidget(path_label)
        self.path_edit = QLineEdit(self.path)
        self.path_edit.setAccessibleName("설정 파일 경로")
        path_row.addWidget(self.path_edit, 1)
        browse = QPushButton()
        browse.setProperty("flat", "true")
        _set_button_icon(browse, QStyle.StandardPixmap.SP_DialogOpenButton,
                         "설정 파일 찾아보기", icon_only=True)
        browse.clicked.connect(self._on_browse)
        path_row.addWidget(browse)
        reload_btn = QPushButton()
        reload_btn.setProperty("flat", "true")
        _set_button_icon(reload_btn, QStyle.StandardPixmap.SP_BrowserReload,
                         "설정 파일 다시 읽기", icon_only=True)
        reload_btn.clicked.connect(self._on_reload)
        path_row.addWidget(reload_btn)
        file_col.addLayout(path_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_label = QLabel("빠른 설정")
        preset_label.setMinimumWidth(64)
        preset_row.addWidget(preset_label)
        for name, key in (("이 기기 최적(현재)", "opt"), ("메모리 여유 우선", "lean")):
            btn = QPushButton(name)
            btn.setProperty("flat", "true")
            btn.clicked.connect(partial(self._apply_preset, key))
            preset_row.addWidget(btn)
            self.preset_btns.append(btn)
        preset_row.addStretch(1)
        file_col.addLayout(preset_row)
        outer.addWidget(file_box)

        # 서버 연결 정보와 실행 동작을 두 줄로 나눠 작은 창에서도 겹치지 않게 한다.
        server_box = QGroupBox("서버 연결 · 제어")
        server_col = QVBoxLayout(server_box)
        server_col.setContentsMargins(10, 4, 10, 8)
        server_col.setSpacing(8)
        conn_row = QHBoxLayout()
        conn_row.setSpacing(8)
        for f in FIELDS:
            if f.path[:1] != ("server",):
                continue
            label = QLabel(f.label)
            label.setToolTip(_field_tooltip(f))
            w = self._make_input(f)
            w.setToolTip(_field_tooltip(f))
            self.inputs[f.path] = w
            if f.kind == "check":
                w.setText(f.label)
                w.setToolTip(_field_tooltip(f))
                conn_row.addWidget(w)
            else:
                conn_row.addWidget(label)
                if f.path == ("server", "host"):
                    w.setFixedWidth(160)
                elif f.path == ("server", "port"):
                    w.setFixedWidth(110)
                conn_row.addWidget(w)
        conn_row.addStretch(1)
        server_col.addLayout(conn_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.start_btn = QPushButton("서버 시작")
        self.start_btn.setToolTip(
            "C:\\basalt\\basalt-serve.bat을 백그라운드로 실행합니다.\n"
            "모델 로드에 수십 초가 걸리며, 상태가 '실행 중'으로 바뀌면 자동 갱신됩니다.")
        _set_button_icon(self.start_btn, QStyle.StandardPixmap.SP_MediaPlay, "서버 시작")
        self.start_btn.clicked.connect(self._on_start_server)
        action_row.addWidget(self.start_btn)
        self.stop_btn = QPushButton("서버 끄기")
        self.stop_btn.setProperty("danger", "true")
        self.stop_btn.setToolTip("실행 중인 Basalt 서버를 점진적으로 종료합니다.\n"
                                 "필요하면 강제 종료 전에 한 번 더 묻습니다.")
        _set_button_icon(self.stop_btn, QStyle.StandardPixmap.SP_MediaStop, "서버 끄기")
        self.stop_btn.clicked.connect(self._on_stop_server)
        action_row.addWidget(self.stop_btn)
        check_btn = QPushButton()
        check_btn.setProperty("flat", "true")
        _set_button_icon(check_btn, QStyle.StandardPixmap.SP_BrowserReload,
                         "서버 상태 다시 확인", icon_only=True)
        check_btn.clicked.connect(lambda: self._on_check(True))
        action_row.addWidget(check_btn)
        web_btn = QPushButton()
        web_btn.setProperty("flat", "true")
        web_btn.setToolTip("기본 브라우저로 Basalt 웹 UI를 엽니다.\n"
                           "위 주소/포트 입력란의 값을 사용합니다.")
        _set_button_icon(web_btn, QStyle.StandardPixmap.SP_ComputerIcon,
                         "Basalt 웹 UI 열기", icon_only=True)
        web_btn.clicked.connect(self._open_web_ui)
        action_row.addWidget(web_btn)
        action_row.addStretch(1)
        self.health_label = QLabel("서버: 확인 중…")
        self.health_label.setProperty("strong", "true")
        action_row.addWidget(self.health_label)
        server_col.addLayout(action_row)
        outer.addWidget(server_box)

        # 폼 섹션들(스크롤): 모델/엔진을 가로 2단으로 나란히 배치(서버는 위 섹션에서 따로 만듦)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form = QWidget()
        form.setMinimumWidth(940)  # 좁은 창에서는 입력을 구기지 말고 가로 스크롤을 제공한다.
        form_layout = QHBoxLayout(form)
        form_layout.setContentsMargins(4, 4, 4, 4)
        form_layout.setSpacing(12)
        for title, _prefix in SECTIONS:
            if title == "서버":
                continue
            box = QGroupBox(title)
            grid = QGridLayout(box)
            grid.setContentsMargins(10, 6, 10, 10)
            grid.setColumnMinimumWidth(1, 260)
            grid.setColumnMinimumWidth(2, 36)   # 모델 찾기 버튼 전용 열
            grid.setColumnMinimumWidth(3, 58)   # 추천 버튼 열을 모든 행에서 고정
            grid.setColumnStretch(1, 1)
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(5)
            r = 0
            for f in FIELDS:
                if not f.path[:len(_prefix)] == _prefix:
                    continue
                label = QLabel(f.label)
                label.setWordWrap(True)
                label.setMinimumWidth(140)
                label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                label.setToolTip(_field_tooltip(f))
                grid.addWidget(label, r, 0)
                w = self._make_input(f)
                # 같은 패널의 모든 항목이 같은 입력 폭을 쓰고 버튼 오른쪽 끝도 맞춘다.
                w.setMinimumWidth(170)
                w.setToolTip(_field_tooltip(f))
                grid.addWidget(w, r, 1)
                if f.path == MODEL_PATH:
                    # 모델 파일은 드롭다운 입력칸 하나만 두고, 그 옆에서 바로 찾아본다.
                    grid.addWidget(self._make_model_browse_button(), r, 2)
                elif f.path == PROFILE_PATH:
                    grid.addWidget(self._make_profile_browse_button(), r, 2)
                rec_btn = self._make_rec_button(f)
                grid.addWidget(rec_btn, r, 3)
                self.inputs[f.path] = w
                r += 1
            # 항목이 많은 모델 패널을 조금 더 넓게 두고 높이는 내용만큼만 차지한다.
            form_layout.addWidget(box, 3 if title == "모델" else 2, Qt.AlignTop)
        scroll.setWidget(form)
        outer.addWidget(scroll, 1)

        # 되돌리기 줄
        restore_row = QHBoxLayout()
        restore_row.addWidget(QLabel("백업에서 되돌리기"))
        self.backup_combo = QComboBox()
        self.backup_combo.setAccessibleName("백업 파일 선택")
        restore_row.addWidget(self.backup_combo, 1)
        restore_btn = QPushButton("이 백업으로 되돌리기")
        restore_btn.setProperty("flat", "true")
        _set_button_icon(restore_btn, QStyle.StandardPixmap.SP_DialogResetButton,
                         "선택한 백업으로 되돌리기")
        restore_btn.clicked.connect(self._on_restore)
        restore_row.addWidget(restore_btn)
        self.restore_btn = restore_btn
        outer.addLayout(restore_row)

        # 저장 줄
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        save_btn = QPushButton("저장")
        save_btn.setMinimumWidth(104)
        save_btn.setToolTip("변경한 내용을 확인한 뒤 파일로 씁니다 (Ctrl+S)")
        _set_button_icon(save_btn, QStyle.StandardPixmap.SP_DialogSaveButton, "설정 저장")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(save_btn)
        self.save_btn = save_btn
        quit_btn = QPushButton("닫기")
        quit_btn.setProperty("flat", "true")
        _set_button_icon(quit_btn, QStyle.StandardPixmap.SP_DialogCloseButton, "창 닫기")
        quit_btn.clicked.connect(self.close)
        btn_row.addWidget(quit_btn)
        outer.addLayout(btn_row)

        self.setCentralWidget(central)
        sb = self.statusBar()
        sb.showMessage("준비")
        self._update_button_states()

        # 단축키: Ctrl+S 저장, Esc 닫기
        from PySide6.QtGui import QAction
        a_save = QAction("저장", self)
        a_save.setShortcut("Ctrl+S")
        a_save.triggered.connect(self._on_save)
        self.addAction(a_save)
        a_close = QAction("닫기", self)
        a_close.setShortcut("Esc")
        a_close.triggered.connect(self.close)
        self.addAction(a_close)

    # -- 서버 상태 탭(기능 3) -----------------------------------------------
    def _build_status_tab(self) -> QWidget:
        """탭2 '서버 상태': 웹 UI를 텍스트만으로 옮긴 패널(차트 없음)."""
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(10, 10, 10, 10)
        col.setSpacing(8)

        # 1) 현재 모델과 연결 상태를 한 카드에 모은다.
        connection_box = QGroupBox("현재 연결")
        top = QHBoxLayout(connection_box)
        top.setContentsMargins(10, 6, 10, 10)
        top.setSpacing(8)
        self.conn_label = QLabel("연결: 대기 중")
        self.conn_label.setProperty("hint", "true")
        top.addWidget(self.conn_label)
        self.model_label = QLabel("모델: -")
        self.model_label.setProperty("strong", "true")
        top.addWidget(self.model_label, 1)
        self.unload_btn = QPushButton("언로드")
        self.unload_btn.setProperty("flat", "true")
        self.unload_btn.setToolTip("로드된 모델을 내립니다(POST /v1/unload).\n"
                                   "다음 요청에서 자동으로 다시 로드합니다.")
        _set_button_icon(self.unload_btn, QStyle.StandardPixmap.SP_ArrowUp, "모델 언로드")
        self.unload_btn.clicked.connect(self._on_unload)
        top.addWidget(self.unload_btn)
        web_btn = QPushButton()
        web_btn.setProperty("flat", "true")
        web_btn.setToolTip("기본 브라우저로 Basalt 웹 UI를 엽니다.")
        _set_button_icon(web_btn, QStyle.StandardPixmap.SP_ComputerIcon,
                         "Basalt 웹 UI 열기", icon_only=True)
        web_btn.clicked.connect(self._open_web_ui)
        top.addWidget(web_btn)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("API 키")
        self.api_key_edit.setMaximumWidth(170)
        self.api_key_edit.setToolTip("서버가 API 키를 요구할 때만 입력합니다.\n"
                                     "입력 후 Enter를 누르면 스트림을 다시 연결합니다.")
        self.api_key_edit.returnPressed.connect(self._apply_api_key)
        self.api_key_edit.setVisible(False)
        top.addWidget(self.api_key_edit)
        col.addWidget(connection_box)

        # 2) 핵심 숫자를 긴 문장 대신 4개 카드로 나눠 빠르게 비교하게 한다.
        metrics = QHBoxLayout()
        metrics.setSpacing(8)
        for attr, title, tooltip in (
                ("decode_metric", "디코드 속도", "현재 생성 속도(tok/s)"),
                ("prefill_metric", "프리필 속도", "프롬프트를 읽는 평균 속도(tok/s)"),
                ("vram_metric", "익스퍼트 VRAM", "VRAM에 상주 중인 전문가 / 전체 전문가"),
                ("ssd_metric", "SSD 전문가", "SSD에 있는 전문가 수")):
            box, value = _make_metric_card(title, tooltip)
            setattr(self, attr, value)
            metrics.addWidget(box, 1)
        col.addLayout(metrics)

        # 3) 내부 탭: 상태(슬롯|하드웨어 나란히 + 요청 맨하단) / 로그
        inner = QTabWidget()
        inner.currentChanged.connect(self._on_inner_tab_changed)

        status_page = QWidget()
        status_col = QVBoxLayout(status_page)
        status_col.setContentsMargins(4, 4, 4, 4)
        status_col.setSpacing(6)

        # 3a) 슬롯 → 하드웨어 → 요청 세로 1열(각 표는 패널 폭 전체, 열은 균등 분할)
        slots_group = QGroupBox("슬롯")
        slots_gcol = QVBoxLayout(slots_group)
        slots_gcol.setContentsMargins(6, 6, 6, 6)
        self.slots_summary = QLabel("엔진 정보 대기 중…")
        self.slots_summary.setProperty("strong", "true")
        slots_gcol.addWidget(self.slots_summary)
        self.slots_table = QTableWidget(0, 8)
        self.slots_table.setHorizontalHeaderLabels(
            ["슬롯", "상태", "생성 중", "컨텍스트", "출력 토큰",
             "tok/s", "채택(수락/제안)", "VRAM 적중"])
        self.slots_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.slots_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.slots_table.setAlternatingRowColors(True)
        self.slots_table.verticalHeader().setVisible(False)
        # 열 너비를 사용자가 드래그로 조절(저장·복원). 기본값은 넉넉하게.
        _sh = self.slots_table.horizontalHeader()
        _sh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        _sh.setStretchLastSection(False)
        _bold_header(_sh)
        _w = _load_table_widths().get("slots") or _TABLE_DEFAULT_WIDTHS["slots"]
        for _c, _px in enumerate(_w):
            self.slots_table.setColumnWidth(_c, _px)
        _sh.sectionResized.connect(self._on_table_resized)
        slots_gcol.addWidget(self.slots_table, 1)
        status_col.addWidget(slots_group, 1)

        hw_group = QGroupBox("하드웨어")
        hw_gcol = QVBoxLayout(hw_group)
        hw_gcol.setContentsMargins(6, 6, 6, 6)
        self.hw_static_label = QLabel("하드웨어 정보 대기 중…")
        self.hw_static_label.setProperty("strong", "true")
        hw_gcol.addWidget(self.hw_static_label)
        self.hw_table = QTableWidget(0, 7)
        self.hw_table.setHorizontalHeaderLabels(
            ["기기", "사용량", "온도", "전력", "메모리", "대역폭", "비고"])
        self.hw_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.hw_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.hw_table.setAlternatingRowColors(True)
        self.hw_table.verticalHeader().setVisible(False)
        _hh = self.hw_table.horizontalHeader()
        _hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        _hh.setStretchLastSection(False)
        _bold_header(_hh)
        _w = _load_table_widths().get("hw") or _TABLE_DEFAULT_WIDTHS["hw"]
        for _c, _px in enumerate(_w):
            self.hw_table.setColumnWidth(_c, _px)
        _hh.sectionResized.connect(self._on_table_resized)
        hw_gcol.addWidget(self.hw_table, 1)
        status_col.addWidget(hw_group, 1)

        # 3b) 요청 맨하단: 최대 5행만 보이고 그 이상은 세로 스크롤
        req_group = QGroupBox("요청 기록 (최근 20건)")
        req_gcol = QVBoxLayout(req_group)
        req_gcol.setContentsMargins(6, 6, 6, 6)
        self.req_table = QTableWidget(0, 8)
        self.req_table.setHorizontalHeaderLabels(
            ["id", "엔드포인트", "슬롯", "소요", "프롬프트", "출력", "속도", "첫토큰 (TTFT)"])
        ttft_header = self.req_table.horizontalHeaderItem(7)
        if ttft_header is not None:
            ttft_header.setToolTip(
                "요청 처리를 시작한 뒤 모델이 첫 토큰을 만든 시간(초).\n"
                "프롬프트 읽기와 준비 시간이 포함됩니다.")
        self.req_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.req_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.req_table.setAlternatingRowColors(True)
        self.req_table.verticalHeader().setVisible(False)
        self.req_table.verticalHeader().setDefaultSectionSize(26)
        self.req_table.horizontalHeader().setFixedHeight(28)
        _rh = self.req_table.horizontalHeader()
        _rh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        _rh.setStretchLastSection(False)
        _bold_header(_rh)
        _w = _load_table_widths().get("req") or _TABLE_DEFAULT_WIDTHS["req"]
        for _c, _px in enumerate(_w):
            self.req_table.setColumnWidth(_c, _px)
        if self.req_table.columnWidth(7) < 125:
            self.req_table.setColumnWidth(7, 125)  # 새 헤더가 잘리지 않게 최소 확보
        _rh.sectionResized.connect(self._on_table_resized)
        # 헤더 + 5행(26px) 높이로 고정 → 5행 초과분은 세로 스크롤
        self.req_table.setMaximumHeight(28 + 5 * 26)
        req_gcol.addWidget(self.req_table)
        status_col.addWidget(req_group)

        inner.addTab(status_page, "상태")

        log_page = QWidget()
        log_col = QVBoxLayout(log_page)
        log_col.setContentsMargins(4, 4, 4, 4)
        log_row = QHBoxLayout()
        log_row.addWidget(QLabel("표시"))
        self.log_filter = "all"
        for label, key in (("전체", "all"), ("경고", "warn")):
            btn = QPushButton(label)
            btn.setProperty("flat", "true")
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.clicked.connect(partial(self._set_log_filter, key))
            log_row.addWidget(btn)
        log_row.addStretch(1)
        log_col.addLayout(log_row)
        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumBlockCount(1000)
        log_col.addWidget(self.log_text)
        inner.addTab(log_page, "로그")
        self.inner_tabs = inner
        col.addWidget(inner, 1)

        # 4) 푸터 줄: 최신 로그 티커 + 사용량 버튼(웹 UI 우측하단 #totals와 동일)
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.ticker_label = QLabel("로그: -")
        self.ticker_label.setProperty("hint", "true")
        self.ticker_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ticker_label.setToolTip(
            f"클릭하면 로그 탭으로 이동합니다\n로그 파일: {self._log_file_path}")
        self.ticker_label.installEventFilter(self)
        footer.addWidget(self.ticker_label, 1)
        self.totals_btn = QPushButton("사용량")
        self.totals_btn.setProperty("flat", "true")
        self.totals_btn.setToolTip("가격 및 누계")
        self.totals_btn.clicked.connect(self._open_pricing)
        footer.addWidget(self.totals_btn)
        col.addLayout(footer)

        self._last_state: dict = {}
        return page

    def _on_main_tab_changed(self, index: int):
        # 탭2로 돌아오면 숨겨진 동안 쌓인 데이터로 무거운 위젯을 한 번에 채운다.
        if index == 1:
            self._refresh_log_view()
            self._render_state(self._last_state, force=True)

    def _on_inner_tab_changed(self, index: int):
        """내부 탭 변경 시 로그 뷰 갱신 및 상태 업데이트."""
        # 내부 탭이 바뀌어도 보이는 쪽 데이터는 마지막 상태로 갱신해 둔다.
        if self.tabs is not None and self.tabs.currentIndex() == 1:
            if index == 1:   # 로그 탭
                self._refresh_log_view()
            self._render_state(self._last_state, force=True)

    def _show_log_tab(self):
        """푸터 로그 티커를 클릭하면 로그 탭으로 이동한다."""
        if self.tabs is not None:
            self.tabs.setCurrentIndex(1)
        if self.inner_tabs is not None:
            self.inner_tabs.setCurrentIndex(1)

    def eventFilter(self, obj, event):
        if (obj is getattr(self, "ticker_label", None)
                and event.type() == QEvent.Type.MouseButtonPress):
            self._show_log_tab()
            return True
        return super().eventFilter(obj, event)

    def _apply_api_key(self):
        """입력한 API 키로 스트림을 다시 연결한다."""
        key = self.api_key_edit.text().strip()
        host, port = self._status_host_port()
        self.conn_label.setText("연결: 다시 연결 중…")
        self.ctrl.stop_streams()
        self.ctrl.state_stream(host, port, key)
        self.ctrl.log_stream(host, port, key)

    def _status_host_port(self) -> tuple[str, int]:
        """스트림 연결용 주소: 마지막으로 확인한 서버 주소를 쓴다."""
        return self._server_host or "127.0.0.1", int(self._server_port or 8080)

    def _web_ui_url(self) -> str:
        """웹 UI 주소: 폼에 현재 입력된 호스트/포트를 쓰고, 없으면 기본값."""
        host = "127.0.0.1"
        port = 8080
        w = self.inputs.get(("server", "host"))
        if isinstance(w, QLineEdit):
            t = w.text().strip()
            if t:
                host = t
        w = self.inputs.get(("server", "port"))
        if isinstance(w, QSpinBox):
            port = w.value()
        elif isinstance(w, QLineEdit):
            try:
                port = int(w.text().strip())
            except ValueError:
                pass
        return f"http://{host}:{port}/"

    def _open_web_ui(self):
        """기본 브라우저로 Basalt 웹 UI를 연다."""
        url = self._web_ui_url()
        if QDesktopServices.openUrl(QUrl(url)):
            self.statusBar().showMessage(f"웹 UI를 열었습니다: {url}", 5000)
        else:
            self.statusBar().showMessage(
                f"브라우저를 열 수 없습니다. 직접 접속: {url}", 8000)

    # -- 사용량(가격 및 누계) — 웹 UI의 #totals/openPricing과 동일 기능 ------
    def _update_totals_button(self, totals: dict):
        """사용량 버튼 글귀/툴팁을 웹 UI drawTotals()와 같은 규칙으로 갱신한다."""
        n = totals if isinstance(totals, dict) and totals.get("requests") else None
        if not n:
            self.totals_btn.setText("사용량")
            self.totals_btn.setToolTip("가격 및 누계")
            return
        cost = n.get("cost_usd") or 0
        text = (f"{_usd(cost)} · " if cost > 0 else "") + \
            f"{_fmt_int(n.get('requests'))} 요청 · " \
            f"{_big(n.get('prompt'))} 프롬프트 · {_big(n.get('written'))} 출력"
        self.totals_btn.setText(text)
        # 툴팁: 집계 시작일 + 프롬프트/캐시 재사용/읽기/생성 + 가격(웹 UI와 동일)
        try:
            since = datetime.fromtimestamp(float(n.get("since") or 0))
            date_s = f"{since.year}년 {since.month}월 {since.day}일"
        except (TypeError, ValueError, OSError, OverflowError):
            date_s = ""
        tip = (f"{date_s}부터: 프롬프트 {_fmt_int(n.get('prompt'))} 토큰 "
               f"(캐시 재사용 {_fmt_int(n.get('reused'))}), "
               f"읽기 {_dur_ms(n.get('prompt_ms'))}, 생성 {_dur_ms(n.get('decode_ms'))}")
        ci = n.get("cost_input_per_million") or 0
        co = n.get("cost_output_per_million") or 0
        if ci or co:
            tip += f"\n가격: 입력 ${ci}/M · 출력 ${co}/M"
            cw = n.get("cost_cache_write_per_million")
            ch = n.get("cost_cache_hit_per_million")
            if (cw is not None and cw != ci) or (ch is not None and ch != ci):
                tip += (f" · 캐시 쓰기 ${cw if cw is not None else ci}/M"
                        f" · 캐시 히트 ${ch if ch is not None else ci}/M")
        self.totals_btn.setToolTip(tip or "가격 및 누계")

    def _open_pricing(self):
        """가격 및 누계 대화상자를 연다(웹 UI의 사용량 버튼 클릭과 동일)."""
        dlg = QDialog(self)
        dlg.setWindowTitle("가격 및 누계")
        dlg.setModal(True)
        root = QVBoxLayout(dlg)
        root.setSpacing(8)

        head = QLabel("가격 및 누계")
        head.setStyleSheet("font-size: 12pt; font-weight: 700;")
        root.addWidget(head)
        desc = QLabel("이 서버의 토큰을 API 가격 기준(백만 토큰당 USD)으로 계산한 비용입니다.")
        desc.setWordWrap(True)
        desc.setProperty("hint", "true")
        root.addWidget(desc)

        self._p_cost = QLabel("$0")
        self._p_cost.setStyleSheet("font-size: 16pt; font-weight: 700;")
        root.addWidget(self._p_cost)
        self._p_meta = QLabel("")
        root.addWidget(self._p_meta)
        self._p_since = QLabel("")
        self._p_since.setProperty("hint", "true")
        root.addWidget(self._p_since)

        form = QFormLayout()
        form.setSpacing(6)
        self._p_in = self._price_field(form, "입력")
        self._p_out = self._price_field(form, "출력")
        self._p_cw = self._price_field(form, "캐시 쓰기")
        self._p_ch = self._price_field(form, "캐시 히트")
        root.addLayout(form)
        note = QLabel("캐시 가격을 비워 두면 입력 가격이 적용됩니다.")
        note.setProperty("hint", "true")
        root.addWidget(note)

        self._p_msg = QLabel("")
        self._p_msg.setWordWrap(True)
        root.addWidget(self._p_msg)

        row = QHBoxLayout()
        self._p_reset = QPushButton("누계 초기화")
        self._p_reset.setToolTip("서버의 누계를 0으로 만듭니다.\n"
                                 "이전 누계는 서버가 .prev.json에 보관합니다.")
        self._p_reset.clicked.connect(self._on_reset_totals)
        row.addWidget(self._p_reset)
        row.addStretch(1)
        close_btn = QPushButton("취소")
        close_btn.setProperty("flat", "true")
        close_btn.clicked.connect(dlg.reject)
        row.addWidget(close_btn)
        save_btn = QPushButton("저장")
        save_btn.clicked.connect(self._on_save_pricing)
        row.addWidget(save_btn)
        root.addLayout(row)

        # 웹 UI와 같은 초기값: 서버 가격이 있으면 넣고, 캐시는 다르면 채운다.
        t = (self._last_state or {}).get("totals") or {}
        ci = t.get("cost_input_per_million") or 0
        self._p_in.setText(_price_str(ci) if ci else "")
        co = t.get("cost_output_per_million") or 0
        self._p_out.setText(_price_str(co) if co else "")
        cw = t.get("cost_cache_write_per_million")
        ch = t.get("cost_cache_hit_per_million")
        self._p_cw.setText("" if cw is None or cw == ci else _price_str(cw))
        self._p_ch.setText("" if ch is None or ch == ci else _price_str(ch))

        for e in (self._p_in, self._p_out, self._p_cw, self._p_ch):
            e.textChanged.connect(self._price_preview)
        self._reset_armed = False
        self._pricing_dlg = dlg  # 응답 도착 시 위젯이 살아 있게 참조 유지
        self._price_preview()
        dlg.exec()

    def _price_field(self, form: QFormLayout, label: str) -> QLineEdit:
        """가격 입력 한 칸(빈 칸 = 서버 가격 미지정)."""
        e = QLineEdit()
        e.setValidator(QDoubleValidator(0.0, 1e12, 6, e))
        e.setPlaceholderText("0")
        form.addRow(label, e)
        return e

    def _price_val(self, e: QLineEdit):
        """입력 칸의 숫자(빈 칸은 None = 웹 UI의 priceVal)."""
        t = e.text().strip()
        if not t:
            return None
        try:
            return max(0.0, float(t))
        except ValueError:
            return None

    def _price_preview(self):
        """입력값이 바뀌면 비용을 즉시 다시 계산해 보여준다(웹 UI pricePreview)."""
        t = (self._last_state or {}).get("totals") or {}
        inp = self._price_val(self._p_in) or 0
        out = self._price_val(self._p_out) or 0
        cw = self._price_val(self._p_cw)
        cw = inp if cw is None else cw
        ch = self._price_val(self._p_ch)
        ch = inp if ch is None else ch
        given = t.get("prompt") or 0
        held = min(t.get("reused") or 0, given)
        cost = ((given - held) * cw + held * ch + (t.get("written") or 0) * out) / 1e6
        self._p_cost.setText(_usd(cost))
        req = _short(t.get("requests") or 0)
        self._p_meta.setText(f"<b>{req}</b> 요청<br>"
                             f"입력 <b>{_short(t.get('prompt') or 0)}</b> · "
                             f"출력 <b>{_short(t.get('written') or 0)}</b>")
        since = t.get("since")
        try:
            dt = datetime.fromtimestamp(float(since)) if since else None
        except (TypeError, ValueError, OSError, OverflowError):
            dt = None
        self._p_since.setText(
            f"{dt.year}년 {dt.month}월 {dt.day}일부터 집계" if dt else "")
        # 캐시 칸의 자리표시자 = 입력 가격(웹 UI와 동일)
        ph = _price_str(inp)
        self._p_cw.setPlaceholderText(ph)
        self._p_ch.setPlaceholderText(ph)

    def _on_save_pricing(self):
        """저장: 웹 UI savePricing()과 같은 본문으로 POST api/pricing."""
        body = {"cost_input_per_million": self._price_val(self._p_in) or 0,
                "cost_output_per_million": self._price_val(self._p_out) or 0,
                "cost_cache_write_per_million": self._price_val(self._p_cw),
                "cost_cache_hit_per_million": self._price_val(self._p_ch)}
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        self.ctrl.save_pricing(host, port, body, key)

    def _on_reset_totals(self):
        """누계 초기화: 첫 클릭은 무장(안내), 두 번째 클릭이 실제 초기화(웹 UI와 동일)."""
        if not getattr(self, "_reset_armed", False):
            self._reset_armed = True
            self._p_reset.setText("다시 눌러 초기화")
            self._p_msg.setText("현재 누계는 .prev.json에 보관됩니다")
            QTimer.singleShot(4000, self._disarm_reset)
            return
        self._disarm_reset()
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        self.ctrl.reset_totals(host, port, key)

    def _disarm_reset(self):
        self._reset_armed = False
        if hasattr(self, "_p_reset"):
            self._p_reset.setText("누계 초기화")

    def _on_pricing_saved(self, res: dict):
        """저장 결과: 성공하면 대화상자를 닫고, 실패면 사유를 상자에 보여준다."""
        if isinstance(res, dict) and res.get("status") == "ok":
            dlg = getattr(self, "_pricing_dlg", None)
            if dlg is not None:
                dlg.accept()
        else:
            msg = res.get("message") if isinstance(res, dict) else str(res)
            if hasattr(self, "_p_msg"):
                self._p_msg.setText(f"저장 실패: {msg}")

    def _on_totals_reset(self, res: dict):
        """초기화 결과: 성공하면 누계를 0으로 바꾸고 알림을 보여준다(웹 UI와 동일)."""
        if not (isinstance(res, dict) and res.get("status") == "ok"):
            msg = res.get("message") if isinstance(res, dict) else str(res)
            if hasattr(self, "_p_msg"):
                self._p_msg.setText(f"초기화 실패: {msg}")
            return
        t = dict((self._last_state or {}).get("totals") or {})
        t.update({"requests": 0, "prompt": 0, "reused": 0, "written": 0,
                  "since": datetime.now().timestamp()})
        self._last_state["totals"] = t
        self._update_totals_button(t)
        if hasattr(self, "_p_msg"):
            self._p_msg.setText("누계가 초기화되었습니다")
        self._price_preview()

    def set_stream_addr(self, host: str, port: int):
        """로드/확인으로 확정된 서버 주소를 기억한다(스트림 시작용)."""
        self._server_host = str(host or "127.0.0.1")
        try:
            self._server_port = int(port)
        except (TypeError, ValueError):
            self._server_port = 8080

    def start_streams(self):
        """스트림 워커를 시작한다(최초 로드 후 한 번)."""
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        if not self.ctrl.state_stream(host, port, key):
            self.conn_label.setText("연결: 수신 중")
        self.ctrl.log_stream(host, port, key)

    def _on_state_update(self, data: dict):
        if not isinstance(data, dict):
            return
        self._last_state = data
        self.conn_label.setText("연결: 수신 중")
        # 탭2가 보일 때만 표/텍스트까지 채우고, 숨어 있을 때는 라벨만 갱신한다.
        visible = self.tabs is not None and self.tabs.currentIndex() == 1
        self._render_state(data, force=visible)
        self._render_log_ticker_latest()

    def _render_state(self, data: dict, force: bool):
        """상태 JSON으로 상단/히어로/푸터 라벨과(보일 때) 표·텍스트를 채운다.

        force=False(탭2가 숨어 있을 때)는 라벨만, force=True는 전부 채운다.
        """
        if not isinstance(data, dict) or not data:
            return
        engine = data.get("engine") or {}
        live = data.get("live") or {}
        totals = data.get("totals") or {}
        models = data.get("models") or []

        # 모델 이름: models[]의 loaded 상태를 우선, 없으면 engine.model
        shown = ""
        for m in models:
            if isinstance(m, dict) and (m.get("status") or {}).get("value") == "loaded":
                shown = str(m.get("id") or "")
                break
        if not shown:
            shown = str(engine.get("model") or "-")
        self.model_label.setText(f"모델: {shown}")

        # 핵심 숫자 카드(차트 없이 현재값만 크게 표시)
        tok_s = live.get("tok_s")
        prefill = live.get("prefill_tok_s_mean")
        spill = engine.get("spill") or {}
        self.decode_metric.setText(f"{_fmt_num(tok_s)} tok/s")
        self.prefill_metric.setText(f"{_fmt_num(prefill)} tok/s")
        self.vram_metric.setText(
            f"{_fmt_int(engine.get('expert_slots'))} / {_fmt_int(spill.get('total'))}")
        self.ssd_metric.setText(_fmt_int(spill.get("experts")))

        # 누계(웹 UI의 사용량 버튼과 동일하게 버튼 글귀/툴팁으로 표시)
        self._update_totals_button(totals)

        if not force:
            return  # 탭2가 안 보이면 무거운 위젯은 건너뛴다(라벨만 갱신)

        self._render_requests(data.get("requests") or [])
        self._render_slots(data.get("slots") or [], engine, live)
        self._render_hardware(data.get("hardware") or {},
                              data.get("hardware_static") or {})

    def _render_requests(self, requests: list):
        """최근 요청 20건을 표로 채운다(웹 UI의 최근 요청 표와 같은 정보)."""
        rows = [r for r in requests if isinstance(r, dict)][:20]
        self.req_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            values = [
                str(r.get("id") or "-"),
                str(r.get("path") or "-"),
                _fmt_int(r.get("slot")),
                _fmt_num(r.get("duration_s")),
                _fmt_int(r.get("prompt_tokens")),
                _fmt_int(r.get("output_tokens")),
                _fmt_num(r.get("decode_tok_s")),
                _fmt_num(r.get("ttft_s")),
            ]
            for c, text in enumerate(values):
                item = self.req_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.req_table.setItem(i, c, item)
                else:
                    item.setText(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    # 슬롯 상태 영어→한글(웹 UI slotWord/WORD와 동일: 모르는 값은 원문 그대로).
    _SLOT_STATE_KO = {"idle": "대기", "processing": "생성 중",
                      "loading": "로딩", "prefill": "읽는 중",
                      "decode": "생성 중"}

    def _render_slots(self, slots: list, engine: dict, live: dict):
        """엔진 활동 요약 줄 + 슬롯별 상태 표(컨텍스트/생성/채택/히트)."""
        # 요약: 엔진이 지금 무엇을 몇 개로 쓰고 있는지(모델 활동 한눈에).
        live_slots = live.get("slots") or {}
        self.slots_summary.setText(
            f"엔진: {engine.get('model') or '-'} v{engine.get('version') or '-'} · "
            f"컨텍스트 한도 {_fmt_int(engine.get('max_context'))} · "
            f"슬롯 {_fmt_int(live_slots.get('active'))}/"
            f"{_fmt_int(live_slots.get('total'))} 활성 · "
            f"대기열 {_fmt_int(live_slots.get('queue_depth'))} · "
            f"단계 {live.get('phase') or '-'}")

        rows = [s for s in slots if isinstance(s, dict)]
        self.slots_table.setRowCount(len(rows))
        for i, s in enumerate(rows):
            used = s.get("ctx_used")
            n_ctx = s.get("n_ctx")
            pct = ""
            try:
                pct = (f" ({int(float(used or 0) / max(1, int(n_ctx or 1)) * 100)}%)")
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            hit = s.get("hit") or {}
            accepted = s.get("drafts_accepted")
            offered = s.get("drafts_offered")
            draft_pct = ""
            try:
                if offered:
                    draft_pct = (f" ({int(float(accepted or 0) / float(offered) * 100)}%)")
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            state = str(s.get("state") or "-")
            values = [
                _fmt_int(s.get("id")),
                self._SLOT_STATE_KO.get(state, state),
                "예" if s.get("is_processing") else "아니오",
                f"{_fmt_int(used)} / {_fmt_int(n_ctx)}{pct}",
                _fmt_int(s.get("generated")),
                _fmt_num(s.get("tok_s")),
                f"{_fmt_int(accepted)}/{_fmt_int(offered)}{draft_pct}",
                _fmt_pct(hit.get("vram")),
            ]
            for c, text in enumerate(values):
                item = self.slots_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.slots_table.setItem(i, c, item)
                else:
                    item.setText(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    def _render_hardware(self, hw: dict, hw_static: dict):
        """실시간 사용량 표(GPU별/CPU/RAM/디스크) + 정적 정보 요약 줄."""
        if not isinstance(hw, dict):
            return
        names = {}
        for g in (hw_static or {}).get("gpus") or []:
            if isinstance(g, dict):
                names[g.get("index")] = g.get("name")
        # 행: [기기, 사용량, 온도, 전력, 메모리, 대역폭, 비고]
        rows = []
        for gpu in hw.get("gpus") or []:
            if not isinstance(gpu, dict):
                continue
            idx = gpu.get("index")
            parts = gpu.get("vram_parts") or {}
            note = f"SM {_fmt_int(gpu.get('sm_clock'))}MHz"
            if gpu.get("throttle"):
                note += f" · 스로틀링 {gpu['throttle']}"
            if parts:
                note += (f" · VRAM 전문가 {_fmt_gib(parts.get('experts'))}"
                         f" / KV {_fmt_gib(parts.get('kv'))}"
                         f" / 기타 {_fmt_gib(parts.get('other'))} GiB")
            rows.append([
                f"GPU {idx} · {names.get(idx) or '-'}",
                f"{_fmt_int(gpu.get('util'))}%",
                f"{_fmt_int(gpu.get('temp'))}°C",
                f"{_fmt_num(gpu.get('power'))}/{_fmt_num(gpu.get('power_limit'))} W",
                f"{_fmt_gib(gpu.get('mem_used'))}/{_fmt_gib(gpu.get('mem_total'))} GiB",
                f"↓{_fmt_num(gpu.get('pcie_rx_mb'))} ↑{_fmt_num(gpu.get('pcie_tx_mb'))} MB/s",
                note,
            ])
        rows.append([
            f"CPU · {(hw_static or {}).get('cpu_name') or '-'}",
            f"{_fmt_int(hw.get('cpu'))}%",
            "-", "-",
            f"{_fmt_gib(hw.get('ram_used'))}/{_fmt_gib(hw.get('ram_total'))} GiB",
            "-",
            f"코어 {_fmt_int((hw_static or {}).get('cores'))}"
            f"/{_fmt_int((hw_static or {}).get('threads'))}스레드",
        ])
        rows.append([
            "디스크", "-", "-", "-", "-",
            f"읽기 {_fmt_num(hw.get('disk_read_mb'))} MB/s", "-",
        ])
        self.hw_table.setRowCount(len(rows))
        for i, values in enumerate(rows):
            for c, text in enumerate(values):
                item = self.hw_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.hw_table.setItem(i, c, item)
                else:
                    item.setText(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        # 정적 정보 요약: GPU 이름·드라이버·CUDA(코어 수는 표 비고 열에 있음).
        gpu_names = ", ".join(
            str(names.get(g.get("index"))) or "-"
            for g in (hw_static or {}).get("gpus") or [] if isinstance(g, dict)
        ) or "-"
        self.hw_static_label.setText(
            f"GPU: {gpu_names} · "
            f"드라이버 {(hw_static or {}).get('driver') or '-'} · "
            f"CUDA {(hw_static or {}).get('cuda') or '-'}")


    def _append_log_line(self, line: str):
        """로그 한 줄을 등급 색으로 붙인다(오류=빨강, 경고=주황, 디버그=회색)."""
        cursor = self.log_text.textCursor()
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        color = _log_color(line)
        if color is not None:
            fmt.setForeground(color)
        cursor.insertText(line + "\n", fmt)

    def _render_log_ticker_latest(self):
        """푸터 티커는 마지막 로그 줄을 보여준다(라벨만이라 탭2가 안 보여도 갱신)."""
        if self._last_log_line:
            text = self._last_log_line
            if len(text) > 90:
                text = text[:90] + "…"
            self.ticker_label.setText(f"로그: {text}")
            # 티커도 줄 등급에 맞게 색을 입힌다(정보 등급은 QSS 회색으로 복귀).
            color = _log_color(self._last_log_line)
            self.ticker_label.setStyleSheet(
                f"color: {color.name()};" if color is not None else "")

    def _ensure_log_file(self) -> bool:
        """로그 파일을 덧붙이기 모드로 연다. 처음 열 때 재시작 구분선을 남긴다."""
        if self._log_file_handle is not None:
            return True
        try:
            os.makedirs(os.path.dirname(self._log_file_path), exist_ok=True)
            existed = (os.path.isfile(self._log_file_path)
                       and os.path.getsize(self._log_file_path) > 0)
            self._log_file_handle = open(
                self._log_file_path, "a", encoding="utf-8", buffering=1, newline="\n")
            if not self._log_file_started:
                stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                label = "다시 시작" if existed else "로그 시작"
                self._log_file_handle.write(
                    f"===== Basalt GUI {label} {stamp} =====\n")
                self._log_file_handle.flush()
                self._log_file_started = True
            return True
        except Exception:  # noqa: BLE001 - 파일 저장 실패가 로그 표시를 막지 않는다
            self._log_file_handle = None
            return False

    def _write_log_file(self, line: str):
        """로그 한 줄을 파일 끝에 즉시 쓴다(재시작해도 이어서 기록)."""
        if not self._ensure_log_file():
            return
        try:
            self._log_file_handle.write(line.rstrip("\r\n") + "\n")
            self._log_file_handle.flush()
        except Exception:  # noqa: BLE001
            self._close_log_file()

    def _close_log_file(self):
        """열려 있는 로그 파일을 닫는다."""
        handle = self._log_file_handle
        self._log_file_handle = None
        if handle is not None:
            try:
                handle.flush()
                handle.close()
            except Exception:  # noqa: BLE001
                pass

    def _on_log_line(self, line: str):
        self._write_log_file(line)
        self._last_log_line = line
        # 숨겨진 동안에도 버퍼에 쌓아 둔다(탭2 복귀 시 한 번에 복원).
        self._log_buffer.append(line)
        if len(self._log_buffer) > 1000:
            del self._log_buffer[:-1000]
        log_visible = (self.tabs is not None and self.tabs.currentIndex() == 1
                       and self.inner_tabs is not None
                       and self.inner_tabs.tabText(
                           self.inner_tabs.currentIndex()) == "로그")
        if not log_visible:
            # 탭2가 안 보이면 티커 라벨만 갱신한다(무거운 로그 위젯은 건너뜀).
            self._render_log_ticker_latest()
            return
        if self._log_filter == "all" or _is_warn(line):
            self._append_log_line(line)
        self._render_log_ticker_latest()

    def _set_log_filter(self, key: str):
        """[전체]/[경고] 필터를 바꾸고 모아 둔 로그를 다시 그린다."""
        self._log_filter = key
        self._refresh_log_view()
        for btn in self.inner_tabs.findChildren(QPushButton):
            if btn.isCheckable():
                btn.setChecked((btn.text() == "전체") == (key == "all"))

    def _refresh_log_view(self):
        """탭2/로그 탭이 다시 보이면 숨겨진 동안의 로그를 한 번에 채운다."""
        self.log_text.clear()
        for line in self._log_buffer:
            if self._log_filter == "all" or _is_warn(line):
                self._append_log_line(line)

    def _on_unload(self):
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        self.unload_btn.setEnabled(False)
        self.unload_btn.setText("언로드 중…")
        self.ctrl.unload_model(host, port, key)

    def _on_unloaded(self, payload):
        self.unload_btn.setEnabled(True)
        self.unload_btn.setText("언로드")
        if isinstance(payload, dict):
            code = payload.get("code")
            self.statusBar().showMessage(
                f"언로드 요청 완료(HTTP {code})" if code == 200
                else f"언로드 응답: {payload.get('body') or payload}", 8000)
        self.conn_label.setText("연결: 수신 중")

    def _on_stream_status(self, status: str):
        text = str(status or "")
        # 서버가 키를 요구할 때만 입력 칸을 보여준다.
        if "API 키 필요" in text or text.startswith("인증 오류 401"):
            self.api_key_edit.setVisible(True)
            self.api_key_edit.setFocus()
        self.conn_label.setText(f"연결: {text}")

    def _make_input(self, f: Field) -> QWidget:
        if f.path == MODEL_PATH:
            # 모델 파일은 별도 입력칸 없이 models 폴더의 팩 드롭다운 하나로 고른다.
            w = QComboBox()
            w.setAccessibleName("모델 파일 선택")
            w.setToolTip(_field_tooltip(f))
            w.activated.connect(self._on_model_combo_activated)
            self._model_combo = w
            return w
        if f.path == PROFILE_PATH:
            # 프로필 저장 경로도 직접 입력 없이 목록에서 고르게 한다.
            w = QComboBox()
            w.setAccessibleName("프로필 저장 경로 선택")
            w.setToolTip(_field_tooltip(f))
            w.activated.connect(self._on_profile_combo_activated)
            self._profile_combo = w
            return w
        if f.kind == "line":
            w = QLineEdit()
            w.setAccessibleName(f.label)
            return w
        if f.kind == "combo":
            w = QComboBox()
            w.addItems(f.opts)
            w.setAccessibleName(f.label)
            return w
        if f.kind == "check":
            w = QCheckBox()
            w.setAccessibleName(f.label)
            return w
        if f.kind == "float":
            w = QDoubleSpinBox()
            w.setDecimals(f.decimals)
            w.setRange(float(f.lo), float(f.hi))
            w.setSingleStep(f.step)
            w.setAccessibleName(f.label)
            return w
        w = QSpinBox()
        w.setRange(f.lo, f.hi)
        w.setSingleStep(f.step)
        w.setKeyboardTracking(True)
        w.setAccessibleName(f.label)
        return w

    def _make_rec_button(self, f: Field):
        rec = QPushButton("추천")
        rec.setFixedSize(58, 30)
        rec.setProperty("recommend", "true")
        rec_tip = (f"이 컴퓨터에서 검증된 값: {f.rec}" if f.rec is not None
                   else "추천값 없음")
        rec.setToolTip(f"{_field_tooltip(f)}\n{rec_tip}")
        _set_button_icon(rec, QStyle.StandardPixmap.SP_DialogApplyButton,
                         f"{f.label} 추천값 적용")
        rec.setEnabled(f.rec is not None)
        rec.clicked.connect(partial(self._apply_recommend, f))
        self.rec_btns.append((rec, f))
        return rec

    # -- 모델 팩 선택(기능 1) ------------------------------------------------
    def _make_browse_button(self, callback, accessible_name: str, tooltip: str) -> QPushButton:
        browse = QPushButton()
        browse.setProperty("flat", "true")
        browse.setToolTip(tooltip)
        _set_button_icon(browse, QStyle.StandardPixmap.SP_DialogOpenButton,
                         accessible_name, icon_only=True)
        browse.clicked.connect(callback)
        return browse

    def _make_model_browse_button(self) -> QPushButton:
        """models 폴더 밖의 모델을 고를 때 쓰는 보조 버튼."""
        browse = self._make_browse_button(
            self._on_browse_model, "모델 파일 찾아보기",
            ".basalt 모델 팩을 고릅니다(models 폴더 아래면 상대경로로 넣습니다).")
        self._model_browse = browse
        return browse

    def _make_profile_browse_button(self) -> QPushButton:
        """data/profiles 폴더 밖의 프로필을 고를 때 쓰는 보조 버튼."""
        browse = self._make_browse_button(
            self._on_browse_profile, "프로필 파일 찾아보기",
            ".prof 프로필 파일을 고릅니다(data/profiles 폴더 아래면 상대경로로 넣습니다).")
        self._profile_browse = browse
        return browse

    def _sync_model_combo(self, packs):
        """models 폴더의 팩 목록을 드롭다운에 반영한다.

        현재 설정값이 폴더 밖 경로면 선택 항목에 보존하고, 값이 없으면
        빈 항목을 선택해 두어 저장할 때 임의의 팩이 새로 생기지 않게 한다.
        """
        self._model_packs = [str(p) for p in (packs or [])]
        combo = self._model_combo
        if combo is None:
            return
        cur = str(combo.currentText() or "").strip()
        items = list(self._model_packs)
        if cur and cur not in items:
            items.insert(0, cur)
        if not cur:
            items.insert(0, "")
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItems(items)
            combo.setCurrentIndex(combo.findText(cur))
            combo.setVisible(True)
        finally:
            combo.blockSignals(False)

    def _on_model_combo_activated(self, index: int):
        """드롭다운에서 팩을 고르면 선택값이 곧 모델 경로가 된다."""
        combo = self._model_combo
        if combo is None or index < 0:
            return
        text = combo.itemText(index).strip()
        combo.setCurrentIndex(index)
        if text:
            self.statusBar().showMessage(f"모델 팩 선택: {text}", 3000)

    def _sync_profile_combo(self, profiles):
        """data/profiles의 프로필 목록을 드롭다운에 반영한다(현재값 보존)."""
        self._profile_files = [str(p) for p in (profiles or [])]
        combo = self._profile_combo
        if combo is None:
            return
        cur = str(combo.currentText() or "").strip()
        items = list(self._profile_files)
        if cur and cur not in items:
            items.insert(0, cur)
        if not cur:
            items.insert(0, "")
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItems(items)
            combo.setCurrentIndex(combo.findText(cur))
            combo.setVisible(True)
        finally:
            combo.blockSignals(False)

    def _on_profile_combo_activated(self, index: int):
        """드롭다운에서 프로필을 고르면 선택값이 곧 저장 경로가 된다."""
        combo = self._profile_combo
        if combo is None or index < 0:
            return
        text = combo.itemText(index).strip()
        combo.setCurrentIndex(index)
        if text:
            self.statusBar().showMessage(f"프로필 선택: {text}", 3000)

    def _model_path_to_text(self, path: str) -> str:
        """models 폴더 아래면 'models/xxx.basalt' 상대경로, 밖이면 절대경로."""
        p = Path(path)
        models_root = config_io.BASALT_ROOT / "models"
        try:
            rel = p.resolve().relative_to(models_root.resolve())
        except (ValueError, OSError):
            return str(p)
        return (Path("models") / rel).as_posix()

    def _on_browse_model(self):
        start = str(config_io.BASALT_ROOT / "models")
        if not Path(start).is_dir():
            start = str(config_io.BASALT_ROOT)
        path, _fltr = QFileDialog.getOpenFileName(
            self, "모델 팩 선택", start, "Basalt 모델 팩 (*.basalt);;모든 파일 (*.*)")
        if not path:
            return
        text = self._model_path_to_text(path)
        combo = self._model_combo
        if combo is not None:
            idx = combo.findText(text)
            if idx < 0:
                combo.addItem(text)
                idx = combo.count() - 1
            combo.setCurrentIndex(idx)
        self.statusBar().showMessage(f"모델 파일: {text}", 3000)

    def _profile_path_to_text(self, path: str) -> str:
        """Basalt 폴더 아래면 상대경로, 밖이면 절대경로로 돌려준다."""
        p = Path(path)
        try:
            return p.resolve().relative_to(config_io.BASALT_ROOT.resolve()).as_posix()
        except (ValueError, OSError):
            return str(p)

    def _on_browse_profile(self):
        start = str(config_io.BASALT_ROOT / "data" / "profiles")
        if not Path(start).is_dir():
            start = str(config_io.BASALT_ROOT)
        path, _fltr = QFileDialog.getOpenFileName(
            self, "프로필 저장 경로 선택", start, "Basalt 프로필 (*.prof);;모든 파일 (*.*)")
        if not path:
            return
        text = self._profile_path_to_text(path)
        combo = self._profile_combo
        if combo is not None:
            idx = combo.findText(text)
            if idx < 0:
                combo.addItem(text)
                idx = combo.count() - 1
            combo.setCurrentIndex(idx)
        self.statusBar().showMessage(f"프로필 파일: {text}", 3000)

    def _connect(self):
        self.ctrl.loaded.connect(self._on_loaded)
        self.ctrl.saved.connect(self._on_saved)
        self.ctrl.restored.connect(self._on_loaded)
        self.ctrl.health.connect(self._on_health)
        version_signal = getattr(self.ctrl, "basalt_version", None)
        if version_signal is not None:
            version_signal.connect(self._on_basalt_version)
        self.ctrl.error.connect(self._on_error)
        self.ctrl.busy_changed.connect(self._set_busy_ui)
        self.ctrl.server_started.connect(self._on_server_started)
        self.ctrl.server_stopped.connect(self._on_server_stopped)
        # 서버 상태 패널(기능 3): 스트림 시그널 → 위젯 갱신
        self.ctrl.state_update.connect(self._on_state_update)
        self.ctrl.log_line.connect(self._on_log_line)
        self.ctrl.unloaded.connect(self._on_unloaded)
        self.ctrl.pricing_saved.connect(self._on_pricing_saved)
        self.ctrl.totals_reset.connect(self._on_totals_reset)
        self.ctrl.stream_status.connect(self._on_stream_status)

    def _start_status_streams(self, host: str, port: int):
        """로드/확인으로 확정된 주소로 스트림 워커를 띄운다(주소가 같으면 유지)."""
        self.set_stream_addr(host, port)
        self.start_streams()

    # -- 값 채우기 / 모으기 -------------------------------------------------
    def _on_loaded(self, payload):
        # 컨트롤러가 보낸 {"cfg", "bom", "backups", "models", "profiles"} dict를 푼다.
        model_packs: list = []
        profiles: list = []
        if isinstance(payload, dict) and "cfg" in payload:
            cfg = payload.get("cfg") or {}
            had_bom = bool(payload.get("bom"))
            backups = payload.get("backups") or []
            model_packs = payload.get("models") or []
            profiles = payload.get("profiles") or []
        elif isinstance(payload, tuple) and len(payload) == 2:
            cfg, had_bom = payload
            backups = []
        else:
            cfg, had_bom, backups = payload or {}, False, []
        self.cfg = copy.deepcopy(cfg) if isinstance(cfg, dict) else {}
        self.load_ok = True
        self._last_good_path = self.path
        self.path_edit.setText(self.path)
        self._remember_orig_paths(self.cfg)
        self.clamped = {}
        self._unknown_combo = {}
        for f in FIELDS:
            w = self.inputs[f.path]
            v = config_io.get_path(self.cfg, f.path)
            self._set_widget(w, f, v)
        self._sync_model_combo(model_packs)
        self._sync_profile_combo(profiles)
        if self.bom_label is not None:
            self.bom_label.setVisible(had_bom)
        self._refresh_backups(backups)
        self._update_button_states()
        parts = [f"불러옴: {self.path}"]
        if had_bom:
            parts.append("이 파일에는 BOM이 붙어 있어 저장 시 자동으로 제거됩니다")
        parts.extend(self._clamped_lines())
        self.statusBar().showMessage(" | ".join(parts))
        host = str(config_io.get_path(self.cfg, ("server", "host")) or "127.0.0.1")
        try:
            port = int(config_io.get_path(self.cfg, ("server", "port")) or 8080)
        except (TypeError, ValueError):
            port = 8080
        self._start_status_streams(host, port)
        self.ctrl.check(host, port)
        try:
            self.ctrl.fetch_version(host, port)
        except Exception:  # noqa: BLE001 - 버전 표시는 부가 정보라 로드를 막지 않는다
            pass

    def _remember_orig_paths(self, cfg: dict):
        self._orig_paths = {f.path for f in FIELDS if config_io.has_path(cfg, f.path)}

    def _clamped_lines(self) -> list[str]:
        lines = []
        for path, orig in self.clamped.items():
            cur = self._value(path)
            if orig != cur:
                lines.append(f"자동 조정됨: {path[-1]} {orig}→{cur}")
        return lines

    def _unknown_combo_line(self) -> str:
        items = []
        for f in FIELDS:
            if f.kind != "combo":
                continue
            cur = self._value(f.path)
            if cur and cur not in f.opts:
                items.append(f"{f.path[-1]}={cur}")
        if not items:
            return ""
        return f"선택지에 없던 값 {len(items)}개({', '.join(items)})"

    def _set_widget(self, w: QWidget, f: Field, v):
        if isinstance(w, QLineEdit):
            w.setText("" if v is None else str(v))
        elif isinstance(w, QComboBox):
            if f.path in (MODEL_PATH, PROFILE_PATH):
                # 팩/프로필 목록은 전용 sync 함수가 다시 만들므로 여기서 지우지 않는다.
                text = "" if v is None else str(v)
                idx = w.findText(text)
                if idx >= 0:
                    w.setCurrentIndex(idx)
                elif text:
                    w.addItem(text)
                    w.setCurrentIndex(w.count() - 1)
                else:
                    w.setCurrentIndex(-1)
                w.setToolTip(_field_tooltip(f))
                self._unknown_combo.pop(f.path, None)
                return
            # 지난 로드 때 임시로 넣은 값은 지운다(선택지 목록을 되돌림).
            for i in range(w.count() - 1, -1, -1):
                if w.itemText(i) not in f.opts:
                    w.removeItem(i)
            if v is None:
                w.setCurrentIndex(-1)
                w.setToolTip(_field_tooltip(f))
                self._unknown_combo.pop(f.path, None)
            else:
                text = str(v)
                idx = w.findText(text)
                if idx >= 0:
                    w.setCurrentIndex(idx)
                    w.setToolTip(_field_tooltip(f))
                    self._unknown_combo.pop(f.path, None)
                else:
                    # 선택지에 없던 값도 버리지 않고 골라 둔다(round-trip 보존).
                    w.addItem(text)
                    w.setCurrentIndex(w.count() - 1)
                    w.setToolTip(f"{_field_tooltip(f)}\n파일에는 있던 값입니다")
                    self._unknown_combo[f.path] = text
        elif isinstance(w, QCheckBox):
            w.setChecked(bool(v))
        elif isinstance(w, QDoubleSpinBox):
            try:
                num = float(v) if v is not None else 0.0
            except (TypeError, ValueError):
                num = 0.0
            if v is not None and (num < float(f.lo) or num > float(f.hi)):
                self.clamped[f.path] = v
            elif v is not None:
                self.clamped.pop(f.path, None)
            w.setValue(num)
        elif isinstance(w, QSpinBox):
            try:
                num = int(v) if v is not None else 0
            except (TypeError, ValueError):
                try:
                    num = int(float(v))
                except (TypeError, ValueError):
                    num = 0
            if v is not None and (num < f.lo or num > f.hi):
                self.clamped[f.path] = v
            elif v is not None:
                self.clamped.pop(f.path, None)
            w.setValue(num)

    def _gather(self) -> dict:
        cfg = copy.deepcopy(self.cfg)
        for section in ("engine", "server", "models"):
            if section == "models":
                if not isinstance(cfg.get("models"), list) or not cfg["models"]:
                    cfg["models"] = [{}]
            else:
                cfg.setdefault(section, {})
        neutral = {"int": 0, "float": 0.0, "check": False, "line": "", "combo": ""}
        for f in FIELDS:
            w = self.inputs[f.path]
            if isinstance(w, QLineEdit):
                val = w.text().strip()
            elif isinstance(w, QComboBox):
                val = w.currentText()
            elif isinstance(w, QCheckBox):
                val = w.isChecked()
            elif isinstance(w, QDoubleSpinBox):
                val = round(w.value(), 2)
            else:
                val = w.value()
            # 원본 파일에 없던 경로는 중립 기본값일 때 넣지 않는다(기본값이 새로 생기지 않음).
            # 프리셋/추천으로 값을 바꾸면 중립값이 아니어서 정상 기록된다.
            if f.path not in self._orig_paths and val == neutral.get(f.kind):
                continue
            config_io.set_path(cfg, f.path, val)
        return cfg

    # -- 동작 ----------------------------------------------------------------
    def _apply_recommend(self, f: Field):
        self._set_widget(self.inputs[f.path], f, f.rec)
        if f.rec is not None:
            self.statusBar().showMessage(f"{f.label} ← 추천값 {f.rec}", 3000)

    def _apply_preset(self, which: str):
        src = config_io.MACHINE_OPTIMAL if which == "opt" else config_io.MEMORY_LEAN
        for f in FIELDS:
            if f.path in src:
                self._set_widget(self.inputs[f.path], f, src[f.path])
        name = "이 기기 최적(현재)" if which == "opt" else "메모리 여유 우선"
        self.statusBar().showMessage(f"프리셋 적용: {name} (저장은 아직 안 됨)", 5000)

    def _update_button_states(self):
        enabled = self.load_ok and not self._busy_ui
        for btn in self.preset_btns:
            btn.setEnabled(enabled)
        for btn, _ in self.rec_btns:
            btn.setEnabled(enabled)
        self.save_btn.setEnabled(enabled)
        self.restore_btn.setEnabled(enabled and bool(self._orig_paths))
        # 서버 버튼: 꺼졌을 때만 시작, 응답 중(ok/http-*/stalled)일 때는 끄기만 활성.
        # 첫 확인 전엔 둘 다 잠근다. 고장 난 서버도 GUI에서 끌 수 있어야 한다.
        server_ready = enabled and self._server_op is None and self._health_state != ""
        server_down = self._health_state == "down"
        self.start_btn.setEnabled(server_ready and server_down)
        self.stop_btn.setEnabled(server_ready and not server_down)

    def _set_busy_ui(self, busy: bool, message: str | None = None):
        self._busy_ui = busy
        self._update_button_states()
        if busy:
            self.statusBar().showMessage(message or "작업 중...", 0)
        else:
            # 작업이 끝나면 상태바를 "준비"로 되돌린다. 서버 시작/끄기 폴링 중의
            # 버튼 상태는 _update_button_states가 _server_op를 확인해 유지한다.
            self.statusBar().showMessage(message or "준비", 5000)

    def _on_browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "설정 파일 선택", str(config_io.DEFAULT_CONFIG.parent),
            "JSON 설정 (*.json);;모든 파일 (*.*)")
        if path:
            self._set_path_and_load(path)

    def _set_path_and_load(self, path: str):
        self.path = path
        # 마지막 정상 경로는 로드 성공(_on_loaded) 때만 갱신한다(실패한 경로를
        # 정상 경로로 착각해 복원이 무효가 되는 것을 방지).
        self.load_ok = False
        self._update_button_states()
        self.ctrl.path = path
        self.ctrl.load()

    def _on_reload(self):
        path = self.path_edit.text().strip()
        if path:
            self._set_path_and_load(path)

    def _on_check(self, fetch_version: bool = False):
        host = str(self._value(("server", "host")) or "127.0.0.1")
        try:
            port = int(self._value(("server", "port")) or 8080)
        except (TypeError, ValueError):
            port = 8080
        self.health_label.setText("서버: 확인 중...")
        self._set_server_big_state("")
        self._start_status_streams(host, port)
        self.ctrl.check(host, port)
        if fetch_version:
            try:
                self.ctrl.fetch_version(host, port)
            except Exception:  # noqa: BLE001
                pass

    def _on_basalt_version(self, version):
        """조회한 현재 Basalt 버전을 제목 아래에 표시한다."""
        label = getattr(self, "version_label", None)
        if label is None:
            return
        text = str(version or "").strip()
        label.setText(f"Basalt {text}" if text else "Basalt 버전 확인 불가")

    # -- 서버 시작/끄기(기능 2) ---------------------------------------------
    def _editing_default_config(self) -> bool:
        try:
            return Path(self.path).resolve() == config_io.DEFAULT_CONFIG.resolve()
        except OSError:
            return False

    def _on_start_server(self):
        if not self.load_ok or self._busy_ui or self._server_op:
            return
        if self._health_state not in ("", "down"):
            # ok뿐 아니라 http-*/stalled도 포트를 쓰는 서버가 있다는 뜻 → 바로 시작 금지.
            reply = QMessageBox.question(
                self, "서버 재시작", "서버가 이미 실행 중입니다. 끄고 다시 시작할까요?")
            if reply == QMessageBox.StandardButton.Yes:
                self._begin_restart()
            return
        dirty = self._check_dirty()
        if dirty:
            # 저장 없이 띄우면 서버가 이전 설정으로 읽는다 → 먼저 저장을 권한다.
            reply = QMessageBox.question(
                self, "저장 후 시작",
                "먼저 저장해야 서버가 새 설정으로 뜹니다. 저장할까요?")
            if reply != QMessageBox.StandardButton.Yes:
                return
            self._pending_after_save = "start"
            self._on_save()  # 저장 확인 대화상자가 이어서 나온다
            return
        self._do_start()

    def _do_start(self):
        if self._server_op or self._busy_ui:
            return
        self._server_op = "starting"
        self._update_button_states()
        self.statusBar().showMessage("서버 시작 중…(모델 로드에 수십 초)", 0)
        if not self.ctrl.start_server():
            self._server_op = None
            self._update_button_states()

    def _begin_restart(self):
        if self._server_op or self._busy_ui or not self.load_ok:
            return
        self._server_op = "restarting"
        self._update_button_states()
        self.statusBar().showMessage("서버 끄는 중…(재시작)", 0)
        if not self.ctrl.restart_server():
            self._server_op = None
            self._update_button_states()

    def _on_stop_server(self):
        if not self.load_ok or self._busy_ui or self._server_op:
            return
        self._server_op = "stopping"
        self._update_button_states()
        self._poll_timer.stop()
        self.statusBar().showMessage("서버 끄는 중…", 0)
        if not self.ctrl.stop_server():
            self._server_op = None
            self._update_button_states()

    def _on_server_started(self, payload):
        st = payload.get("status") if isinstance(payload, dict) else ""
        if st == "launched":
            # Popen이 끝나도 모델 로드 중이므로 건강 확인이 성공할 때까지
            # starting 상태를 유지해 시작 버튼의 중복 실행을 막는다.
            self._server_op = "starting"
            self._update_button_states()
            self.statusBar().showMessage("서버 시작 중…(모델 로드에 수십 초)", 0)
            self._begin_poll()
        else:
            self._server_op = None
            self._update_button_states()
            self.statusBar().showMessage(f"서버 시작 요청: {st or '알 수 없음'}", 5000)

    def _on_server_stopped(self, payload):
        res = payload if isinstance(payload, dict) else {}
        st = res.get("status")
        if st == "needs_force":
            # 강제 종료는 한 번 더 묻고 진행한다(Defender 경고 가능 안내).
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("강제 종료 확인")
            box.setText("일반 종료가 되지 않아 강제 종료를 시도합니다.\n"
                        "(보안 프로그램이 경고할 수 있습니다)")
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.button(QMessageBox.StandardButton.Yes).setText("계속")
            box.button(QMessageBox.StandardButton.No).setText("취소")
            if box.exec() == QMessageBox.StandardButton.Yes:
                self.statusBar().showMessage("서버 끄는 중…(강제 종료)", 0)
                self.ctrl.force_stop(res.get("pids") or {})
            else:
                self.ctrl.cancel_server_op()
            return
        self._server_op = None
        self._update_button_states()
        if st == "stopped":
            self.statusBar().showMessage(str(res.get("detail") or "서버를 껐습니다."), 8000)
            self._on_check()
        elif st == "already":
            self.statusBar().showMessage("서버가 이미 꺼져 있습니다.", 5000)
            self._on_check()
        elif st == "busy":
            notes = "\n".join(f"- {n}" for n in (res.get("notes") or []))
            QMessageBox.warning(
                self, "서버 끄기 실패",
                "강제 종료 후에도 포트가 점유되어 있습니다.\n"
                "작업 관리자에서 basalt.exe / basalt-serve.bat 관련 프로세스를 직접 종료해 주세요.\n\n"
                f"{res.get('detail') or ''}" + (f"\n{notes}" if notes else ""))
            self._on_check()
        elif st == "cancelled":
            self.statusBar().showMessage(
                str(res.get("detail") or "강제 종료가 취소되었습니다."), 5000)
            self._on_check()

    # -- 시작 후 헬스 폴링(2초 간격, 최대 90초) ------------------------------
    def _begin_poll(self):
        self._poll_left = POLL_MAX_TICKS
        self._poll_timer.start()

    def _poll_tick(self):
        if self._health_state == "ok":
            self._poll_timer.stop()
            return
        self._poll_left -= 1
        if self._poll_left <= 0:
            self._poll_timer.stop()
            if self._server_op:
                self._server_op = None
                self._update_button_states()
            self.statusBar().showMessage(
                "서버가 90초 안에 실행 상태가 되지 않았습니다."
                " '서버 확인'으로 상태를 확인해 주세요.", 10000)
            return
        self._on_check()  # 기존 확인 경로 재사용(라벨 갱신 + ctrl.check)

    def _value(self, path: tuple):
        w = self.inputs.get(path)
        if w is None:
            return None
        if isinstance(w, QLineEdit):
            return w.text().strip()
        if isinstance(w, QComboBox):
            return w.currentText()
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QDoubleSpinBox):
            return round(w.value(), 2)
        if isinstance(w, QSpinBox):
            return w.value()
        return None

    def _save_window_state(self):
        """현재 창 형태(크기·위치·최대화 여부)를 QByteArray로 저장한다."""
        try:
            _save_window_geometry(self.saveGeometry())
        except Exception:  # noqa: BLE001 - 저장 실패로 닫기를 막지 않는다
            pass

    # -- 표 열 너비 기억(드래그로 조절한 상태를 껏다 켜도 유지) --------------
    def _on_table_resized(self, _index, _old, _new):
        """열 너비가 바뀌면 0.4초 뒤 일괄 저장(드래그 중 반복 저장 방지)."""
        if self._tables_ready:
            self._table_width_timer.start()

    def _save_table_widths_now(self):
        """세 표의 현재 열 너비를 저장한다."""
        try:
            _save_table_widths({
                "slots": [self.slots_table.columnWidth(c)
                          for c in range(self.slots_table.columnCount())],
                "hw": [self.hw_table.columnWidth(c)
                       for c in range(self.hw_table.columnCount())],
                "req": [self.req_table.columnWidth(c)
                        for c in range(self.req_table.columnCount())],
            })
        except Exception:  # noqa: BLE001 - 저장 실패로 닫기를 막지 않는다
            pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._geo_timer.start()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._geo_timer.start()

    def _accept_close(self, event):
        """실제로 닫기가 확정된 뒤에만 폴링과 스트림을 정리한다."""
        self._poll_timer.stop()
        try:
            self.ctrl.stop_streams()
        except Exception:  # noqa: BLE001 - 정리 실패로 닫기를 막지 않는다
            pass
        self._close_log_file()
        event.accept()

    def closeEvent(self, event):
        """미저장 변경을 확인하고, 저장 후 닫기는 저장 완료까지 미룬다."""
        self._save_window_state()
        if self._tables_ready:
            self._save_table_widths_now()
        if not self.load_ok:
            event.ignore()
            reply = QMessageBox.question(self, "닫기", "설정을 읽지 못했습니다. 닫으시겠습니까?")
            if reply == QMessageBox.StandardButton.Yes:
                self._accept_close(event)
            return
        dirty = self._check_dirty()
        if dirty:
            reply = QMessageBox.question(self, "변경 사항",
                f"저장하지 않고 닫으면 변경 사항이 모두 사라집니다.\n"
                f"변경된 항목: {len(dirty)}\n\n"
                "저장하시겠습니까?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
            if reply == QMessageBox.StandardButton.Save:
                event.ignore()
                if self._busy_ui:
                    # 이전 저장 스냅샷에 방금 편집한 값이 없을 수 있으므로
                    # 그 완료를 닫기 저장으로 재사용하지는 않는다.
                    self.statusBar().showMessage(
                        "현재 작업이 끝난 뒤 다시 닫아 주세요.", 5000)
                    return
                self._close_after_save = True
                self._on_save()
                # 확인 취소·변경 없음·즉시 오류처럼 비동기 저장이 시작되지 않았으면
                # 다음 닫기 시도에 영향을 남기지 않는다.
                if not self._busy_ui:
                    self._close_after_save = False
                return
            if reply == QMessageBox.StandardButton.Discard:
                self._accept_close(event)
                return
            event.ignore()
            return
        self._accept_close(event)

    def _check_dirty(self) -> list[str]:
        """현재 화면과 self.cfg 사이의 실제 저장 대상 변경 사항을 반환한다."""
        lines = []
        neutral = {"int": 0, "float": 0.0, "check": False, "line": "", "combo": ""}
        for f in FIELDS:
            if f.path not in self.inputs:
                continue
            val = self._value(f.path)
            # _gather에서 파일에 쓰지 않는 '원래 없던 중립값'은 변경으로 세지 않는다.
            if f.path not in self._orig_paths and val == neutral.get(f.kind):
                continue
            before = config_io.get_path(self.cfg, f.path)
            if before != val:
                lines.append(f"{f.path[-1]}: {before} → {val}")
        return lines

    def _on_save(self):
        if self._busy_ui and (self._close_after_save or self._pending_after_save):
            # 닫기/서버 시작으로 이어지는 저장을 두 번 실행하지 않는다.
            # 기존 저장의 완료·실패 신호가 플래그를 관리하도록 그대로 둔다.
            self.statusBar().showMessage("저장이 끝나기를 기다리고 있습니다…", 3000)
            return
        if not self.load_ok:
            self._pending_after_save = None  # 저장 불가 → 저장 후 시작 체인도 중단
            QMessageBox.warning(self, "저장 불가", "설정을 읽을 수 없어 저장할 수 없습니다. 파일 경로를 확인해 주세요.")
            return
        new_cfg = self._gather()
        before = self.cfg
        diff_lines = config_io.diff(before, new_cfg, [f.path for f in FIELDS])
        warnings = config_io.validate(new_cfg)
        # M2: 선택지에 없던 값 표시
        extra = self._unknown_combo_line()
        if extra:
            diff_lines = [extra] + diff_lines
        # M8: 스핀박스 자동 조정 표시
        clamped = self._clamped_lines()
        if clamped:
            diff_lines = clamped + diff_lines
        if not diff_lines:
            if self._pending_after_save == "start":
                # 저장할 변경이 없으니 곧바로 서버 시작으로 넘어간다.
                self._pending_after_save = None
                self._do_start()
                return
            QMessageBox.information(self, "변경 없음", "바꾼 내용이 없습니다.")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("저장할까요?")
        box.setText("아래 내용으로 설정 파일을 고칩니다(이전 파일은 자동 백업).")
        box.setInformativeText("\n".join(diff_lines))
        if warnings:
            box.setDetailedText("\n".join(f"- {w}" for w in warnings))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("저장")
        box.button(QMessageBox.StandardButton.No).setText("취소")
        if box.exec() != QMessageBox.StandardButton.Yes:
            self._pending_after_save = None  # 저장 취소 → 저장 후 시작 체인도 중단
            return
        self.ctrl.save(new_cfg, diff_lines)

    def _on_saved(self, payload):
        if isinstance(payload, tuple) and len(payload) == 3:
            # (backup_path, saved_cfg, diff_lines)
            backup, saved_cfg, diff_lines = payload
            self.cfg = copy.deepcopy(saved_cfg)
            self.load_ok = True
            self._remember_orig_paths(self.cfg)
            self._refresh_backups()
            self.statusBar().showMessage(
                f"저장 완료 - 서버를 재시작해야 적용됩니다. 백업: {Path(backup).name}",
                10000)
        else:
            # 예전 형태 호환
            backup = payload
            self.cfg = copy.deepcopy(self.cfg)
            self._refresh_backups()
            self.statusBar().showMessage(
                f"저장 완료 - 서버를 재시작해야 적용됩니다. 백업: {Path(backup).name}",
                10000)
        close_after_save = self._close_after_save
        self._close_after_save = False
        if close_after_save:
            # 디스크 저장이 끝난 지금 닫아야 사용자가 고른 '저장 후 닫기'가 보장된다.
            self._pending_after_save = None
            self.close()
            return
        pending = self._pending_after_save
        self._pending_after_save = None
        if pending == "start":
            self._do_start()
            return
        # 서버가 실행 중이면 저장한 설정을 바로 적용할 수 있게 재시작을 권한다.
        self._maybe_offer_restart_after_save()

    def _maybe_offer_restart_after_save(self):
        """서버 실행 중에 저장했다면 재시작을 권한다(기본 설정 파일을 열 때만)."""
        if (self._pending_after_save is not None or self._server_op is not None
                or self._busy_ui or self._health_state != "ok"
                or not self._editing_default_config()):
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("서버 재시작")
        box.setText("서버가 실행 중입니다. 지금 재시작할까요?(모델/설정 변경 적용)")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("재시작")
        box.button(QMessageBox.StandardButton.No).setText("나중에")
        if box.exec() == QMessageBox.StandardButton.Yes:
            self._begin_restart()

    def _set_server_big_state(self, state: str):
        """메인 화면 우측 상단 큰 배지: 실행 중(초록)/꺼짐(빨강)/확인 중(노랑)."""
        text = {"ok": "● 서버 실행 중", "down": "● 서버 꺼짐"}.get(
            state, "● 서버 확인 중…")
        visual_state = state if state in ("ok", "down") else "checking"
        self.server_big_label.setText(text)
        self.server_big_label.setProperty("state", visual_state)
        # 동적 QSS 속성이 바뀐 뒤 배지 색을 다시 계산한다.
        self.server_big_label.style().unpolish(self.server_big_label)
        self.server_big_label.style().polish(self.server_big_label)

    def _on_health(self, state: str):
        self._health_state = str(state)
        text = {"ok": "서버: 실행 중", "down": "서버: 꺼짐"}.get(state, f"서버: {state}")
        color = {"ok": "#16A34A", "down": "#64748B"}.get(state, "#EAB308")
        self.health_label.setText(text)
        self.health_label.setStyleSheet(f"color: {color};")
        self._set_server_big_state(state)
        if self._poll_timer.isActive() and state == "ok":
            # 시작 대기 폴링: '실행 중' 전환을 확인했으니 폴링을 끝낸다.
            self._poll_timer.stop()
            if self._server_op:
                self._server_op = None
            self.statusBar().showMessage("서버가 실행 중입니다.", 8000)
            # 방금 뜬 서버의 실제 버전을 /props로 다시 읽는다.
            try:
                host, port = self._status_host_port()
                self.ctrl.fetch_version(host, port)
            except Exception:  # noqa: BLE001
                pass
        self._update_button_states()

    def _on_error(self, kind_msg):
        if isinstance(kind_msg, tuple) and len(kind_msg) == 2:
            kind, msg = kind_msg
        else:
            kind, msg = "unknown", str(kind_msg)
        self.statusBar().showMessage(f"오류: {msg}", 10000)
        if kind in ("start", "stop"):
            # 서버 시작/끄기 실패: 진행 표시를 풀고 모달로 알린다.
            self._server_op = None
            self._update_button_states()
            QMessageBox.critical(self, "서버 작업 오류", msg)
            return
        if kind == "load":
            # 로드 실패: 메시지 내용과 무관하게 항상 마지막 정상 경로로 되돌린다.
            # 첫 로드 실패 등으로 마지막 정상 경로가 없으면 복원은 생략한다.
            self.load_ok = False
            if self._last_good_path:
                self.path_edit.setText(self._last_good_path)
            self._update_button_states()
            QMessageBox.critical(self, "설정 파일 문제", msg)
            return
        if kind in ("save", "restore"):
            self._pending_after_save = None  # 저장 실패 → 저장 후 시작 체인도 중단
            self._close_after_save = False   # 저장 실패 시 창은 열어 두고 오류를 보인다.
            QMessageBox.critical(self, "설정 파일 문제", f"파일: {self.path_edit.text()}\n{msg}")
            self.load_ok = True  # 이미 로드된 것이므로 다시 읽어야 함
            self._update_button_states()

    def _refresh_backups(self, backups: list[str] = None):
        self.backup_combo.clear()
        items = backups if backups is not None else [str(p) for p in config_io.backups(self.path)]
        for b in items[:15]:
            p = Path(b)
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            self.backup_combo.addItem(f"{p.name}  ({size} 바이트)", b)
        if not items:
            self.backup_combo.addItem("(백업 없음)", "")

    def _on_restore(self):
        data = self.backup_combo.currentData()
        if not data:
            QMessageBox.information(self, "되돌리기", "되돌릴 백업이 없습니다.")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("정말 되돌릴까요?")
        box.setText(f"이 백업으로 설정을 되돌립니다:\n{Path(data).name}\n"
                    "현재 파일은 그 전에 한 번 더 백업됩니다.")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("되돌리기")
        box.button(QMessageBox.StandardButton.No).setText("취소")
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.ctrl.restore(data)


def main():
    # Qt6는 이미 High DPI 스케일링을 기본으로 지원한다.
    # Qt5 호환을 위한 속성은 필요하지 않다.
    app = QApplication(sys.argv)
    app.setApplicationName("Basalt 설정 도우미")
    app.setFont(QFont("Malgun Gothic", 10))
    app.setStyleSheet(STYLESHEET)
    path = sys.argv[1] if len(sys.argv) > 1 else str(config_io.DEFAULT_CONFIG)
    ctrl = Controller(path, parent=app)
    win = MainWindow(ctrl, path)
    win.show()
    # m8: selftest 환경 변수 설정 시 헬스체크 타임아웃(최대 3초)보다 넉넉한
    # 6초 후, 살아 있는 워커를 정리한 뒤 종료한다(오프스크린 검증용, 워커가
    # 살아 있는 채 종료돼 abort가 날 여지를 없앤다).
    if os.environ.get("BASALT_GUI_SELFTEST"):
        def _selftest_quit():
            ctrl.shutdown()  # 일반 워커 + 스트림 워커까지 함께 정리
            app.quit()
        QTimer.singleShot(6000, _selftest_quit)
    exit_code = app.exec()
    # 창만 닫고 바로 sys.exit하면 실행 중인 QThread가 파괴될 수 있으므로
    # 일반 종료 경로에서도 일반 워커와 스트림을 모두 정리한다.
    try:
        win._close_log_file()
    except Exception:  # noqa: BLE001
        pass
    ctrl.shutdown()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()