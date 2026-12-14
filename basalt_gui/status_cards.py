"""Basalt 설정 도우미 - 서버 상태 대시보드용 카드 빌더.

지표·GPU·슬롯을 '카드 + 미니 그래프' 형태로 만든다. 위젯 조립만 담당하며
데이터 채우기는 status_panel의 렌더 함수가 한다.
항목 이름과 값은 한 줄에 붙여 둬서(라벨: 값) 어떤 수치가 어디에 속하는지 바로 보인다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from .sparkline import Sparkline

# 그래프 기본 색(지표별로 구분해 한 화면에서 여러 선을 구별하게 한다).
COLOR_DECODE = "#2563eb"
COLOR_PREFILL = "#0891b2"
COLOR_VRAM = "#7c3aed"
COLOR_SSD = "#b45309"
COLOR_GPU_UTIL = "#2563eb"
COLOR_GPU_MEM = "#7c3aed"
COLOR_SLOT_SPEED = "#2563eb"

_GRAPH_CAPACITY = 60   # 약 한 분(프레임 간격 추정) 분량을 기억한다.


def _card(title: str, tooltip: str = "") -> QGroupBox:
    box = QGroupBox(title)
    box.setProperty("card", "true")
    if tooltip:
        box.setToolTip(tooltip)
    return box


def _stat_row(caption: str, tooltip: str = "") -> tuple[QWidget, QLabel]:
    """'항목  값' 한 줄. 값이 항목 바로 옆에 붙어 어떤 수치인지 바로 읽힌다."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    name = QLabel(caption)
    name.setProperty("cardLabel", "true")
    if tooltip:
        name.setToolTip(tooltip)
    name.setMinimumWidth(64)
    value = QLabel("-")
    value.setProperty("cardValue", "true")
    value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    lay.addWidget(name)
    lay.addWidget(value)
    lay.addStretch(1)
    return row, value


def _graph(capacity: int, tip: str, color: str,
           fixed_max: float | None = None, label: str = "") -> Sparkline:
    g = Sparkline(capacity=capacity, fixed_max=fixed_max, color=color, label=label)
    g.setToolTip(tip)
    return g


def make_metric_graph_card(title: str, tooltip: str, graph_tooltip: str,
                           fixed_max: float | None = None,
                           color: str = COLOR_DECODE, label: str = "") -> tuple:
    """상단 KPI 카드: 현재값 + 추세 그래프. (카드, 값 라벨, 그래프)."""
    box = _card(title, tooltip)
    col = QVBoxLayout(box)
    col.setContentsMargins(10, 6, 10, 8)
    col.setSpacing(2)
    value = QLabel("-")
    value.setProperty("metricValue", "true")
    value.setAlignment(Qt.AlignmentFlag.AlignCenter)
    value.setAccessibleName(title)
    col.addWidget(value)
    graph = _graph(_GRAPH_CAPACITY, graph_tooltip, color, fixed_max, label)
    col.addWidget(graph)
    return box, value, graph


def make_gpu_card(name: str) -> dict:
    """GPU 한 장 카드: 왼쪽은 숫자 4개, 오른쪽은 그래프 2개(세로 배열)."""
    box = _card(name)
    outer = QVBoxLayout(box)
    outer.setContentsMargins(8, 6, 8, 8)
    outer.setSpacing(3)

    body = QHBoxLayout()
    body.setSpacing(8)

    left = QVBoxLayout()
    left.setSpacing(3)
    header = QLabel(name)
    header.setProperty("strong", "true")
    header.setWordWrap(True)
    left.addWidget(header)

    cells = {}
    for key, caption in (("util", "점유"), ("temp", "온도"),
                         ("power", "전력"), ("mem", "메모리")):
        row, value = _stat_row(caption)
        cells[key] = value
        left.addWidget(row)
    bw_row, cells["bw"] = _stat_row("대역폭")
    left.addWidget(bw_row)
    note = QLabel("-")
    note.setProperty("cardLabel", "true")
    note.setWordWrap(True)
    cells["note"] = note
    left.addWidget(note)
    body.addLayout(left, 2)

    right = QVBoxLayout()
    right.setSpacing(6)
    cells["util_graph"] = _graph(_GRAPH_CAPACITY, "GPU 점유율 추세(%)",
                                 COLOR_GPU_UTIL, 100.0, "점유 %")
    cells["mem_graph"] = _graph(_GRAPH_CAPACITY, "VRAM 점유 추세(%)",
                                COLOR_GPU_MEM, 100.0, "VRAM %")
    for g in (cells["util_graph"], cells["mem_graph"]):
        g.setMinimumWidth(90)
        right.addWidget(g)
    body.addLayout(right, 1)

    outer.addLayout(body)
    cells["box"] = box
    cells["header"] = header
    return cells


def make_host_card() -> dict:
    """호스트 카드: CPU/RAM/디스크 숫자 + CPU·RAM 그래프."""
    box = _card("호스트 (CPU · RAM · 디스크)")
    col = QVBoxLayout(box)
    col.setContentsMargins(8, 6, 8, 8)
    col.setSpacing(3)

    header = QLabel("호스트 정보 대기 중…")
    header.setProperty("strong", "true")
    header.setWordWrap(True)
    col.addWidget(header)

    cells = {}
    for key, caption in (("cpu", "CPU"), ("ram", "RAM"),
                         ("disk", "디스크 읽기")):
        row, value = _stat_row(caption)
        cells[key] = value
        col.addWidget(row)

    graphs = QHBoxLayout()
    graphs.setSpacing(6)
    cells["cpu_graph"] = _graph(_GRAPH_CAPACITY, "CPU 점유율 추세(%)",
                                COLOR_GPU_UTIL, 100.0, "CPU %")
    cells["ram_graph"] = _graph(_GRAPH_CAPACITY, "RAM 사용량 추세",
                                COLOR_VRAM, None, "RAM")
    graphs.addWidget(cells["cpu_graph"])
    graphs.addWidget(cells["ram_graph"])
    col.addLayout(graphs)

    cells["box"] = box
    cells["header"] = header
    return cells


def make_slot_card() -> dict:
    """슬롯 한 개 카드: 항목:값 나란히 + 속도 그래프."""
    box = _card("슬롯")
    grid = QGridLayout(box)
    grid.setContentsMargins(8, 6, 8, 8)
    grid.setSpacing(3)

    header = QLabel("슬롯 -")
    header.setProperty("strong", "true")
    grid.addWidget(header, 0, 0, 1, 2)

    cells = {}
    for row_idx, (key, caption) in enumerate((
            ("state", "상태"), ("ctx", "컨텍스트"),
            ("speed", "tok/s"), ("draft", "채택"), ("hit", "VRAM 적중")), 1):
        line, value = _stat_row(caption)
        cells[key] = value
        grid.addWidget(line, row_idx, 0)

    cells["graph"] = _graph(_GRAPH_CAPACITY, "슬롯 생성 속도(tok/s) 추세",
                            COLOR_SLOT_SPEED, None, "tok/s")
    grid.addWidget(cells["graph"], 1, 1, 5, 1)

    cells["box"] = box
    cells["header"] = header
    return cells
