"""Basalt 설정 도우미 - 서버 상태 대시보드용 카드 빌더.

values are drawn inside the graphs (그래프가 자기 역할·현재값을 직접 표시한다).
따라서 카드 밖에는 중복 라벨을 두지 않는다.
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


def _stat_row(caption: str) -> tuple[QWidget, QLabel]:
    """'항목 값' 한 줄(그래프가 없는 숫자 전용 항목에만 쓴다)."""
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


def _graph(tip: str, color: str, fixed_max: float | None = None) -> Sparkline:
    g = Sparkline(capacity=_GRAPH_CAPACITY, fixed_max=fixed_max, color=color)
    g.setToolTip(tip)
    return g


def make_metric_graph_card(title: str, tooltip: str, graph_tooltip: str,
                           color: str = COLOR_DECODE) -> tuple:
    """상단 KPI 카드: 제목 + 큰 값 + 그래프(라벨은 제목이 겸한다)."""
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


def make_gpu_card(name: str) -> dict:
    """GPU 카드: 제목은 카드에 한 번만, 점유/VRAM 값은 그래프 안에 표시."""
    box = _card(name)
    outer = QVBoxLayout(box)
    outer.setContentsMargins(8, 6, 8, 8)
    outer.setSpacing(3)
    body = QHBoxLayout()
    body.setSpacing(8)

    left = QVBoxLayout()
    left.setSpacing(3)
    cells = {}
    for key, caption in (("temp", "온도"), ("power", "전력")):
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
    cells["util_graph"] = _graph("GPU 점유율 추세(%)", COLOR_GPU_UTIL, 100.0)
    cells["mem_graph"] = _graph("VRAM 점유 추세(%)", COLOR_GPU_MEM, 100.0)
    for g in (cells["util_graph"], cells["mem_graph"]):
        g.setMinimumWidth(90)
        right.addWidget(g)
    body.addLayout(right, 1)

    outer.addLayout(body)
    cells["box"] = box
    return cells


def make_host_card() -> dict:
    """호스트 카드: CPU/RAM 값은 그래프 안에, 나머지만 숫자 행으로."""
    box = _card("호스트 (CPU · RAM · 디스크)")
    col = QVBoxLayout(box)
    col.setContentsMargins(8, 6, 8, 8)
    col.setSpacing(3)

    header = QLabel("드라이버 - · CUDA -")
    header.setProperty("hint", "true")
    header.setWordWrap(True)
    col.addWidget(header)

    disk_row, cells_disk = _stat_row("디스크 읽기")
    col.addWidget(disk_row)

    graphs = QHBoxLayout()
    graphs.setSpacing(6)
    cells = {
        "header": header,
        "disk": cells_disk,
        "cpu_graph": _graph("CPU 점유율 추세(%)", COLOR_GPU_UTIL, 100.0),
        "ram_graph": _graph("RAM 사용량 추세", COLOR_VRAM),
        "box": box,
    }
    graphs.addWidget(cells["cpu_graph"])
    graphs.addWidget(cells["ram_graph"])
    col.addLayout(graphs)
    return cells


def make_slot_card() -> dict:
    """슬롯 카드: 상태는 제목에, tok/s는 그래프 안에. 나머지만 숫자 행."""
    box = _card("슬롯")
    grid = QGridLayout(box)
    grid.setContentsMargins(8, 6, 8, 8)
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
    cells["box"] = box
    cells["header"] = header
    return cells
