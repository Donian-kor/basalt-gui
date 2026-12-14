"""Basalt 설정 도우미 - 서버 상태 대시보드용 카드 빌더.

GPU / 호스트 / 슬롯을 '하나의 카드' 안에 섹션으로 묶고, 순서는
슬롯(작업) → 호스트(시스템) → GPU(연산)로 정렬한다.
- 캡션 폭을 고정해 값이 세로로 가지런히 정렬되게 한다.
- 그래프는 같은 크기이고, 값은 그래프 안 가운데에 적는다.
- 상단 KPI 카드(디코드·프리필·VRAM·SSD)는 큰 숫자만 표시한다.
- 각 섹션 내용은 왼쪽에 붙이고(stretch) 창이 넓어져도 흩어지지 않는다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from .sparkline import Sparkline

COLOR_VRAM = "#7c3aed"
COLOR_GPU_UTIL = "#2563eb"
COLOR_GPU_MEM = "#7c3aed"
COLOR_SLOT_SPEED = "#2563eb"

_GRAPH_CAPACITY = 60
GRAPH_WIDTH = 160        # 모든 그래프를 같은 크기로 맞춘다.
GRAPH_HEIGHT = 46
CAPTION_WIDTH = 76       # '컨텍스트'·'디스크 읽기' 같은 캡션 칸 폭(값 정렬 기준)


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


def _caption(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("cardLabel", "true")
    lab.setFixedWidth(CAPTION_WIDTH)
    return lab


def _value(text: str = "-") -> QLabel:
    lab = QLabel(text)
    lab.setProperty("cardValue", "true")
    return lab


def _kv_row(grid: QGridLayout, row: int, caption: str,
            column: int = 0) -> QLabel:
    """'캡션 | 값' 한 줄을 그리드에 넣고 값 라벨을 돌려준다."""
    grid.addWidget(_caption(caption), row, column)
    value = _value()
    grid.addWidget(value, row, column + 1,
                   alignment=Qt.AlignmentFlag.AlignLeft)
    return value


def _section_header(text: str, hint: str = "",
                    tone: str = "slate") -> tuple[QWidget, QLabel]:
    """섹션 제목 + 옅은 설명 한 줄. 설명 라벨은 갱신용으로 돌려준다."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    title = QLabel(text)
    title.setProperty("sectionTitle", "true")
    title.setProperty("tone", tone)
    lay.addWidget(title)
    hint_label = QLabel(hint)
    hint_label.setProperty("hint", "true")
    lay.addWidget(hint_label)
    lay.addStretch(1)
    return row, hint_label


def _separator() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setProperty("separator", "true")
    return line


def _vseparator() -> QFrame:
    line = QFrame()
    line.setFixedWidth(1)
    line.setProperty("separator", "true")
    return line


def make_metric_card(title: str, tooltip: str, tone: str = "indigo",
                     caption: str = "") -> tuple:
    """상단 KPI 카드: 색상 액센트 + 제목 + 큰 숫자 + 짧은 설명."""
    box = QFrame()
    box.setProperty("kpiCard", "true")
    box.setProperty("tone", tone)
    box.setToolTip(tooltip)
    box.setAccessibleName(title)
    box.setAccessibleDescription(tooltip)
    col = QVBoxLayout(box)
    col.setContentsMargins(12, 8, 12, 8)
    col.setSpacing(2)

    head = QHBoxLayout()
    head.setSpacing(6)
    marker = QLabel("●")
    marker.setProperty("kpiMarker", "true")
    marker.setProperty("tone", tone)
    marker.setAccessibleName("")
    head.addWidget(marker)
    title_label = QLabel(title)
    title_label.setProperty("kpiTitle", "true")
    head.addWidget(title_label)
    head.addStretch(1)
    col.addLayout(head)

    value = QLabel("-")
    value.setProperty("metricValue", "true")
    value.setProperty("kpiValue", "true")
    value.setAlignment(Qt.AlignmentFlag.AlignLeft
                       | Qt.AlignmentFlag.AlignVCenter)
    value.setAccessibleName(title)
    col.addWidget(value)
    if caption:
        caption_label = QLabel(caption)
        caption_label.setProperty("kpiCaption", "true")
        col.addWidget(caption_label)
    return box, value


