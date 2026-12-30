"""Basalt 설정 도우미 - 서버 상태 대시보드용 시각 위젯.

좋은 대시보드 디자인의 기본 원칙(계층·단순성·일관성·근접성·정렬·여백·색상·
숫자 형식·레이블)에 맞춰, 표 대신 한눈에 읽히는 카드·게이지·슬롯 타일을 만든다.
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
    QWidget,
)

from .formatters import _big, _fmt_int, _fmt_num


def repolish(widget: QWidget, prop: str, value) -> None:
    """동적 속성(색상 톤 등)이 바뀔 때만 스타일을 다시 입힌다."""
    if widget.property(prop) == value:
        return
    widget.setProperty(prop, value)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def _num(value) -> float | None:
    """불리언을 뺀 숫자만 float로(아니면 None)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def usage_tone(pct) -> str:
    """사용률 색 기준: 80% 이상 주의(amber), 90% 이상 경고(red)."""
    value = _num(pct)
    if value is None:
        return "primary"
    if value >= 90:
        return "red"
    if value >= 80:
        return "amber"
    return "primary"


def queue_tone(depth) -> str:
    """대기열 깊이 색 기준: 1개 이상 주의(amber), 5개 이상 경고(red)."""
    value = _num(depth)
    if value is None or value <= 0:
        return "neutral"
    if value >= 5:
        return "red"
    return "amber"


def make_section_card(title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout, QLabel]:
    """제목 + 짧은 힌트 + 내용 영역을 가진 흰 섹션 카드 한 장."""
    card = QFrame()
    card.setProperty("dashCard", "true")
    card.setAccessibleName(title)
    col = QVBoxLayout(card)
    col.setContentsMargins(16, 12, 16, 14)
    col.setSpacing(10)
    head = QHBoxLayout()
    head.setSpacing(8)
    title_label = QLabel(title)
    title_label.setProperty("cardTitle", "true")
    head.addWidget(title_label)
    hint_label = QLabel(hint)
    hint_label.setProperty("cardHint", "true")
    head.addWidget(hint_label)
    head.addStretch(1)
    col.addLayout(head)
    return card, col, hint_label


def make_meter(tone: str = "primary", height: int = 6) -> QProgressBar:
    """0~100 사용률 게이지. 톤에 따라 색이 달라진다."""
    bar = QProgressBar()
    bar.setRange(0, 100)
    bar.setValue(0)
    bar.setTextVisible(False)
    bar.setFixedHeight(height)
    bar.setProperty("tone", tone)
    bar.setAccessibleName("사용률")
    return bar


def set_meter(bar: QProgressBar | None, pct, tone: str | None = None) -> None:
    """게이지 값과 색 톤을 함께 갱신한다(값이 없으면 0)."""
    if bar is None:
        return
    value = _num(pct)
    clamped = 0 if value is None else max(0, min(100, int(round(value))))
    bar.setValue(clamped)
    if tone is not None:
        repolish(bar, "tone", tone)
    elif value is not None:
        repolish(bar, "tone", usage_tone(value))


def _slot_state_tone(state_ko: str) -> str:
    """슬롯 상태를 색 톤으로 분류한다(뜻이 같은 상태는 같은 색)."""
    if state_ko == "생성 중":
        return "green"
    if state_ko == "읽는 중":
        return "amber"
    if state_ko == "로딩":
        return "blue"
    if state_ko == "선점됨":
        return "orange"
    if state_ko == "절전":
        return "violet"
    return "slate"


def _context_pct(slot: dict) -> float | None:
    used = _num(slot.get("ctx_used"))
    n_ctx = _num(slot.get("n_ctx"))
    if used is None or not n_ctx or n_ctx <= 0:
        return None
    return max(0.0, min(100.0, used / n_ctx * 100.0))


class SlotTiles(QWidget):
    """슬롯별 상태를 한 장씩 카드로 보여 주는 가로 타일 묶음.

    표를 읽지 않아도 어떤 슬롯이 바쁘고 컨텍스트가 얼마나 찼는지 바로 보인다.
    자세한 값은 아래 상세 표와 툴팁에 남긴다.
    """

    MAX_TILES = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self.setVisible(False)

    def update_slots(self, slots: list, state_ko_map: dict) -> None:
        """슬롯 목록으로 타일을 다시 그린다(최대 6개 + '외 N개')."""
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        rows = [s for s in slots if isinstance(s, dict)]
        if not rows:
            self.setVisible(False)
            return
        for slot in rows[:self.MAX_TILES]:
            self._layout.addWidget(self._make_tile(slot, state_ko_map), 1)
        extra = len(rows) - self.MAX_TILES
        if extra > 0:
            more = QLabel(f"외 {extra}개")
            more.setProperty("cardHint", "true")
            self._layout.addWidget(more)
        self.setVisible(True)

    def _make_tile(self, slot: dict, state_ko_map: dict) -> QFrame:
        state_raw = str(slot.get("state") or "-")
        state_ko = state_ko_map.get(state_raw.strip().lower(), state_raw)
        tone = _slot_state_tone(state_ko)
        tile = QFrame()
        tile.setProperty("slotTile", "true")
        tile.setAccessibleName(f"슬롯 {_fmt_int(slot.get('id'))} {state_ko}")
        col = QVBoxLayout(tile)
        col.setContentsMargins(12, 8, 12, 10)
        col.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(6)
        name = QLabel(f"슬롯 {_fmt_int(slot.get('id'))}")
        name.setProperty("slotName", "true")
        head.addWidget(name)
        head.addStretch(1)
        badge = QLabel(state_ko)
        badge.setProperty("slotState", "true")
        badge.setProperty("tone", tone)
        head.addWidget(badge)
        col.addLayout(head)

        pct = _context_pct(slot)
        bar = make_meter(usage_tone(pct) if pct is not None else "muted", 6)
        set_meter(bar, pct, usage_tone(pct) if pct is not None else "muted")
        col.addWidget(bar)

        used, n_ctx = slot.get("ctx_used"), slot.get("n_ctx")
        if pct is None:
            ctx_text = "컨텍스트 -"
        else:
            ctx_text = (f"컨텍스트 {pct:.0f}% · "
                        f"{_big(used)}/{_big(n_ctx)}")
        ctx_label = QLabel(ctx_text)
        ctx_label.setProperty("slotMeta", "true")
        col.addWidget(ctx_label)

        speed = slot.get("tok_s")
        foot = QLabel(
            f"{_fmt_num(speed)} tok/s" if speed is not None else "-")
        foot.setProperty("slotValue", "true")
        col.addWidget(foot)

        tile.setToolTip(
            f"슬롯 {_fmt_int(slot.get('id'))} · {state_ko}\n"
            f"컨텍스트: {_fmt_int(used)} / {_fmt_int(n_ctx)} 토큰\n"
            f"출력 토큰: {_fmt_int(slot.get('generated'))}\n"
            f"현재 속도: {_fmt_num(speed)} tok/s")
        return tile
