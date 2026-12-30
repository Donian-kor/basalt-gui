"""Basalt 설정 도우미 - 서버 상태 대시보드용 시각 위젯.

표를 기본 화면에서 걷어내고 한눈에 읽히는 슬롯 카드, GPU 중심 하드웨어 보드,
최근 요청 요약 행으로 보여 준다. 자세한 표는 '상세 표 보기'로 펼친다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .formatters import _big, _fmt_gib, _fmt_int, _fmt_num, _fmt_pct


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


def temp_tone(temp) -> str:
    """온도 색 기준: 75도 이상 주의(amber), 85도 이상 경고(red)."""
    value = _num(temp)
    if value is None:
        return "slate"
    if value >= 85:
        return "red"
    if value >= 75:
        return "amber"
    return "slate"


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


def add_card_action(card: QFrame, widget: QWidget) -> None:
    """섹션 카드 제목 줄 오른쪽 끝에 버튼 같은 동작 위젯을 붙인다."""
    layout = card.layout()
    if layout is None or layout.count() == 0:
        return
    head_item = layout.itemAt(0)
    head = head_item.layout() if head_item is not None else None
    if isinstance(head, QHBoxLayout):
        head.addWidget(widget)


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
    """슬롯별 상태를 카드로 보여 주는 가로 묶음(진행바 없이 숫자 중심)."""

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
        """슬롯 목록으로 카드를 다시 그린다(최대 6개 + '외 N개')."""
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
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
        col.setContentsMargins(14, 10, 14, 12)
        col.setSpacing(4)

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

        speed = slot.get("tok_s")
        speed_label = QLabel(
            f"{_fmt_num(speed)} tok/s" if speed is not None else "-")
        speed_label.setProperty("slotSpeed", "true")
        col.addWidget(speed_label)

        used, n_ctx = slot.get("ctx_used"), slot.get("n_ctx")
        pct = _context_pct(slot)
        if pct is None:
            ctx_text = "컨텍스트 -"
        else:
            ctx_text = (f"컨텍스트 {pct:.0f}% · "
                        f"{_big(used)} / {_big(n_ctx)}")
        ctx_label = QLabel(ctx_text)
        ctx_label.setProperty("slotMeta", "true")
        col.addWidget(ctx_label)

        meta_parts = [f"출력 {_fmt_int(slot.get('generated'))} 토큰"]
        hit = _fmt_pct((slot.get("hit") or {}).get("vram"))
        if hit != "-":
            meta_parts.append(f"VRAM 적중 {hit}")
        meta = QLabel(" · ".join(meta_parts))
        meta.setProperty("slotMeta", "true")
        col.addWidget(meta)

        accepted, offered = slot.get("drafts_accepted"), slot.get("drafts_offered")
        draft_pct = ""
        try:
            if offered:
                draft_pct = f" ({int(float(accepted or 0) / float(offered) * 100)}%)"
        except (TypeError, ValueError, ZeroDivisionError):
            draft_pct = ""
        tile.setToolTip(
            f"슬롯 {_fmt_int(slot.get('id'))} · {state_ko}\n"
            f"컨텍스트: {_fmt_int(used)} / {_fmt_int(n_ctx)} 토큰\n"
            f"출력 토큰: {_fmt_int(slot.get('generated'))}\n"
            f"현재 속도: {_fmt_num(speed)} tok/s\n"
            f"MTP 수락/제안: {_fmt_int(accepted)}/{_fmt_int(offered)}{draft_pct}\n"
            f"전문가 VRAM 적중: {hit}")
        return tile


class HardwareBoard(QWidget):
    """GPU를 큰 카드로, CPU·RAM·디스크를 옆 칸에 두는 하드웨어 보드.

    GPU가 한 장이면 그 카드가 왼쪽을 크게 차지해 사용률·VRAM·온도를 바로 읽는다.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(12)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self.setVisible(False)

    def _clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def update_hardware(self, hw: dict, hw_static: dict) -> None:
        """하드웨어 상태로 GPU 카드와 CPU·RAM·디스크 타일을 다시 그린다."""
        self._clear()
        hw = hw if isinstance(hw, dict) else {}
        hw_static = hw_static if isinstance(hw_static, dict) else {}
        names = {}
        for g in hw_static.get("gpus") or []:
            if isinstance(g, dict):
                names[g.get("index")] = g.get("name")
        gpus = [g for g in (hw.get("gpus") or []) if isinstance(g, dict)]
        if gpus:
            for gpu in gpus:
                idx = gpu.get("index")
                self._layout.addWidget(
                    self._make_gpu_card(gpu, names.get(idx)), 2)
        else:
            self._layout.addWidget(self._make_empty_gpu_card(), 2)
        side = QWidget()
        side_col = QVBoxLayout(side)
        side_col.setContentsMargins(0, 0, 0, 0)
        side_col.setSpacing(10)
        side_col.addWidget(self._make_cpu_card(hw, hw_static))
        side_col.addWidget(self._make_ram_card(hw))
        side_col.addWidget(self._make_disk_card(hw))
        self._layout.addWidget(side, 1)
        self.setVisible(True)

    def _make_empty_gpu_card(self) -> QFrame:
        card = QFrame()
        card.setProperty("hwTile", "true")
        col = QVBoxLayout(card)
        col.setContentsMargins(16, 12, 16, 14)
        col.setSpacing(6)
        title = QLabel("GPU")
        title.setProperty("hwTitle", "true")
        col.addWidget(title)
        value = QLabel("GPU 정보 없음")
        value.setProperty("hwMeta", "true")
        col.addWidget(value)
        col.addStretch(1)
        return card

    def _make_gpu_card(self, gpu: dict, name) -> QFrame:
        idx = gpu.get("index")
        util = _num(gpu.get("util"))
        temp = _num(gpu.get("temp"))
        card = QFrame()
        card.setProperty("hwTile", "true")
        col = QVBoxLayout(card)
        col.setContentsMargins(16, 12, 16, 14)
        col.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel(f"GPU {_fmt_int(idx)} · {name or '-'}")
        title.setProperty("hwTitle", "true")
        head.addWidget(title)
        head.addStretch(1)
        if temp is not None:
            badge = QLabel(f"{temp:.0f}°C")
            badge.setProperty("hwBadge", "true")
            badge.setProperty("tone", temp_tone(temp))
            badge.setToolTip("GPU 온도(75°C 이상 주의, 85°C 이상 경고)")
            head.addWidget(badge)
        col.addLayout(head)

        # 사용률: 큰 숫자 하나가 이 카드의 주인공이다.
        util_row = QHBoxLayout()
        util_row.setSpacing(6)
        util_value = QLabel(f"{util:.0f}%" if util is not None else "-")
        util_value.setProperty("hwBig", "true")
        util_row.addWidget(util_value)
        util_cap = QLabel("사용률")
        util_cap.setProperty("hwUnit", "true")
        util_cap.setAlignment(Qt.AlignmentFlag.AlignBottom)
        util_row.addWidget(util_cap)
        util_row.addStretch(1)
        col.addLayout(util_row)

        # VRAM: 사용량/전체와 비율 바.
        used, total = gpu.get("mem_used"), gpu.get("mem_total")
        pct = None
        if _num(used) is not None and _num(total):
            pct = max(0.0, min(100.0, float(used) / float(total) * 100.0))
        vram_row = QHBoxLayout()
        vram_row.setSpacing(8)
        vram_label = QLabel(f"VRAM {_fmt_gib(used)} / {_fmt_gib(total)} GiB")
        vram_label.setProperty("hwMeta", "true")
        vram_row.addWidget(vram_label)
        vram_row.addStretch(1)
        if pct is not None:
            vram_pct = QLabel(f"{pct:.0f}%")
            vram_pct.setProperty("hwMetaStrong", "true")
            vram_row.addWidget(vram_pct)
        col.addLayout(vram_row)
        bar = make_meter("primary", 7)
        set_meter(bar, pct)
        col.addWidget(bar)

        # 온도·전력·SM 클럭·PCIe는 2x2 작은 통계로 정렬한다.
        stats = QGridLayout()
        stats.setHorizontalSpacing(16)
        stats.setVerticalSpacing(4)
        power = _num(gpu.get("power"))
        limit = _num(gpu.get("power_limit"))
        if power is not None:
            power_text = (f"{_fmt_num(power)} / {_fmt_num(limit)} W"
                          if limit else f"{_fmt_num(power)} W")
        else:
            power_text = "-"
        pairs = [
            ("온도", f"{_fmt_num(temp)}°C" if temp is not None else "-"),
            ("전력", power_text),
            ("SM 클럭", f"{_fmt_int(gpu.get('sm_clock'))} MHz"),
            ("PCIe", f"↓{_fmt_num(gpu.get('pcie_rx_mb'))} "
                     f"↑{_fmt_num(gpu.get('pcie_tx_mb'))} MB/s"),
        ]
        throttle = gpu.get("throttle")
        for i, (key, value) in enumerate(pairs):
            r, c = divmod(i, 2)
            cell = QHBoxLayout()
            cell.setSpacing(6)
            key_label = QLabel(key)
            key_label.setProperty("hwStatKey", "true")
            cell.addWidget(key_label)
            value_text = value
            if key == "온도" and throttle:
                value_text += f" · 스로틀 {throttle}"
            value_label = QLabel(value_text)
            value_label.setProperty("hwStatValue", "true")
            cell.addWidget(value_label)
            cell.addStretch(1)
            stats.addLayout(cell, r, c)
        col.addLayout(stats)

        parts = gpu.get("vram_parts") or {}
        if parts:
            breakdown = QLabel(
                f"VRAM 구성 · 전문가 {_fmt_gib(parts.get('experts'))}"
                f" / KV {_fmt_gib(parts.get('kv'))}"
                f" / 기타 {_fmt_gib(parts.get('other'))} GiB")
            breakdown.setProperty("hwMeta", "true")
            col.addWidget(breakdown)

        card.setToolTip(
            f"GPU {_fmt_int(idx)} · {name or '-'}\n"
            f"사용률: {util_value.text()}\n"
            f"VRAM: {_fmt_gib(used)} / {_fmt_gib(total)} GiB\n"
            f"온도: {_fmt_num(temp)}°C · 전력: {power_text}\n"
            f"대역폭: ↓{_fmt_num(gpu.get('pcie_rx_mb'))} "
            f"↑{_fmt_num(gpu.get('pcie_tx_mb'))} MB/s")
        return card

    def _make_cpu_card(self, hw: dict, hw_static: dict) -> QFrame:
        cpu = _num(hw.get("cpu"))
        value = f"{cpu:.0f}%" if cpu is not None else "-"
        detail_parts = []
        if hw_static.get("cpu_name"):
            detail_parts.append(str(hw_static.get("cpu_name")))
        cores, threads = hw_static.get("cores"), hw_static.get("threads")
        if cores or threads:
            detail_parts.append(
                f"{_fmt_int(cores)}코어/{_fmt_int(threads)}스레드")
        return self._make_stat_tile("CPU", value, cpu,
                                    " · ".join(detail_parts))

    def _make_ram_card(self, hw: dict) -> QFrame:
        used, total = hw.get("ram_used"), hw.get("ram_total")
        pct = None
        if _num(used) is not None and _num(total):
            pct = max(0.0, min(100.0, float(used) / float(total) * 100.0))
        value = f"{_fmt_gib(used)} / {_fmt_gib(total)} GiB"
        detail = f"{pct:.0f}% 사용" if pct is not None else ""
        return self._make_stat_tile("RAM", value, pct, detail)

    def _make_disk_card(self, hw: dict) -> QFrame:
        read = _num(hw.get("disk_read_mb"))
        value = f"{_fmt_num(read)} MB/s" if read is not None else "-"
        return self._make_stat_tile("디스크", value, None, "읽기 속도")

    def _make_stat_tile(self, title_text: str, value_text: str,
                        pct, detail: str) -> QFrame:
        tile = QFrame()
        tile.setProperty("statTile", "true")
        col = QVBoxLayout(tile)
        col.setContentsMargins(12, 8, 12, 10)
        col.setSpacing(4)
        title = QLabel(title_text)
        title.setProperty("statTitle", "true")
        col.addWidget(title)
        value = QLabel(value_text)
        value.setProperty("statValue", "true")
        col.addWidget(value)
        if pct is not None:
            bar = make_meter("primary", 6)
            set_meter(bar, pct)
            col.addWidget(bar)
        if detail:
            detail_label = QLabel(detail)
            detail_label.setProperty("hwMeta", "true")
            detail_label.setToolTip(detail)
            col.addWidget(detail_label)
        return tile


