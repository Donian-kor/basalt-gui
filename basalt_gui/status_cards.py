"""Basalt 설정 도우미 - 서버 상태 대시보드용 KPI 카드 빌더.

상단 핵심 지표(디코드·프리필·VRAM·SSD 등)를 '색상 액센트 + 제목 + 큰 숫자'
카드 한 장씩 만든다. 선택적으로 미니 스파크라인이나 진행 바를 넣을 수 있다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
)

from .sparkline import Sparkline

_GRAPH_CAPACITY = 60


def make_metric_card(title: str, tooltip: str, tone: str = "indigo",
                     caption: str = "", spark_color: str | None = None,
                     progress: bool = False) -> tuple:
    """상단 KPI 카드: 색상 액센트 + 제목 + 큰 숫자 + 짧은 설명.

    spark_color가 있으면 숫자 아래에 미니 스파크라인을 넣고,
    progress면 숫자 아래에 진행 바를 넣는다. (box, value, sparkline, bar) 반환.
    """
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
    spark = None
    if spark_color:
        spark = Sparkline(capacity=_GRAPH_CAPACITY, color=spark_color)
        spark.setFixedHeight(30)
        spark.setSizePolicy(QSizePolicy.Policy.Expanding,
                            QSizePolicy.Policy.Fixed)
        spark.setToolTip(tooltip)
        col.addWidget(spark)
    bar = None
    if progress:
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        col.addWidget(bar)
    if caption:
        caption_label = QLabel(caption)
        caption_label.setProperty("kpiCaption", "true")
        caption_label.setObjectName("kpiCaption")
        col.addWidget(caption_label)
    return box, value, spark, bar
