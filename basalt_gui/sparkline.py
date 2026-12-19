"""Basalt 설정 도우미 - 미니 선그래프(스파크라인).

서버 상태 대시보드에서 사용량 추세를 보여주는 작은 그래프.
- Series: 순수 파이썬 고정 길이 시계열 버퍼(테스트 가능).
- Sparkline: QPainter로 선+면+마지막 점을 그리는 위젯(추가 패키지 불필요).
"""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QStyleOption, QWidget, QStyle


class Series:
    """고정 길수 시계열 버퍼(최신값이 오른쪽)."""

    def __init__(self, capacity: int = 60):
        self.capacity = max(2, int(capacity))
        self._values: deque = deque(maxlen=self.capacity)

    def push(self, value) -> None:
        """숫자만 넣는다(값이 없으면 무시해 빈 틈을 만들지 않는다)."""
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return
        self._values.append(float(value))

    def values(self) -> list[float]:
        return list(self._values)

    def last(self) -> float | None:
        return self._values[-1] if self._values else None

    def clear(self) -> None:
        self._values.clear()

    def __len__(self) -> int:
        return len(self._values)


def _scale(values: list[float], fixed_max: float | None) -> tuple[float, float]:
    """값 목록의 (최소, 최대) 눈금. 고정 상한이 있으면 0부터 그린다."""
    if fixed_max is not None:
        top = float(fixed_max)
        return 0.0, top if top > 0 else 1.0
    if not values:
        return 0.0, 1.0
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        # 잡음만 있는 편평한 구간은 0~1로 눌러 과장하지 않는다.
        return max(0.0, lo - 0.5), lo + 0.5
    return lo, hi


class Sparkline(QWidget):
    """최근 값을 선으로 이어 그리는 작은 그래프."""

    def __init__(self, capacity: int = 60, fixed_max: float | None = None,
                 color: str = "#2563eb", label: str = "", parent=None):
        super().__init__(parent)
        self.series = Series(capacity)
        self._fixed_max = fixed_max
        self._color = QColor(color)
        self._label = str(label or "")
        self.setMinimumHeight(34)
        self.setMinimumWidth(60)
        self.setProperty("sparkline", "true")
        # QSS 배경/테두리를 받으려면 직접 그리는 위젯에도 이 속성이 필요하다.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setToolTip(f"{self._label} 추세(오른쪽이 최신)" if self._label
                        else "최근 값의 변화 추세(오른쪽이 최신)")

    def set_label(self, text: str):
        """그래프 왼쪽 위에 표시할 역할 이름."""
        self._label = str(text or "")
        self.update()

    @property
    def color(self) -> QColor:
        return self._color

    @color.setter
    def color(self, value: str | QColor):
        self._color = QColor(value)
        self.update()

    def push(self, value) -> None:
        self.series.push(value)
        self.update()

    def clear(self) -> None:
        self.series.clear()
        self.update()

    def paintEvent(self, event):
        values = self.series.values()
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter = QPainter(self)
        try:
            self._paint(painter, values, rect)
        finally:
            painter.end()

    def _paint(self, painter, values, rect):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # 직접 그리는 위젯이라 QSS 배경/테두리는 수동으로 먼저 그린다.
        opt = QStyleOption()
        opt.initFrom(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget,
                                   opt, painter, self)
        if len(values) < 2 or rect.width() <= 0 or rect.height() <= 0:
            # 데이터가 충분하지 않으면 안내 점선만 얇게 남긴다.
            pen = QPen(QColor("#c9d1dc"), 1, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            mid = rect.center().y()
            painter.drawLine(QPointF(rect.left(), mid), QPointF(rect.right(), mid))
            self._draw_label(painter, rect)
            return
        # 옅은 기준선 두 개: 수치 변화를 읽되 그래프가 카드보다 튀지 않게 한다.
        grid_pen = QPen(QColor("#E2E8F0"), 1, Qt.PenStyle.DotLine)
        painter.setPen(grid_pen)
        for ratio in (1 / 3, 2 / 3):
            y = rect.top() + rect.height() * ratio
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        lo, hi = _scale(values, self._fixed_max)
        step = rect.width() / (len(values) - 1)
        points = [
            QPointF(rect.left() + i * step,
                    rect.bottom() - (v - lo) / (hi - lo) * rect.height())
            for i, v in enumerate(values)
        ]
        # 면적(선 아래를 옅게 칠한다)
        fill = QPolygonF([QPointF(points[0].x(), rect.bottom())] + points
                         + [QPointF(points[-1].x(), rect.bottom())])
        area_top = QColor(self._color)
        area_top.setAlpha(51)   # 위쪽 20%
        area_bottom = QColor(self._color)
        area_bottom.setAlpha(0)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        gradient.setColorAt(0, area_top)
        gradient.setColorAt(1, area_bottom)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawPolygon(fill)
        # 선
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(self._color, 2.25)
        painter.setPen(pen)
        painter.drawPolyline(QPolygonF(points))
        # 마지막 값 점
        last = points[-1]
        painter.setBrush(self._color)
        painter.drawEllipse(QRectF(last.x() - 2.2, last.y() - 2.2, 4.4, 4.4))
        self._draw_label(painter, rect)

    def _draw_label(self, painter, rect: QRectF):
        """그래프 안쪽 왼쪽 위에 '점유'·'VRAM'처럼 역할 단어를 적는다."""
        if not self._label:
            return
        font = painter.font()
        font.setPointSize(10)
        font.setBold(True)
        painter.setFont(font)
        # 띠 폭을 글자 길이에 맞춰 가운데에 두면 넓은 그래프에서도 과하지 않다.
        text_w = painter.fontMetrics().horizontalAdvance(self._label)
        band_w = min(max(0.0, rect.width() - 4), text_w + 14)
        band = QRectF(rect.center().x() - band_w / 2, rect.top() + 1,
                      band_w, 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(248, 250, 252, 235))
        painter.drawRoundedRect(band, 4, 4)
        painter.setPen(QColor("#0F172A"))
        painter.drawText(band, Qt.AlignmentFlag.AlignHCenter
                         | Qt.AlignmentFlag.AlignVCenter, self._label)