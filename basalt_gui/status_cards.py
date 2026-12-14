"""Basalt 설정 도우미 - 서버 상태 대시보드용 카드 빌더.

지표·GPU·슬롯을 '카드 + 미니 그래프' 형태로 만든다. 위젯 조립만 담당하며
데이터 채우기는 status_panel의 렌더 함수가 한다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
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
    """속성이 붙은 카드 뼈대."""
    box = QGroupBox(title)
    box.setProperty("card", "true")
    if tooltip:
        box.setToolTip(tooltip)
    return box


def _stat_label(text: str, tooltip: str = "", strong: bool = False) -> QLabel:
    label = QLabel(text)
    label.setProperty("strong" if strong else "hint", "true")
    if tooltip:
        label.setToolTip(tooltip)
    return label


def make_metric_graph_card(title: str, tooltip: str, graph_tooltip: str,
                           fixed_max: float | None = None,
                           color: str = COLOR_DECODE) -> tuple:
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
    graph = Sparkline(capacity=_GRAPH_CAPACITY, fixed_max=fixed_max, color=color)
    graph.setToolTip(graph_tooltip)
    col.addWidget(graph)
    return box, value, graph


def make_hero_graph_card(title: str, tooltip: str, graph_tooltip: str,
                         fixed_max: float | None = None,
                         color: str = COLOR_DECODE) -> tuple:
    """큰 숫자(히어로) + 그래프가 나란한 가로 카드. (카드, 값 라벨, 그래프)."""
    box = _card(title, tooltip)
    row = QHBoxLayout(box)
    row.setContentsMargins(10, 6, 10, 8)
    value = QLabel("-")
    value.setProperty("heroValue", "true")
    value.setAlignment(Qt.AlignmentFlag.AlignCenter)
    value.setAccessibleName(title)
    row.addWidget(value)
    graph = Sparkline(capacity=_GRAPH_CAPACITY, fixed_max=fixed_max, color=color)
    graph.setToolTip(graph_tooltip)
    row.addWidget(graph, 1)
    return box, value, graph


def make_gpu_card(name: str) -> dict:
    """GPU 한 장 카드. 반환 dict의 키로 값을 갱신한다.

    숫자 4개(점유/온도/전력/메모리) + 추세 그래프 2개(점유율, VRAM)만 둬서
    한 화면에서 여러 카드를 나란히 봐도 복잡하지 않게 한다.
    """
    box = _card(name)
    grid = QGridLayout(box)
    grid.setContentsMargins(8, 6, 8, 8)
    grid.setSpacing(4)

    header = QLabel(name)
    header.setProperty("strong", "true")
    header.setWordWrap(True)
    grid.addWidget(header, 0, 0, 1, 2)

    stats = {}
    for row, (key, label) in enumerate((
            ("util", "점유"), ("temp", "온도"),
            ("power", "전력"), ("mem", "메모리")), 1):
        caption = _stat_label(label)
        grid.addWidget(caption, row, 0)
        value = _stat_label("-", strong=True)
        value.setAlignment(Qt.AlignmentFlag.AlignRight)
        grid.addWidget(value, row, 1)
        stats[key] = value

    bw = _stat_label("-")
    grid.addWidget(bw, 5, 0, 1, 2)
    note = _stat_label("-")
    note.setWordWrap(True)
    grid.addWidget(note, 6, 0, 1, 2)

    graphs = {}
    for col, (key, tip, color, fixed_max) in enumerate((
            ("util_graph", "GPU 점유율 추세(%)", COLOR_GPU_UTIL, 100.0),
            ("mem_graph", "VRAM 점유 추세(%)", COLOR_GPU_MEM, 100.0))):
        graph = Sparkline(capacity=_GRAPH_CAPACITY, fixed_max=fixed_max, color=color)
        graph.setToolTip(tip)
        graphs[key] = graph
        grid.addWidget(graph, 7, col)

    return {"box": box, "header": header, "bw": bw, "note": note, **stats, **graphs}


def make_host_card() -> dict:
    """CPU/RAM/디스크를 묶은 호스트 카드(숫자 + 그래프 2개)."""
    box = _card("호스트 (CPU · RAM · 디스크)")
    grid = QGridLayout(box)
    grid.setContentsMargins(8, 6, 8, 8)
    grid.setSpacing(4)
    header = QLabel("호스트 정보 대기 중…")
    header.setProperty("strong", "true")
    header.setWordWrap(True)
    grid.addWidget(header, 0, 0, 1, 2)

    cells = {}
    for row, (key, caption) in enumerate((
            ("cpu", "CPU"), ("ram", "RAM"), ("disk", "디스크 읽기")), 1):
        cap = _stat_label(caption)
        grid.addWidget(cap, row, 0)
        value = _stat_label("-", strong=True)
        value.setAlignment(Qt.AlignmentFlag.AlignRight)
        grid.addWidget(value, row, 1)
        cells[key] = value

    cpu_graph = Sparkline(capacity=_GRAPH_CAPACITY, fixed_max=100.0,
                          color=COLOR_GPU_UTIL)
    cpu_graph.setToolTip("CPU 점유율 추세(%)")
    ram_graph = Sparkline(capacity=_GRAPH_CAPACITY, color=COLOR_VRAM)
    ram_graph.setToolTip("RAM 사용량 추세")
    cells["cpu_graph"] = cpu_graph
    cells["ram_graph"] = ram_graph
    grid.addWidget(cpu_graph, 4, 0)
    grid.addWidget(ram_graph, 4, 1)

    cells["box"] = box
    cells["header"] = header
    return cells


def make_slot_card() -> dict:
    """슬롯 한 개 카드(동적으로 슬롯 수만큼 만든다)."""
    box = _card("슬롯")
    grid = QGridLayout(box)
    grid.setContentsMargins(8, 6, 8, 8)
    grid.setSpacing(4)

    header = QLabel("슬롯 -")
    header.setProperty("strong", "true")
    grid.addWidget(header, 0, 0, 1, 3)

    cells = {}
    for row, (key, caption) in enumerate((
            ("state", "상태"), ("ctx", "컨텍스트"),
            ("speed", "tok/s"), ("draft", "채택"), ("hit", "VRAM 적중")), 1):
        cap = _stat_label(caption)
        grid.addWidget(cap, row, 0)
        value = _stat_label("-", strong=True)
        value.setAlignment(Qt.AlignmentFlag.AlignRight)
        grid.addWidget(value, row, 1)
        cells[key] = value

    graph = Sparkline(capacity=_GRAPH_CAPACITY, color=COLOR_SLOT_SPEED)
    graph.setToolTip("슬롯 생성 속도(tok/s) 추세")
    cells["graph"] = graph
    grid.addWidget(graph, 1, 2, 5, 1)

    cells["box"] = box
    cells["header"] = header
    return cells


def make_request_group() -> tuple[QGroupBox, QLabel]:
    """요청 기록 그룹 뼈대(표는 status_panel에서 직접 채운다)."""
    box = _card("요청 기록 (최근 20건)")
    col = QVBoxLayout(box)
    col.setContentsMargins(8, 6, 8, 8)
    return box, col