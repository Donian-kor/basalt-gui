"""Basalt 설정 도우미 - 작은 위젯 만들기 도우미."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGroupBox,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyle,
    QVBoxLayout,
)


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