def make_dashboard_card() -> dict:
    """슬롯·호스트·GPU 섹션을 담는 하나의 카드.

    위쪽은 슬롯(왼쪽) · 호스트(오른쪽) 2단, 아래쪽은 GPU 전폭이다.
    반환 dict의 'slot'/'host'/'gpu' 항목으로 위젯을 갱신한다.
    """
    box = _card("시스템 상태")
    col = QVBoxLayout(box)
    col.setContentsMargins(12, 4, 12, 5)
    col.setSpacing(4)

    # 1) 윗줄: 슬롯 | 호스트
    top = QHBoxLayout()
    top.setSpacing(14)

    slot_widget = QFrame()
    slot_widget.setProperty("sectionPanel", "true")
    slot_widget.setProperty("tone", "blue")
    slot_col = QVBoxLayout(slot_widget)
    slot_col.setContentsMargins(9, 6, 9, 7)
    slot_col.setSpacing(5)
    head, _ = _section_header("슬롯", "지금 처리 중인 작업", "blue")
    slot_col.addWidget(head)
    slot_layout = QVBoxLayout()
    slot_layout.setSpacing(6)
    slot_col.addLayout(slot_layout)
    slot_col.addStretch(1)
    top.addWidget(slot_widget)

    top.addWidget(_vseparator())

    host_widget = QFrame()
    host_widget.setProperty("sectionPanel", "true")
    host_widget.setProperty("tone", "violet")
    host_col = QVBoxLayout(host_widget)
    host_col.setContentsMargins(9, 6, 9, 7)
    host_col.setSpacing(5)
    head, host_hint = _section_header("호스트", "CPU · RAM · 디스크", "violet")
    host_col.addWidget(head)
    host_row = QHBoxLayout()
    host_row.setSpacing(12)
    cpu_graph = _graph("CPU 점유율 추세(%)", COLOR_GPU_UTIL, 100.0)
    ram_graph = _graph("RAM 사용량 추세", COLOR_VRAM, 100.0)
    host_row.addWidget(cpu_graph, alignment=Qt.AlignmentFlag.AlignVCenter)
    host_row.addWidget(ram_graph, alignment=Qt.AlignmentFlag.AlignVCenter)
    host_grid = QGridLayout()
    host_grid.setHorizontalSpacing(8)
    host_grid.setVerticalSpacing(3)
    ram_value = _kv_row(host_grid, 0, "RAM")
    disk_value = _kv_row(host_grid, 1, "디스크 읽기")
    host_grid.setColumnStretch(2, 1)
    host_row.addLayout(host_grid)
    host_row.addStretch(1)
    host_col.addLayout(host_row)
    host_col.addStretch(1)
    top.addWidget(host_widget)
    top.addStretch(1)
    col.addLayout(top)

    col.addWidget(_separator())

    # 2) 아래줄: GPU(여러 장이면 아래로 쌓인다)
    head, _ = _section_header("GPU", "연산 자원", "cyan")
    col.addWidget(head)
    gpu_layout = QVBoxLayout()
    gpu_layout.setSpacing(6)
    col.addLayout(gpu_layout)
    col.addStretch(1)

    host = {"header": host_hint, "ram": ram_value, "disk": disk_value,
            "cpu_graph": cpu_graph, "ram_graph": ram_graph}
    return {"box": box, "slot": slot_layout, "host": host, "gpu": gpu_layout}


def make_gpu_section(name: str) -> dict:
    """GPU 한 장: 왼쪽에 제목·숫자, 오른쪽에 그래프 2개(같은 크기)."""
    widget = QFrame()
    widget.setProperty("nestedCard", "true")
    widget.setProperty("tone", "cyan")
    row = QHBoxLayout(widget)
    row.setContentsMargins(9, 5, 9, 6)
    row.setSpacing(16)

    info = QVBoxLayout()
    info.setSpacing(3)
    head = QHBoxLayout()
    head.setSpacing(8)
    header = QLabel(name)
    header.setProperty("strong", "true")
    head.addWidget(header)
    note = QLabel("-")
    note.setProperty("hint", "true")
    head.addWidget(note)
    head.addStretch(1)
    info.addLayout(head)
    cells = {"note": note}

    grid = QGridLayout()
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(2)
    cells.update({
        "temp": _kv_row(grid, 0, "온도"),
        "power": _kv_row(grid, 0, "전력", column=2),
        "bw": _kv_row(grid, 1, "대역폭"),
        "mem": _kv_row(grid, 1, "메모", column=2),
    })
    grid.setColumnStretch(4, 1)   # 남는 폭은 오른쪽 끝에서 흡수(칸이 벌어지지 않게)
    info.addLayout(grid)
    info.addStretch(1)
    row.addLayout(info)

    cells["util_graph"] = _graph("GPU 점유율 추세(%)", COLOR_GPU_UTIL, 100.0)
    cells["mem_graph"] = _graph("VRAM 점유 추세(%)", COLOR_GPU_MEM, 100.0)
    row.addWidget(cells["util_graph"], alignment=Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(cells["mem_graph"], alignment=Qt.AlignmentFlag.AlignVCenter)
    row.addStretch(1)

    cells["box"] = widget
    cells["header"] = header
    return cells


def make_slot_section() -> dict:
    """슬롯 한 개: 왼쪽에 숫자 3줄, 바로 옆에 생성 속도 그래프."""
    widget = QFrame()
    widget.setProperty("nestedCard", "true")
    widget.setProperty("tone", "blue")
    row = QHBoxLayout(widget)
    row.setContentsMargins(9, 5, 9, 6)
    row.setSpacing(14)

    info = QVBoxLayout()
    info.setSpacing(3)
    header = QLabel("슬롯 -")
    header.setProperty("strong", "true")
    info.addWidget(header)
    grid = QGridLayout()
    grid.setHorizontalSpacing(8)
    grid.setVerticalSpacing(3)
    cells = {}
    for i, (key, caption) in enumerate((
            ("ctx", "컨텍스트"), ("draft", "채택"), ("hit", "VRAM 적중"))):
        cells[key] = _kv_row(grid, i, caption)
    info.addLayout(grid)
    row.addLayout(info)

    cells["graph"] = _graph("슬롯 생성 속도(tok/s) 추세", COLOR_SLOT_SPEED)
    row.addWidget(cells["graph"], alignment=Qt.AlignmentFlag.AlignVCenter)
    row.addStretch(1)

    cells["box"] = widget
    cells["header"] = header
    return cells
