"""Basalt 설정 도우미 - 서버 상태 탭·스트림 렌더링·로그 패널.

MainWindow에 믹스인으로 섞인다. 위젯/상태(self.xxx)와 컨트롤러(self.ctrl)는
MainWindow가 들고 있으며, 이 모듈의 메서드는 self를 통해 접근한다.
"""

from __future__ import annotations

import os
from datetime import datetime
from functools import partial

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStyle,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .formatters import _fmt_gib, _fmt_int, _fmt_num, _fmt_pct, _is_warn, _log_color
from .ui_widgets import _bold_header, _make_metric_card, _set_button_icon
from .window_state import _TABLE_DEFAULT_WIDTHS, _load_table_widths


class StatusPanelMixin:
    # -- 서버 상태 탭(기능 3) -----------------------------------------------
    def _build_status_tab(self) -> QWidget:
        """탭2 '서버 상태': 웹 UI를 텍스트만으로 옮긴 패널(차트 없음)."""
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(10, 10, 10, 10)
        col.setSpacing(8)

        # 1) 현재 모델과 연결 상태를 한 카드에 모은다.
        connection_box = QGroupBox("현재 연결")
        top = QHBoxLayout(connection_box)
        top.setContentsMargins(10, 6, 10, 10)
        top.setSpacing(8)
        self.conn_label = QLabel("연결: 대기 중")
        self.conn_label.setProperty("hint", "true")
        top.addWidget(self.conn_label)
        self.model_label = QLabel("모델: -")
        self.model_label.setProperty("strong", "true")
        top.addWidget(self.model_label, 1)
        self.unload_btn = QPushButton("언로드")
        self.unload_btn.setProperty("flat", "true")
        self.unload_btn.setToolTip("로드된 모델을 내립니다(POST /v1/unload).\n"
                                   "다음 요청에서 자동으로 다시 로드합니다.")
        _set_button_icon(self.unload_btn, QStyle.StandardPixmap.SP_ArrowUp, "모델 언로드")
        self.unload_btn.clicked.connect(self._on_unload)
        top.addWidget(self.unload_btn)
        web_btn = QPushButton()
        web_btn.setProperty("flat", "true")
        web_btn.setToolTip("기본 브라우저로 Basalt 웹 UI를 엽니다.")
        _set_button_icon(web_btn, QStyle.StandardPixmap.SP_ComputerIcon,
                         "Basalt 웹 UI 열기", icon_only=True)
        web_btn.clicked.connect(self._open_web_ui)
        top.addWidget(web_btn)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("API 키")
        self.api_key_edit.setMaximumWidth(170)
        self.api_key_edit.setToolTip("서버가 API 키를 요구할 때만 입력합니다.\n"
                                     "입력 후 Enter를 누르면 스트림을 다시 연결합니다.")
        self.api_key_edit.returnPressed.connect(self._apply_api_key)
        self.api_key_edit.setVisible(False)
        top.addWidget(self.api_key_edit)
        col.addWidget(connection_box)

        # 2) 핵심 숫자를 긴 문장 대신 4개 카드로 나눠 빠르게 비교하게 한다.
        metrics = QHBoxLayout()
        metrics.setSpacing(8)
        for attr, title, tooltip in (
                ("decode_metric", "디코드 속도", "현재 생성 속도(tok/s)"),
                ("prefill_metric", "프리필 속도", "프롬프트를 읽는 평균 속도(tok/s)"),
                ("vram_metric", "익스퍼트 VRAM", "VRAM에 상주 중인 전문가 / 전체 전문가"),
                ("ssd_metric", "SSD 전문가", "SSD에 있는 전문가 수")):
            box, value = _make_metric_card(title, tooltip)
            setattr(self, attr, value)
            metrics.addWidget(box, 1)
        col.addLayout(metrics)

        # 3) 내부 탭: 상태(슬롯|하드웨어 나란히 + 요청 맨하단) / 로그
        inner = QTabWidget()
        inner.currentChanged.connect(self._on_inner_tab_changed)

        status_page = QWidget()
        status_col = QVBoxLayout(status_page)
        status_col.setContentsMargins(4, 4, 4, 4)
        status_col.setSpacing(6)

        # 3a) 슬롯 → 하드웨어 → 요청 세로 1열(각 표는 패널 폭 전체, 열은 균등 분할)
        slots_group = QGroupBox("슬롯")
        slots_gcol = QVBoxLayout(slots_group)
        slots_gcol.setContentsMargins(6, 6, 6, 6)
        self.slots_summary = QLabel("엔진 정보 대기 중…")
        self.slots_summary.setProperty("strong", "true")
        slots_gcol.addWidget(self.slots_summary)
        self.slots_table = QTableWidget(0, 8)
        self.slots_table.setHorizontalHeaderLabels(
            ["슬롯", "상태", "생성 중", "컨텍스트", "출력 토큰",
             "tok/s", "채택(수락/제안)", "VRAM 적중"])
        self.slots_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.slots_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.slots_table.setAlternatingRowColors(True)
        self.slots_table.verticalHeader().setVisible(False)
        # 열 너비를 사용자가 드래그로 조절(저장·복원). 기본값은 넉넉하게.
        _sh = self.slots_table.horizontalHeader()
        _sh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        _sh.setStretchLastSection(False)
        _bold_header(_sh)
        _w = _load_table_widths().get("slots") or _TABLE_DEFAULT_WIDTHS["slots"]
        for _c, _px in enumerate(_w):
            self.slots_table.setColumnWidth(_c, _px)
        _sh.sectionResized.connect(self._on_table_resized)
        slots_gcol.addWidget(self.slots_table, 1)
        status_col.addWidget(slots_group, 1)

        hw_group = QGroupBox("하드웨어")
        hw_gcol = QVBoxLayout(hw_group)
        hw_gcol.setContentsMargins(6, 6, 6, 6)
        self.hw_static_label = QLabel("하드웨어 정보 대기 중…")
        self.hw_static_label.setProperty("strong", "true")
        hw_gcol.addWidget(self.hw_static_label)
        self.hw_table = QTableWidget(0, 7)
        self.hw_table.setHorizontalHeaderLabels(
            ["기기", "사용량", "온도", "전력", "메모리", "대역폭", "비고"])
        self.hw_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.hw_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.hw_table.setAlternatingRowColors(True)
        self.hw_table.verticalHeader().setVisible(False)
        _hh = self.hw_table.horizontalHeader()
        _hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        _hh.setStretchLastSection(False)
        _bold_header(_hh)
        _w = _load_table_widths().get("hw") or _TABLE_DEFAULT_WIDTHS["hw"]
        for _c, _px in enumerate(_w):
            self.hw_table.setColumnWidth(_c, _px)
        _hh.sectionResized.connect(self._on_table_resized)
        hw_gcol.addWidget(self.hw_table, 1)
        status_col.addWidget(hw_group, 1)

        # 3b) 요청 맨하단: 최대 5행만 보이고 그 이상은 세로 스크롤
        req_group = QGroupBox("요청 기록 (최근 20건)")
        req_gcol = QVBoxLayout(req_group)
        req_gcol.setContentsMargins(6, 6, 6, 6)
        self.req_table = QTableWidget(0, 8)
        self.req_table.setHorizontalHeaderLabels(
            ["id", "엔드포인트", "슬롯", "소요", "프롬프트", "출력", "속도", "첫토큰 (TTFT)"])
        ttft_header = self.req_table.horizontalHeaderItem(7)
        if ttft_header is not None:
            ttft_header.setToolTip(
                "요청 처리를 시작한 뒤 모델이 첫 토큰을 만든 시간(초).\n"
                "프롬프트 읽기와 준비 시간이 포함됩니다.")
        self.req_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.req_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.req_table.setAlternatingRowColors(True)
        self.req_table.verticalHeader().setVisible(False)
        self.req_table.verticalHeader().setDefaultSectionSize(26)
        self.req_table.horizontalHeader().setFixedHeight(28)
        _rh = self.req_table.horizontalHeader()
        _rh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        _rh.setStretchLastSection(False)
        _bold_header(_rh)
        _w = _load_table_widths().get("req") or _TABLE_DEFAULT_WIDTHS["req"]
        for _c, _px in enumerate(_w):
            self.req_table.setColumnWidth(_c, _px)
        if self.req_table.columnWidth(7) < 125:
            self.req_table.setColumnWidth(7, 125)  # 새 헤더가 잘리지 않게 최소 확보
        _rh.sectionResized.connect(self._on_table_resized)
        # 헤더 + 5행(26px) 높이로 고정 → 5행 초과분은 세로 스크롤
        self.req_table.setMaximumHeight(28 + 5 * 26)
        req_gcol.addWidget(self.req_table)
        status_col.addWidget(req_group)

        inner.addTab(status_page, "상태")

        log_page = QWidget()
        log_col = QVBoxLayout(log_page)
        log_col.setContentsMargins(4, 4, 4, 4)
        log_row = QHBoxLayout()
        log_row.addWidget(QLabel("표시"))
        for label, key in (("전체", "all"), ("경고", "warn")):
            btn = QPushButton(label)
            btn.setProperty("logFilter", key)
            btn.setProperty("flat", "true")
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.clicked.connect(partial(self._set_log_filter, key))
            log_row.addWidget(btn)
        log_row.addStretch(1)
        log_col.addLayout(log_row)
        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumBlockCount(1000)
        log_col.addWidget(self.log_text)
        inner.addTab(log_page, "로그")
        self.inner_tabs = inner
        col.addWidget(inner, 1)

        # 4) 푸터 줄: 최신 로그 티커 + 사용량 버튼(웹 UI 우측하단 #totals와 동일)
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.ticker_label = QLabel("로그: -")
        self.ticker_label.setProperty("hint", "true")
        self.ticker_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ticker_label.setToolTip(
            f"클릭하면 로그 탭으로 이동합니다\n로그 파일: {self._log_file_path}")
        self.ticker_label.installEventFilter(self)
        footer.addWidget(self.ticker_label, 1)
        self.totals_btn = QPushButton("사용량")
        self.totals_btn.setProperty("flat", "true")
        self.totals_btn.setToolTip("가격 및 누계")
        self.totals_btn.clicked.connect(self._open_pricing)
        footer.addWidget(self.totals_btn)
        col.addLayout(footer)

        self._last_state: dict = {}
        return page

    def _on_main_tab_changed(self, index: int):
        # 탭2로 돌아오면 숨겨진 동안 쌓인 데이터로 무거운 위젯을 한 번에 채운다.
        if index == 1:
            self._refresh_log_view()
            self._render_state(self._last_state, force=True)

    def _on_inner_tab_changed(self, index: int):
        """내부 탭 변경 시 로그 뷰 갱신 및 상태 업데이트."""
        # 내부 탭이 바뀌어도 보이는 쪽 데이터는 마지막 상태로 갱신해 둔다.
        if self.tabs is not None and self.tabs.currentIndex() == 1:
            if index == 1:   # 로그 탭
                self._refresh_log_view()
            self._render_state(self._last_state, force=True)

    def _show_log_tab(self):
        """푸터 로그 티커를 클릭하면 로그 탭으로 이동한다."""
        if self.tabs is not None:
            self.tabs.setCurrentIndex(1)
        if self.inner_tabs is not None:
            self.inner_tabs.setCurrentIndex(1)

    def eventFilter(self, obj, event):
        if (obj is getattr(self, "ticker_label", None)
                and event.type() == QEvent.Type.MouseButtonPress):
            self._show_log_tab()
            return True
        return super().eventFilter(obj, event)

    def _apply_api_key(self):
        """입력한 API 키로 스트림을 다시 연결한다."""
        key = self.api_key_edit.text().strip()
        host, port = self._status_host_port()
        self.conn_label.setText("연결: 다시 연결 중…")
        self.ctrl.stop_streams()
        self.ctrl.state_stream(host, port, key)
        self.ctrl.log_stream(host, port, key)

    def _status_host_port(self) -> tuple[str, int]:
        """스트림 연결용 주소: 마지막으로 확인한 서버 주소를 쓴다."""
        return self._server_host or "127.0.0.1", int(self._server_port or 8080)

    def _web_ui_url(self) -> str:
        """웹 UI 주소: 폼에 현재 입력된 호스트/포트를 쓰고, 없으면 기본값."""
        host = "127.0.0.1"
        port = 8080
        w = self.inputs.get(("server", "host"))
        if isinstance(w, QLineEdit):
            t = w.text().strip()
            if t:
                host = t
        w = self.inputs.get(("server", "port"))
        if isinstance(w, QSpinBox):
            port = w.value()
        elif isinstance(w, QLineEdit):
            try:
                port = int(w.text().strip())
            except ValueError:
                pass
        return f"http://{host}:{port}/"

    def _open_web_ui(self):
        """기본 브라우저로 Basalt 웹 UI를 연다."""
        url = self._web_ui_url()
        if QDesktopServices.openUrl(QUrl(url)):
            self.statusBar().showMessage(f"웹 UI를 열었습니다: {url}", 5000)
        else:
            self.statusBar().showMessage(
                f"브라우저를 열 수 없습니다. 직접 접속: {url}", 8000)

    def set_stream_addr(self, host: str, port: int):
        """로드/확인으로 확정된 서버 주소를 기억한다(스트림 시작용)."""
        self._server_host = str(host or "127.0.0.1")
        try:
            self._server_port = int(port)
        except (TypeError, ValueError):
            self._server_port = 8080

    def start_streams(self):
        """스트림 워커를 시작한다(최초 로드 후 한 번)."""
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        if not self.ctrl.state_stream(host, port, key):
            self.conn_label.setText("연결: 수신 중")
        self.ctrl.log_stream(host, port, key)

    def _on_state_update(self, data: dict):
        if not isinstance(data, dict):
            return
        self._last_state = data
        self.conn_label.setText("연결: 수신 중")
        # 탭2가 보일 때만 표/텍스트까지 채우고, 숨어 있을 때는 라벨만 갱신한다.
        visible = self.tabs is not None and self.tabs.currentIndex() == 1
        self._render_state(data, force=visible)
        self._render_log_ticker_latest()

    def _render_state(self, data: dict, force: bool):
        """상태 JSON으로 상단/히어로/푸터 라벨과(보일 때) 표·텍스트를 채운다.

        force=False(탭2가 숨어 있을 때)는 라벨만, force=True는 전부 채운다.
        """
        if not isinstance(data, dict) or not data:
            return
        engine = data.get("engine") or {}
        live = data.get("live") or {}
        totals = data.get("totals") or {}
        models = data.get("models") or []

        # 모델 이름: models[]의 loaded 상태를 우선, 없으면 engine.model
        shown = ""
        for m in models:
            if isinstance(m, dict) and (m.get("status") or {}).get("value") == "loaded":
                shown = str(m.get("id") or "")
                break
        if not shown:
            shown = str(engine.get("model") or "-")
        self.model_label.setText(f"모델: {shown}")

        # 핵심 숫자 카드(차트 없이 현재값만 크게 표시)
        tok_s = live.get("tok_s")
        prefill = live.get("prefill_tok_s_mean")
        spill = engine.get("spill") or {}
        self.decode_metric.setText(f"{_fmt_num(tok_s)} tok/s")
        self.prefill_metric.setText(f"{_fmt_num(prefill)} tok/s")
        self.vram_metric.setText(
            f"{_fmt_int(engine.get('expert_slots'))} / {_fmt_int(spill.get('total'))}")
        self.ssd_metric.setText(_fmt_int(spill.get("experts")))

        # 누계(웹 UI의 사용량 버튼과 동일하게 버튼 글귀/툴팁으로 표시)
        self._update_totals_button(totals)

        if not force:
            return  # 탭2가 안 보이면 무거운 위젯은 건너뛴다(라벨만 갱신)

        self._render_requests(data.get("requests") or [])
        self._render_slots(data.get("slots") or [], engine, live)
        self._render_hardware(data.get("hardware") or {},
                              data.get("hardware_static") or {})

    def _render_requests(self, requests: list):
        """최근 요청 20건을 표로 채운다(웹 UI의 최근 요청 표와 같은 정보)."""
        rows = [r for r in requests if isinstance(r, dict)][:20]
        self.req_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            values = [
                str(r.get("id") or "-"),
                str(r.get("path") or "-"),
                _fmt_int(r.get("slot")),
                _fmt_num(r.get("duration_s")),
                _fmt_int(r.get("prompt_tokens")),
                _fmt_int(r.get("output_tokens")),
                _fmt_num(r.get("decode_tok_s")),
                _fmt_num(r.get("ttft_s")),
            ]
            for c, text in enumerate(values):
                item = self.req_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.req_table.setItem(i, c, item)
                else:
                    item.setText(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    # 슬롯 상태 영어→한글(웹 UI slotWord/WORD와 동일: 모르는 값은 원문 그대로).
    _SLOT_STATE_KO = {"idle": "대기", "processing": "생성 중",
                      "loading": "로딩", "prefill": "읽는 중",
                      "decode": "생성 중"}

    def _render_slots(self, slots: list, engine: dict, live: dict):
        """엔진 활동 요약 줄 + 슬롯별 상태 표(컨텍스트/생성/채택/히트)."""
        # 요약: 엔진이 지금 무엇을 몇 개로 쓰고 있는지(모델 활동 한눈에).
        live_slots = live.get("slots") or {}
        self.slots_summary.setText(
            f"엔진: {engine.get('model') or '-'} v{engine.get('version') or '-'} · "
            f"컨텍스트 한도 {_fmt_int(engine.get('max_context'))} · "
            f"슬롯 {_fmt_int(live_slots.get('active'))}/"
            f"{_fmt_int(live_slots.get('total'))} 활성 · "
            f"대기열 {_fmt_int(live_slots.get('queue_depth'))} · "
            f"단계 {live.get('phase') or '-'}")

        rows = [s for s in slots if isinstance(s, dict)]
        self.slots_table.setRowCount(len(rows))
        for i, s in enumerate(rows):
            used = s.get("ctx_used")
            n_ctx = s.get("n_ctx")
            pct = ""
            try:
                pct = (f" ({int(float(used or 0) / max(1, int(n_ctx or 1)) * 100)}%)")
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            hit = s.get("hit") or {}
            accepted = s.get("drafts_accepted")
            offered = s.get("drafts_offered")
            draft_pct = ""
            try:
                if offered:
                    draft_pct = (f" ({int(float(accepted or 0) / float(offered) * 100)}%)")
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            state = str(s.get("state") or "-")
            values = [
                _fmt_int(s.get("id")),
                self._SLOT_STATE_KO.get(state, state),
                "예" if s.get("is_processing") else "아니오",
                f"{_fmt_int(used)} / {_fmt_int(n_ctx)}{pct}",
                _fmt_int(s.get("generated")),
                _fmt_num(s.get("tok_s")),
                f"{_fmt_int(accepted)}/{_fmt_int(offered)}{draft_pct}",
                _fmt_pct(hit.get("vram")),
            ]
            for c, text in enumerate(values):
                item = self.slots_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.slots_table.setItem(i, c, item)
                else:
                    item.setText(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    def _render_hardware(self, hw: dict, hw_static: dict):
        """실시간 사용량 표(GPU별/CPU/RAM/디스크) + 정적 정보 요약 줄."""
        if not isinstance(hw, dict):
            return
        names = {}
        for g in (hw_static or {}).get("gpus") or []:
            if isinstance(g, dict):
                names[g.get("index")] = g.get("name")
        # 행: [기기, 사용량, 온도, 전력, 메모리, 대역폭, 비고]
        rows = []
        for gpu in hw.get("gpus") or []:
            if not isinstance(gpu, dict):
                continue
            idx = gpu.get("index")
            parts = gpu.get("vram_parts") or {}
            note = f"SM {_fmt_int(gpu.get('sm_clock'))}MHz"
            if gpu.get("throttle"):
                note += f" · 스로틀링 {gpu['throttle']}"
            if parts:
                note += (f" · VRAM 전문가 {_fmt_gib(parts.get('experts'))}"
                         f" / KV {_fmt_gib(parts.get('kv'))}"
                         f" / 기타 {_fmt_gib(parts.get('other'))} GiB")
            rows.append([
                f"GPU {idx} · {names.get(idx) or '-'}",
                f"{_fmt_int(gpu.get('util'))}%",
                f"{_fmt_int(gpu.get('temp'))}°C",
                f"{_fmt_num(gpu.get('power'))}/{_fmt_num(gpu.get('power_limit'))} W",
                f"{_fmt_gib(gpu.get('mem_used'))}/{_fmt_gib(gpu.get('mem_total'))} GiB",
                f"↓{_fmt_num(gpu.get('pcie_rx_mb'))} ↑{_fmt_num(gpu.get('pcie_tx_mb'))} MB/s",
                note,
            ])
        rows.append([
            f"CPU · {(hw_static or {}).get('cpu_name') or '-'}",
            f"{_fmt_int(hw.get('cpu'))}%",
            "-", "-",
            f"{_fmt_gib(hw.get('ram_used'))}/{_fmt_gib(hw.get('ram_total'))} GiB",
            "-",
            f"코어 {_fmt_int((hw_static or {}).get('cores'))}"
            f"/{_fmt_int((hw_static or {}).get('threads'))}스레드",
        ])
        rows.append([
            "디스크", "-", "-", "-", "-",
            f"읽기 {_fmt_num(hw.get('disk_read_mb'))} MB/s", "-",
        ])
        self.hw_table.setRowCount(len(rows))
        for i, values in enumerate(rows):
            for c, text in enumerate(values):
                item = self.hw_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.hw_table.setItem(i, c, item)
                else:
                    item.setText(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        # 정적 정보 요약: GPU 이름·드라이버·CUDA(코어 수는 표 비고 열에 있음).
        gpu_names = ", ".join(
            str(names.get(g.get("index"))) or "-"
            for g in (hw_static or {}).get("gpus") or [] if isinstance(g, dict)
        ) or "-"
        self.hw_static_label.setText(
            f"GPU: {gpu_names} · "
            f"드라이버 {(hw_static or {}).get('driver') or '-'} · "
            f"CUDA {(hw_static or {}).get('cuda') or '-'}")


    def _append_log_line(self, line: str):
        """로그 한 줄을 등급 색으로 붙인다(오류=빨강, 경고=주황, 디버그=회색)."""
        cursor = self.log_text.textCursor()
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        color = _log_color(line)
        if color is not None:
            fmt.setForeground(color)
        cursor.insertText(line + "\n", fmt)

    def _render_log_ticker_latest(self):
        """푸터 티커는 마지막 로그 줄을 보여준다(라벨만이라 탭2가 안 보여도 갱신)."""
        if self._last_log_line:
            text = self._last_log_line
            if len(text) > 90:
                text = text[:90] + "…"
            self.ticker_label.setText(f"로그: {text}")
            # 티커도 줄 등급에 맞게 색을 입힌다(정보 등급은 QSS 회색으로 복귀).
            color = _log_color(self._last_log_line)
            self.ticker_label.setStyleSheet(
                f"color: {color.name()};" if color is not None else "")

    def _ensure_log_file(self) -> bool:
        """로그 파일을 덧붙이기 모드로 연다. 처음 열 때 재시작 구분선을 남긴다."""
        if self._log_file_handle is not None:
            return True
        try:
            os.makedirs(os.path.dirname(self._log_file_path), exist_ok=True)
            existed = (os.path.isfile(self._log_file_path)
                       and os.path.getsize(self._log_file_path) > 0)
            self._log_file_handle = open(
                self._log_file_path, "a", encoding="utf-8", buffering=1, newline="\n")
            if not self._log_file_started:
                stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                label = "다시 시작" if existed else "로그 시작"
                self._log_file_handle.write(
                    f"===== Basalt GUI {label} {stamp} =====\n")
                self._log_file_handle.flush()
                self._log_file_started = True
            return True
        except Exception:  # noqa: BLE001 - 파일 저장 실패가 로그 표시를 막지 않는다
            self._log_file_handle = None
            return False

    def _write_log_file(self, line: str):
        """로그 한 줄을 파일 끝에 즉시 쓴다(재시작해도 이어서 기록)."""
        if not self._ensure_log_file():
            return
        try:
            self._log_file_handle.write(line.rstrip("\r\n") + "\n")
            self._log_file_handle.flush()
        except Exception:  # noqa: BLE001
            self._close_log_file()

    def _close_log_file(self):
        """열려 있는 로그 파일을 닫는다."""
        handle = self._log_file_handle
        self._log_file_handle = None
        if handle is not None:
            try:
                handle.flush()
                handle.close()
            except Exception:  # noqa: BLE001
                pass

    def _on_log_line(self, line: str):
        self._write_log_file(line)
        self._last_log_line = line
        # 숨겨진 동안에도 버퍼에 쌓아 둔다(탭2 복귀 시 한 번에 복원).
        self._log_buffer.append(line)
        if len(self._log_buffer) > 1000:
            del self._log_buffer[:-1000]
        log_visible = (self.tabs is not None and self.tabs.currentIndex() == 1
                       and self.inner_tabs is not None
                       and self.inner_tabs.tabText(
                           self.inner_tabs.currentIndex()) == "로그")
        if not log_visible:
            # 탭2가 안 보이면 티커 라벨만 갱신한다(무거운 로그 위젯은 건너뜀).
            self._render_log_ticker_latest()
            return
        if self._log_filter == "all" or _is_warn(line):
            self._append_log_line(line)
        self._render_log_ticker_latest()

    def _set_log_filter(self, key: str):
        """[전체]/[경고] 필터를 바꾸고 모아 둔 로그를 다시 그린다."""
        self._log_filter = key
        self._refresh_log_view()
        for btn in self.inner_tabs.findChildren(QPushButton):
            if btn.isCheckable():
                btn.setChecked(btn.property("logFilter") == key)

    def _refresh_log_view(self):
        """탭2/로그 탭이 다시 보이면 숨겨진 동안의 로그를 한 번에 채운다."""
        self.log_text.clear()
        for line in self._log_buffer:
            if self._log_filter == "all" or _is_warn(line):
                self._append_log_line(line)

    def _on_unload(self):
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        self.unload_btn.setEnabled(False)
        self.unload_btn.setText("언로드 중…")
        self.ctrl.unload_model(host, port, key)

    def _on_unloaded(self, payload):
        self.unload_btn.setEnabled(True)
        self.unload_btn.setText("언로드")
        if isinstance(payload, dict):
            code = payload.get("code")
            self.statusBar().showMessage(
                f"언로드 요청 완료(HTTP {code})" if code == 200
                else f"언로드 응답: {payload.get('body') or payload}", 8000)
        self.conn_label.setText("연결: 수신 중")

    def _on_stream_status(self, status: str):
        text = str(status or "")
        # 서버가 키를 요구할 때만 입력 칸을 보여준다.
        if "API 키 필요" in text or text.startswith("인증 오류 401"):
            self.api_key_edit.setVisible(True)
            self.api_key_edit.setFocus()
        self.conn_label.setText(f"연결: {text}")
