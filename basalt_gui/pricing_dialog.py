"""Basalt 설정 도우미 - 가격 및 누계 대화상자(웹 UI와 동일 기능).

MainWindow에 믹스인으로 섞인다. 서버 상태(self._last_state, self.ctrl 등)는
MainWindow가 들고 있으며, 이 모듈의 메서드는 self를 통해 접근한다.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .formatters import _big, _dur_ms, _fmt_int, _price_str, _short, _usd

# Qwen4-35B-A3B 공식 API 가격(알리바바 클라우드 Model Studio, 국제=싱가포르, USD/1M 토큰).
# 출처: https://www.alibabacloud.com/help/en/model-studio/qwen4-35b-a3b (2026-12 기준)
# 캐시 쓰기는 비워 둔다: 암시적 캐시는 쓰기 할증이 없어 입력 가격($0.06)이 적용된다.
# 명시적 캐시 생성은 5분 $0.075 / 1시간 $0.12, 명시적 캐시 히트는 $0.003.
#
# 가격 프리셋: 유명 상용 API 공식 단가(USD/1M 토큰, 2026-12 각 제공사 공식 가격 문서 확인).
#   - OpenAI: developers.openai.com/api/docs/pricing — 272K 토큰 이하 Short 요금.
#     암시적 캐시 쓰기에는 요금이 없어 캐시 쓰기를 비워 입력 가격을 적용한다.
#   - Anthropic: platform.claude.com/docs/en/about-claude/pricing — 캐시 쓰기에 5분 쓰기
#     요금(입력의 1.25배)을 넣는다(1시간 쓰기는 2배). 캐시 히트는 입력의 0.05배.
#   - Google: ai.google.dev/gemini-api/docs/pricing — 암시적 캐시만 지원해 쓰기 요금 없음.
#     Gemini 4 Argon은 2026-12-01부터, Gemini 3.8 Flash는 2026-12-31까지의 가격.
PRICE_PRESETS = [
    {
        "label": "Qwen4-35B-A3B (기본값)",
        "cost_input_per_million": 0.06,
        "cost_output_per_million": 0.36,
        "cost_cache_write_per_million": None,
        "cost_cache_hit_per_million": 0.003,
    },
    {
        "label": "GPT-6.2 Sol · OpenAI",
        "cost_input_per_million": 2.00,
        "cost_output_per_million": 10.00,
        "cost_cache_write_per_million": None,
        "cost_cache_hit_per_million": 0.10,
    },
    {
        "label": "GPT-6.3 Astra · OpenAI",
        "cost_input_per_million": 8.00,
        "cost_output_per_million": 40.00,
        "cost_cache_write_per_million": None,
        "cost_cache_hit_per_million": 0.40,
    },
    {
        "label": "Claude Sonnet 5.6 · Anthropic",
        "cost_input_per_million": 2.00,
        "cost_output_per_million": 10.00,
        "cost_cache_write_per_million": 2.50,
        "cost_cache_hit_per_million": 0.10,
    },
    {
        "label": "Claude Opus 5.6 · Anthropic",
        "cost_input_per_million": 4.00,
        "cost_output_per_million": 20.00,
        "cost_cache_write_per_million": 5.00,
        "cost_cache_hit_per_million": 0.20,
    },
    {
        "label": "Gemini 3.8 Flash · Google",
        "cost_input_per_million": 0.75,
        "cost_output_per_million": 3.75,
        "cost_cache_write_per_million": None,
        "cost_cache_hit_per_million": 0.075,
    },
    {
        "label": "Gemini 4 Argon · Google",
        "cost_input_per_million": 4.00,
        "cost_output_per_million": 20.00,
        "cost_cache_write_per_million": None,
        "cost_cache_hit_per_million": 0.20,
    },
]
QWEN4_35B_A3B_PRICING = PRICE_PRESETS[0]
PRICE_PRESETS_TOOLTIP = (
    "유료 API 공식 가격(2026-12 확인, USD/1M 토큰)\n"
    "GPT-6.2 Sol: 입력 $2 · 출력 $10 · 캐시 히트 $0.10 (OpenAI, 272K 토큰 이하 Short 요금)\n"
    "GPT-6.3 Astra: 입력 $8 · 출력 $40 · 캐시 히트 $0.40 (OpenAI, Short 요금)\n"
    "Claude Sonnet 5.6: 입력 $2 · 출력 $10 · 캐시 쓰기(5분) $2.5 · 캐시 히트 $0.10\n"
    "Claude Opus 5.6: 입력 $4 · 출력 $20 · 캐시 쓰기(5분) $5 · 캐시 히트 $0.20\n"
    "Gemini 3.8 Flash: 입력 $0.75 · 출력 $3.75 · 캐시 히트 $0.075 (2026년까지만 유효)\n"
    "Gemini 4 Argon: 입력 $4 · 출력 $20 · 캐시 히트 $0.20 (2026-12-01부터)\n"
    "출처: 각 제공사 공식 가격 문서")
QWEN4_35B_A3B_PRICE_TOOLTIP = (
    "Qwen4-35B-A3B 공식 API 가격(알리바바 클라우드 Model Studio, 싱가포르, USD/1M 토큰)\n"
    "입력 $0.06 · 출력 $0.36 · 캐시 히트 $0.003\n"
    "캐시 쓰기는 비워 둔다: 일반(암시적) 캐시 저장에는 쓰기 요금이 없어\n"
    "입력 가격($0.06)이 그대로 적용된다. 이 화면의 계산식상 캐시 쓰기 칸은\n"
    "캐시 재사용되지 않은 모든 프롬프트 토큰에 적용되므로 0.075를 넣으면 일반 입력까지 비싸게 계산된다.\n"
    "명시적 캐시 생성(직접 캐시를 만들어 둘 때만): 5분 $0.075 · 1시간 $0.12 — 그때 캐시 쓰기 칸에 입력")


class PricingMixin:
    # -- 사용량(가격 및 누계) — 웹 UI의 #totals/openPricing과 동일 기능 ------
    def _update_totals_button(self, totals: dict):
        """사용량 버튼 글귀/툴팁을 웹 UI drawTotals()와 같은 규칙으로 갱신한다."""
        n = totals if isinstance(totals, dict) and totals.get("requests") else None
        if not n:
            self.totals_btn.setText("사용량")
            self.totals_btn.setToolTip("가격 및 누계")
            return
        cost = n.get("cost_usd") or 0
        text = (f"{_usd(cost)} · " if cost > 0 else "") + \
            f"{_fmt_int(n.get('requests'))} 요청 · " \
            f"{_big(n.get('prompt'))} 프롬프트 · {_big(n.get('written'))} 출력"
        self.totals_btn.setText(text)
        # 툴팁: 집계 시작일 + 프롬프트/캐시 재사용/읽기/생성 + 가격(웹 UI와 동일)
        try:
            since = datetime.fromtimestamp(float(n.get("since") or 0))
            date_s = f"{since.year}년 {since.month}월 {since.day}일"
        except (TypeError, ValueError, OSError, OverflowError):
            date_s = ""
        tip = (f"{date_s}부터: 프롬프트 {_fmt_int(n.get('prompt'))} 토큰 "
               f"(캐시 재사용 {_fmt_int(n.get('reused'))}), "
               f"읽기 {_dur_ms(n.get('prompt_ms'))}, 생성 {_dur_ms(n.get('decode_ms'))}")
        ci = n.get("cost_input_per_million") or 0
        co = n.get("cost_output_per_million") or 0
        if ci or co:
            tip += f"\n가격: 입력 ${ci}/M · 출력 ${co}/M"
            cw = n.get("cost_cache_write_per_million")
            ch = n.get("cost_cache_hit_per_million")
            if (cw is not None and cw != ci) or (ch is not None and ch != ci):
                tip += (f" · 캐시 쓰기 ${cw if cw is not None else ci}/M"
                        f" · 캐시 히트 ${ch if ch is not None else ci}/M")
        self.totals_btn.setToolTip(tip or "가격 및 누계")

    def _open_pricing(self):
        """가격 및 누계 대화상자를 연다(웹 UI의 사용량 버튼 클릭과 동일)."""
        dlg = QDialog(self)
        dlg.setWindowTitle("가격 및 누계")
        dlg.setModal(True)
        root = QVBoxLayout(dlg)
        root.setSpacing(8)

        head = QLabel("가격 및 누계")
        head.setStyleSheet("font-size: 12pt; font-weight: 700;")
        root.addWidget(head)
        desc = QLabel("이 서버의 토큰을 API 가격 기준(백만 토큰당 USD)으로 계산한 비용입니다.")
        desc.setWordWrap(True)
        desc.setProperty("hint", "true")
        root.addWidget(desc)

        self._p_cost = QLabel("$0")
        self._p_cost.setStyleSheet("font-size: 16pt; font-weight: 700;")
        root.addWidget(self._p_cost)
        self._p_meta = QLabel("")
        root.addWidget(self._p_meta)
        self._p_since = QLabel("")
        self._p_since.setProperty("hint", "true")
        root.addWidget(self._p_since)

        # 비교 표: 지금 누계를 유료 API 가격으로 계산하면 얼마인지 보여준다.
        cmp_title = QLabel("같은 사용량을 유료 API 가격으로 계산하면")
        cmp_title.setStyleSheet("font-weight: 700;")
        cmp_tip = (PRICE_PRESETS_TOOLTIP
                   + "\n비용 계산: (프롬프트 − 캐시 재사용) × 캐시 쓰기 + 재사용 × 캐시 히트"
                     " + 출력 × 출력 가격\n캐시 쓰기가 '-'면 쓰기 요금이 없어 입력 가격이 적용됩니다.")
        cmp_title.setToolTip(cmp_tip)
        root.addWidget(cmp_title)
        self._p_cmp = QTableWidget(0, 6)
        self._p_cmp.setHorizontalHeaderLabels(
            ["API 모델", "입력 $/M", "캐시 쓰기 $/M", "캐시 히트 $/M", "출력 $/M", "이 누계 비용"])
        self._p_cmp.verticalHeader().setVisible(False)
        self._p_cmp.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._p_cmp.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._p_cmp.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cmp_header = self._p_cmp.horizontalHeader()
        cmp_header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cmp_header.setStretchLastSection(True)
        self._p_cmp.setToolTip(cmp_tip)
        root.addWidget(self._p_cmp)

        form = QFormLayout()
        form.setSpacing(6)
        # 프리셋: 선택하면 아래 가격 칸에 그 API의 공식 가격을 채운다.
        self._p_preset = QComboBox()
        for preset in PRICE_PRESETS:
            self._p_preset.addItem(preset["label"])
        self._p_preset.setToolTip(PRICE_PRESETS_TOOLTIP
                                  + "\n선택하면 가격 칸에 그 값을 채웁니다.")
        form.addRow("프리셋", self._p_preset)
        self._p_in = self._price_field(form, "입력")
        self._p_out = self._price_field(form, "출력")
        self._p_cw = self._price_field(form, "캐시 쓰기")
        self._p_ch = self._price_field(form, "캐시 히트")
        root.addLayout(form)
        note = QLabel("캐시 쓰기를 비워 둔 기본값이 정확합니다. 일반(암시적) 캐시 저장에는 쓰기 요금이 없어\n"
                      "입력 가격이 그대로 적용됩니다. 명시적 캐시를 직접 만들 때만 캐시 쓰기 칸에\n"
                      "요금(5분 보관 $0.075 / 1시간 보관 $0.12)을 넣으세요. 자세한 내용은 마우스를 올려 보세요.\n"
                      "서버에 저장된 가격이 없으면 Qwen4-35B-A3B 공식 API 가격이 기본값으로 채워지며, "
                      "저장을 누르면 그 가격으로 누계가 계산됩니다.")
        note.setWordWrap(True)
        note.setProperty("hint", "true")
        note.setToolTip(QWEN4_35B_A3B_PRICE_TOOLTIP)
        root.addWidget(note)

        self._p_msg = QLabel("")
        self._p_msg.setWordWrap(True)
        root.addWidget(self._p_msg)

        row = QHBoxLayout()
        self._p_reset = QPushButton("누계 초기화")
        self._p_reset.setToolTip("서버의 누계를 0으로 만듭니다.\n"
                                 "이전 누계는 서버가 .prev.json에 보관합니다.")
        self._p_reset.clicked.connect(self._on_reset_totals)
        row.addWidget(self._p_reset)
        row.addStretch(1)
        close_btn = QPushButton("취소")
        close_btn.setProperty("flat", "true")
        close_btn.clicked.connect(dlg.reject)
        row.addWidget(close_btn)
        save_btn = QPushButton("저장")
        save_btn.clicked.connect(self._on_save_pricing)
        row.addWidget(save_btn)
        root.addLayout(row)

        # 웹 UI와 같은 초기값: 서버 가격이 있으면 넣고, 캐시는 다르면 채운다.
        # 서버에 저장된 가격이 없으면 Qwen4-35B-A3B 공식 가격을 기본값으로 채운다.
        t = (self._last_state or {}).get("totals") or {}
        ci = t.get("cost_input_per_million") or 0
        co = t.get("cost_output_per_million") or 0
        if not ci and not co:
            self._apply_default_pricing()
        else:
            self._p_in.setText(_price_str(ci) if ci else "")
            self._p_out.setText(_price_str(co) if co else "")
            cw = t.get("cost_cache_write_per_million")
            ch = t.get("cost_cache_hit_per_million")
            self._p_cw.setText("" if cw is None or cw == ci else _price_str(cw))
            self._p_ch.setText("" if ch is None or ch == ci else _price_str(ch))

        for e in (self._p_in, self._p_out, self._p_cw, self._p_ch):
            e.textChanged.connect(self._price_preview)
        # 가격 칸을 만든 뒤 연결한다: 프리셋 콤보는 처음 항목이 채워질 때 신호를 내므로
        # 가격 칸이 생기기 전에 연결하면 아직 없는 칸에 접근하게 된다.
        self._p_preset.currentIndexChanged.connect(self._on_preset_selected)
        self._reset_armed = False
        # 무장 해제 타이머는 이 대화상자에 귀속한다. 대화상자를 닫은 뒤에도
        # 남아 있으면 다음에 연 대화상자의 무장을 잘못 풀 수 있다.
        timer = QTimer(dlg)
        timer.setSingleShot(True)
        timer.setInterval(4000)
        timer.timeout.connect(self._disarm_reset)
        self._reset_timer = timer
        self._pricing_dlg = dlg  # 응답 도착 시 위젯이 살아 있게 참조 유지
        self._price_preview()
        dlg.exec()
        timer.stop()

    def _apply_preset(self, preset: dict):
        """프리셋 한 개의 공식 가격을 가격 입력 칸에 채운다."""
        for field, key in (
            (self._p_in, "cost_input_per_million"),
            (self._p_out, "cost_output_per_million"),
            (self._p_cw, "cost_cache_write_per_million"),
            (self._p_ch, "cost_cache_hit_per_million"),
        ):
            value = preset[key]
            field.setText("" if value is None else _price_str(value))

    def _apply_default_pricing(self):
        """Qwen4-35B-A3B 공식 API 가격(프리셋 첫 항목)을 가격 입력 칸에 채운다."""
        self._apply_preset(PRICE_PRESETS[0])

    def _on_preset_selected(self, idx: int):
        """프리셋 콤보에서 고른 API의 공식 가격을 가격 칸에 채운다."""
        if 0 <= idx < len(PRICE_PRESETS):
            self._apply_preset(PRICE_PRESETS[idx])

    def _price_field(self, form: QFormLayout, label: str) -> QLineEdit:
        """가격 입력 한 칸(빈 칸 = 서버 가격 미지정)."""
        e = QLineEdit()
        e.setValidator(QDoubleValidator(0.0, 1e12, 6, e))
        e.setPlaceholderText("0")
        form.addRow(label, e)
        return e

    def _price_val(self, e: QLineEdit):
        """입력 칸의 숫자(빈 칸은 None = 웹 UI의 priceVal)."""
        t = e.text().strip()
        if not t:
            return None
        try:
            return max(0.0, float(t))
        except ValueError:
            return None

    def _price_preview(self):
        """입력값이 바뀌면 비용을 즉시 다시 계산해 보여준다(웹 UI pricePreview)."""
        t = (self._last_state or {}).get("totals") or {}
        inp = self._price_val(self._p_in) or 0
        out = self._price_val(self._p_out) or 0
        cw = self._price_val(self._p_cw)
        cw = inp if cw is None else cw
        ch = self._price_val(self._p_ch)
        ch = inp if ch is None else ch
        given = t.get("prompt") or 0
        held = min(t.get("reused") or 0, given)
        cost = ((given - held) * cw + held * ch + (t.get("written") or 0) * out) / 1e6
        self._p_cost.setText(_usd(cost))
        req = _short(t.get("requests") or 0)
        self._p_meta.setText(f"<b>{req}</b> 요청<br>"
                             f"입력 <b>{_short(t.get('prompt') or 0)}</b> · "
                             f"출력 <b>{_short(t.get('written') or 0)}</b>")
        since = t.get("since")
        try:
            dt = datetime.fromtimestamp(float(since)) if since else None
        except (TypeError, ValueError, OSError, OverflowError):
            dt = None
        self._p_since.setText(
            f"{dt.year}년 {dt.month}월 {dt.day}일부터 집계" if dt else "")
        # 캐시 칸의 자리표시자 = 입력 가격(웹 UI와 동일)
        ph = _price_str(inp)
        self._p_cw.setPlaceholderText(ph)
        self._p_ch.setPlaceholderText(ph)
        self._update_price_compare()

    def _update_price_compare(self):
        """같은 누계를 프리셋 API 가격 각각으로 계산해 비교 표를 채운다(싼 순서)."""
        t = (self._last_state or {}).get("totals") or {}
        given = t.get("prompt") or 0
        held = min(t.get("reused") or 0, given)
        written = t.get("written") or 0
        rows = []
        for preset in PRICE_PRESETS:
            cw = preset["cost_cache_write_per_million"]
            cw = preset["cost_input_per_million"] if cw is None else cw
            ch = preset["cost_cache_hit_per_million"]
            ch = preset["cost_input_per_million"] if ch is None else ch
            cost = ((given - held) * cw + held * ch
                    + written * preset["cost_output_per_million"]) / 1e6
            rows.append((preset, cost))
        rows.sort(key=lambda item: item[1])
        self._p_cmp.setRowCount(len(rows))
        for r, (preset, cost) in enumerate(rows):
            texts = [
                preset["label"],
                _price_str(preset["cost_input_per_million"]),
                "-" if preset["cost_cache_write_per_million"] is None
                else _price_str(preset["cost_cache_write_per_million"]),
                _price_str(preset["cost_cache_hit_per_million"]),
                _price_str(preset["cost_output_per_million"]),
                _usd(cost),
            ]
            for c, text in enumerate(texts):
                item = QTableWidgetItem(text)
                if c:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                self._p_cmp.setItem(r, c, item)

    def _on_save_pricing(self):
        """저장: 웹 UI savePricing()과 같은 본문으로 POST api/pricing."""
        body = {"cost_input_per_million": self._price_val(self._p_in) or 0,
                "cost_output_per_million": self._price_val(self._p_out) or 0,
                "cost_cache_write_per_million": self._price_val(self._p_cw),
                "cost_cache_hit_per_million": self._price_val(self._p_ch)}
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        self.ctrl.save_pricing(host, port, body, key)

    def _on_reset_totals(self):
        """누계 초기화: 첫 클릭은 무장(안내), 두 번째 클릭이 실제 초기화(웹 UI와 동일)."""
        if not getattr(self, "_reset_armed", False):
            self._reset_armed = True
            self._p_reset.setText("다시 눌러 초기화")
            self._p_msg.setText("현재 누계는 .prev.json에 보관됩니다")
            timer = getattr(self, "_reset_timer", None)
            if timer is not None:
                timer.start()
            return
        self._disarm_reset()
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        self.ctrl.reset_totals(host, port, key)

    def _disarm_reset(self):
        self._reset_armed = False
        timer = getattr(self, "_reset_timer", None)
        if timer is not None:
            timer.stop()
        if hasattr(self, "_p_reset"):
            self._p_reset.setText("누계 초기화")

    def _on_pricing_saved(self, res: dict):
        """저장 결과: 성공하면 대화상자를 닫고, 실패면 사유를 상자에 보여준다."""
        if isinstance(res, dict) and res.get("status") == "ok":
            dlg = getattr(self, "_pricing_dlg", None)
            if dlg is not None:
                dlg.accept()
        else:
            msg = res.get("message") if isinstance(res, dict) else str(res)
            if hasattr(self, "_p_msg"):
                self._p_msg.setText(f"저장 실패: {msg}")

    def _on_totals_reset(self, res: dict):
        """초기화 결과: 성공하면 누계를 0으로 바꾸고 알림을 보여준다(웹 UI와 동일)."""
        if not (isinstance(res, dict) and res.get("status") == "ok"):
            msg = res.get("message") if isinstance(res, dict) else str(res)
            if hasattr(self, "_p_msg"):
                self._p_msg.setText(f"초기화 실패: {msg}")
            return
        t = dict((self._last_state or {}).get("totals") or {})
        t.update({"requests": 0, "prompt": 0, "reused": 0, "written": 0,
                  "since": datetime.now().timestamp()})
        self._last_state["totals"] = t
        self._update_totals_button(t)
        if hasattr(self, "_p_msg"):
            self._p_msg.setText("누계가 초기화되었습니다")
        self._price_preview()

    def _show_pricing_error(self, msg: str):
        """비-HTTP 실패(연결 거부 등)를 가격 대화상자 안에 표시한다(무반응 방지)."""
        label = getattr(self, "_p_msg", None)
        if label is not None:
            label.setText(f"요청 실패: {msg}")