class RequestList(QWidget):
    """최근 요청을 카드 대신 한 줄씩 요약해 보여 주는 목록(최신 5건)."""

    MAX_ROWS = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self.setVisible(False)

    def _clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def update_requests(self, requests: list) -> None:
        """최근 요청으로 요약 행을 다시 그린다(최신 5건 + 빈 상태 안내)."""
        self._clear()
        rows = [r for r in requests if isinstance(r, dict)][:self.MAX_ROWS]
        if not rows:
            empty = QLabel("아직 요청 기록이 없습니다.")
            empty.setProperty("cardHint", "true")
            self._layout.addWidget(empty)
            self.setVisible(True)
            return
        for r in rows:
            self._layout.addWidget(self._make_row(r))
        self.setVisible(True)

    def _make_row(self, r: dict) -> QFrame:
        row_frame = QFrame()
        row_frame.setProperty("reqRow", "true")
        row = QHBoxLayout(row_frame)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(1)
        rid = QLabel(f"요청 #{r.get('id') if r.get('id') is not None else '-'}")
        rid.setProperty("reqId", "true")
        left.addWidget(rid)
        path = QLabel(str(r.get("path") or "-"))
        path.setProperty("reqPath", "true")
        left.addWidget(path)
        row.addLayout(left)

        mid = QVBoxLayout()
        mid.setSpacing(1)
        duration = r.get("duration_s")
        speed = r.get("decode_tok_s")
        primary_parts = []
        if duration is not None:
            primary_parts.append(f"{_fmt_num(duration)}초")
        if speed is not None:
            primary_parts.append(f"{_fmt_num(speed)} tok/s")
        if not primary_parts:
            primary_parts.append("소요 시간 -")
        primary = QLabel(" · ".join(primary_parts))
        primary.setProperty("reqPrimary", "true")
        mid.addWidget(primary)
        meta_parts = [
            f"프롬프트 {_fmt_int(r.get('prompt_tokens'))} → "
            f"출력 {_fmt_int(r.get('output_tokens'))}",
        ]
        if r.get("ttft_s") is not None:
            meta_parts.append(f"첫토큰 {_fmt_num(r.get('ttft_s'))}초")
        if r.get("reused") is not None:
            meta_parts.append(f"재사용 {_fmt_int(r.get('reused'))}")
        meta = QLabel(" · ".join(meta_parts))
        meta.setProperty("reqMeta", "true")
        mid.addWidget(meta)
        row.addLayout(mid, 1)

        row_frame.setToolTip(
            f"id: {r.get('id')} · 엔드포인트: {r.get('path')}\n"
            f"슬롯: {_fmt_int(r.get('slot'))}\n"
            f"소요: {primary.text()}\n"
            f"프롬프트/출력: {_fmt_int(r.get('prompt_tokens'))} / "
            f"{_fmt_int(r.get('output_tokens'))} 토큰\n"
            f"첫토큰(TTFT): {_fmt_num(r.get('ttft_s'))}초\n"
            f"전문가 VRAM 적중: {_fmt_pct(r.get('hit_rate'))}\n"
            f"MTP 수락/제안: {_fmt_int(r.get('drafts_accepted'))}/"
            f"{_fmt_int(r.get('drafts_offered'))}")
        return row_frame
