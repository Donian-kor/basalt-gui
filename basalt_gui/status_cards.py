"""Basalt 설정 도우미 - 서버 상태 대시보드용 카드 빌더.

GPU / 호스트 / 슬롯을 '하나의 카드' 안에 섹션으로 묶고, 순서는
슬롯(작업) → 호스트(시스템) → GPU(연산)로 정렬한다.
그래프는 모두 같은 크기이고, 역할·현재값 문자열은 그래프 중앙에 들어간다.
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

COLOR_DECODE = "#2563eb"
COLOR_PREFILL = "#0891b2"
COLOR_VRAM = "#7c3aed"
COLOR_SSD = "#b45309"
COLOR_GPU_UTIL = "#2563eb"
COLOR_GPU_MEM = "#7c3aed"
COLOR_SLOT_SPEED = "#2563eb"

_GRAPH_CAPACITY = 60
GRAPH_WIDTH = 150   # 모든 그래프를 같은 크기로 맞춘다.
GRAPH_HEIGHT = 46


def _card(title: str, tooltip: str = "") -> QGroupBox:
    box = QGroupBox(title)
    box.setProperty("card", "true")
    if tooltip:
        box.setToolTip(tooltip)
    return box


def _graph(tip: str, color: str, fixed_max: float | None = None) -> Sparkline:
    g = Sparkline(capacity=_GRAPH_CAPACITY, fixed_max=fixed_max, color=color)
    g.setFixedSize(GRAPH_WIDTH, GRAPH_HEIGHT)
    g.setToolTip(tip)
    return g


def _stat_row(caption: str) -> tuple[QWidget, QLabel]:
    """'항목 값' 한 줄(그래프가 없는 숫자 전용 항목에만)."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    name = QLabel(caption)
    name.setProperty("cardLabel", "true")
    name.setMinimumWidth(64)
    value = QLabel("-")
    value.setProperty("cardValue", "true")
    lay.addWidget(name)
    lay.addWidget(value)
    lay.addStretch(1)
    return row, value


def _section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("strong", "true")
    return label


def make_metric_graph_card(title: str, tooltip: str, graph_tooltip: str,
                           color: str = COLOR_DECODE) -> tuple:
    """상단 KPI 카드: 제목 + 큰 값 + 같은 크기의 그래프."""
    box = _card(title, tooltip)
    col = QVBoxLayout(box)
    col.setContentsMargins(10, 6, 10, 8)
    col.setSpacing(2)
    value = QLabel("-")
    value.setProperty("metricValue", "true")
    value.setAlignment(Qt.AlignmentFlag.AlignCenter)
    value.setAccessibleName(title)
    col.addWidget(value)
    graph = _graph(graph_tooltip, color)
    col.addWidget(graph)
    return box, value, graph


def make_dashboard_card() -> dict:
    """슬롯·호스트·GPU 섹션을 담는 하나의 카드.

    반환 dict의 'slot'/'host'/'gpu' 레이아웃에 위젯을 넣고 빼며 갱신한다.
    """
    box = _card("시스템 상태")
    col = QVBoxLayout(box)
    col.setContentsMargins(8, 6, 8, 8)
    col.setSpacing(6)

    # 1) 슬롯(작업 중인 것부터 보여준다)
    col.addWidget(_section_title("슬롯"))
    slot_layout = QVBoxLayout()
    slot_layout.setSpacing(6)
    col.addLayout(slot_layout)

    # 2) 호스트(CPU/RAM/디스크)
    col.addWidget(_section_title("호스트 (CPU · RAM · 디스크)"))
    host_layout = QVBoxLayout()
    host_layout.setSpacing(4)
    col.addLayout(host_layout)
    host_header = QLabel("드라이버 - · CUDA -")
    host_header.setProperty("hint", "true")
    host_layout.addWidget(host_header)
    disk_row, disk_value = _stat_row("디스크 읽기")
    host_layout.addWidget(disk_row)
    host_graphs = QHBoxLayout()
    host_graphs.setSpacing(8)
    cpu_graph = _graph("CPU 점유율 추세(%)", COLOR_GPU_UTIL, 100.0)
    ram_graph = _graph("RAM 사용량 추세", COLOR_VRAM)
    host_graphs.addWidget(cpu_graph)
    host_graphs.addWidget(ram_graph)
    host_layout.addLayout(host_graphs)
    host = {"header": host_header, "disk": disk_value,
            "cpu_graph": cpu_graph, "ram_graph": ram_graph}

    # 3) GPU(연산 자원)
    col.addWidget(_section_title("GPU"))
    gpu_layout = QVBoxLayout()
    gpu_layout.setSpacing(6)
    col.addLayout(gpu_layout)

    return {"box": box, "slot": slot_layout, "host": host, "gpu": gpu_layout}


def make_gpu_section(name: str) -> dict:
    """GPU 한 장 분량: 왼쪽 숫자, 오른쪽 그래프 2개(세로)."""
    widget = QWidget()
    row = QHBoxLayout(widget)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)

    left = QVBoxLayout()
    left.setSpacing(3)
    header = QLabel(name)
    header.setProperty("strong", "true")
    header.setWordWrap(True)
    left.addWidget(header)
    cells = {}
    for key, caption in (("temp", "온도"), ("power", "전력")):
        line, value = _stat_row(caption)
        cells[key] = value
        left.addWidget(line)
    bw_row, cells["bw"] = _stat_row("대역폭")
    left.addWidget(bw_row)
    note = QLabel("-")
    note.setProperty("cardLabel", "true")
    note.setWordWrap(True)
    cells["note"] = note
    left.addWidget(note)
    row.addLayout(left, 2)

    right = QVBoxLayout()
    right.setSpacing(6)
    cells["util_graph"] = _graph("GPU 점유율 추세(%)", COLOR_GPU_UTIL, 100.0)
    cells["mem_graph"] = _graph("VRAM 점유 추세(%)", COLOR_GPU_MEM, 100.0)
    for g in (cells["util_graph"], cells["mem_graph"]):
        right.addWidget(g)
    row.addLayout(right, 1)

    cells["box"] = widget
    cells["header"] = header
    return cells


def make_slot_section() -> dict:
    """슬롯 한 개: 상태는 제목에, tok/s는 그래프 안에."""
    widget = QWidget()
    grid = QGridLayout(widget)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(3)

    header = QLabel("슬롯 -")
    header.setProperty("strong", "true")
    grid.addWidget(header, 0, 0, 1, 2)

    cells = {}
    for i, (key, caption) in enumerate((
            ("ctx", "컨텍스트"), ("draft", "채택"), ("hit", "VRAM 적중")), 1):
        line, value = _stat_row(caption)
        cells[key] = value
        grid.addWidget(line, i, 0)

    cells["graph"] = _graph("슬롯 생성 속도(tok/s) 추세", COLOR_SLOT_SPEED)
    grid.addWidget(cells["graph"], 1, 1, 3, 1)
    cells["box"] = widget
    cells["header"] = header
    return cells
