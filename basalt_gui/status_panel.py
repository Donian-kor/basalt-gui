"""Basalt 설정 도우미 - 서버 상태 대시보드 탭.

지표·GPU·슬롯을 '카드 + 미니 그래프'로 보여주고, 로그는 아래쪽 QSplitter로
배치해 상태와 로그 사이 높이를 사용자가 조절하게 한다.
MainWindow에 믹스인으로 섞인다. 위젯/상태(self.xxx)와 컨트롤러(self.ctrl)는
MainWindow가 들고 있으며, 이 모듈의 메서드는 self를 통해 접근한다.
"""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .formatters import _fmt_gib, _fmt_int, _fmt_num, _fmt_pct
from .sparkline import Sparkline
from .status_cards import (
    COLOR_DECODE, COLOR_PREFILL, COLOR_SSD, COLOR_VRAM,
    make_gpu_card, make_host_card, make_metric_graph_card,
    make_slot_card,
)
from .ui_widgets import _set_button_icon
from .window_state import (
    _TABLE_DEFAULT_WIDTHS, _load_splitter_sizes, _load_table_widths,
    _save_splitter_sizes,
)

SPLITTER_SAVE_MS = 400   # 스플리터를 움직인 뒤 저장까지 기다리는 시간


class StatusPanelMixin:
    # -- 서버 상태 탭(기능 3) -----------------------------------------------
    def _build_status_tab(self) -> QWidget:
        """탭2 '서버 상태': 카드 대시보드(위) + 로그(아래, 스플리터)."""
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
        _set_button_icon(self.unload_btn, QStyle.StandardPixmap.SP_ArrowUp,
                         "모델 언로드")
        self.unload_btn.clicked.connect(self._on_unload)
        top.addWidget(self.unload_btn)
        web_btn = QPushButton("Basalt 웹 UI 열기")
        web_btn.setProperty("flat", "true")
        web_btn.setToolTip("기본 브라우저로 Basalt 웹 UI를 엽니다.")
        _set_button_icon(web_btn, QStyle.StandardPixmap.SP_ComputerIcon,
                         "Basalt 웹 UI 열기")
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

        # 2) 상단 4 KPI 카드(현재값 + 추세 그래프).
        metrics = QHBoxLayout()
        metrics.setSpacing(8)
        self._kpi: dict[str, tuple[QLabel, Sparkline]] = {}
        for key, title, tooltip, graph_tip, fixed_max, color, label in (
            ("decode", "디코드 속도", "현재 생성 속도(tok/s)",
             "최근 디코드 속도(tok/s) 추세", None, COLOR_DECODE, "디코드"),
            ("prefill", "프리필 속도", "프롬프트를 읽는 평균 속도(tok/s)",
             "최근 프리필 속도(tok/s) 추세", None, COLOR_PREFILL, "프리필"),
            ("vram", "익스퍼트 VRAM", "VRAM에 상주 중인 전문가 / 전체 전문가",
             "VRAM 상주 전문가 수 추세", None, COLOR_VRAM, "VRAM"),
            ("ssd", "SSD 전문가", "SSD에 있는 전문가 수",
             "SSD 전문가 수 추세", None, COLOR_SSD, "SSD"),
        ):
            box, value, graph = make_metric_graph_card(
                title, tooltip, graph_tip, fixed_max=fixed_max, color=color,
                label=label)
            self._kpi[key] = (value, graph)
            metrics.addWidget(box, 1)
        col.addLayout(metrics)

        # 3) 위아래 스플리터: 위 = 대시보드(스크롤), 아래 = 로그.
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)   # 한쪽이 0으로 눌려 사라지지 않게
        splitter.setHandleWidth(6)

        dash = QWidget()
        dash_col = QVBoxLayout(dash)
        dash_col.setContentsMargins(0, 0, 0, 0)
        dash_col.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner_col = QVBoxLayout(inner)
        inner_col.setSpacing(8)
        inner_col.setContentsMargins(2, 2, 2, 2)

        # 3a) GPU / 호스트 / 슬롯을 가로 한 줄에 나란히 둔다.
        #     GPU·슬롯이 여러 개면 각 칸 안에서 세로로 쌓인다.
        self._slot_summary = QLabel("엔진 정보 대기 중…")
        self._slot_summary.setProperty("strong", "true")
        inner_col.addWidget(self._slot_summary)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(8)

        self._gpu_cards: dict[int, dict] = {}
        self._gpu_container = QWidget()
        self._gpu_container.setMinimumWidth(260)
        gpu_col = QVBoxLayout(self._gpu_container)
        gpu_col.setContentsMargins(0, 0, 0, 0)
        gpu_col.setSpacing(8)
        self._gpu_placeholder = QLabel("GPU 정보 대기 중…")
        self._gpu_placeholder.setProperty("hint", "true")
        gpu_col.addWidget(self._gpu_placeholder)
        cards_row.addWidget(self._gpu_container, 2)

        self._host_card = make_host_card()
        self._host_card["box"].setMinimumWidth(230)
        cards_row.addWidget(self._host_card["box"], 1)

        self._slot_container = QWidget()
        self._slot_container.setMinimumWidth(260)
        slot_col = QVBoxLayout(self._slot_container)
        slot_col.setContentsMargins(0, 0, 0, 0)
        slot_col.setSpacing(8)
        self._slot_placeholder = QLabel("슬롯 정보 대기 중…")
        self._slot_placeholder.setProperty("hint", "true")
        slot_col.addWidget(self._slot_placeholder)
        self._slot_cards: dict[int, dict] = {}
        cards_row.addWidget(self._slot_container, 1)
        inner_col.addLayout(cards_row)

        # 3c) 요청 기록 표(유지)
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
        from .ui_widgets import _bold_header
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
        inner_col.addWidget(req_group)

        scroll.setWidget(inner)
        dash_col.addWidget(scroll, 1)
        splitter.addWidget(dash)

        log_box = self._build_log_panel()
        splitter.addWidget(log_box)
        # 저장한 높이 비율을 복원한다(기본 3:1).
        sizes = _load_splitter_sizes()
        if sizes:
            splitter.setSizes(sizes)
        else:
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 1)
        self._splitter = splitter
        # 움직임이 멈춘 뒤 한 번만 저장한다(드래그 내내 쓰지 않게).
        self._splitter_save_timer = QTimer(self)
        self._splitter_save_timer.setSingleShot(True)
        self._splitter_save_timer.setInterval(SPLITTER_SAVE_MS)
        self._splitter_save_timer.timeout.connect(self._save_splitter_state)
        splitter.splitterMoved.connect(lambda *_: self._splitter_save_timer.start())
        col.addWidget(splitter, 1)

        # 4) 푸터 줄: 최신 로그 티커 + 사용량 버튼(웹 UI 우측하단 #totals와 동일)
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.ticker_label = QLabel("로그: -")
        self.ticker_label.setProperty("hint", "true")
        self.ticker_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ticker_label.setToolTip(
            f"클릭하면 로그로 이동합니다\n로그 파일: {self._log_file_path}")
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

    # -- 연결/웹 UI 보조 -----------------------------------------------------
    def _apply_api_key(self):
        """입력한 API 키로 스트림을 다시 연결한다."""
        key = self.api_key_edit.text().strip()
        host, port = self._status_host_port()
        self.conn_label.setText("연결: 다시 연결 중…")
        self.ctrl.stop_streams()
        self.ctrl.state_stream(host, port, key)
        self.ctrl.log_stream(host, port, key)

    def _status_host_port(self) -> tuple[str, int]:
        """스트림 연결 대상 주소: 마지막으로 확인한 서버 주소를 쓴다."""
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
                f"브라우저를 열지 못했습니다. 직접 접속: {url}", 8000)

    def set_stream_addr(self, host: str, port: int):
        """로드/확인으로 확정된 서버 주소를 기억한다(스트림 시작 전)."""
        self._server_host = str(host or "127.0.0.1")
        try:
            self._server_port = int(port)
        except (TypeError, ValueError):
            self._server_port = 8080

    def start_streams(self):
        """스트림 수신을 시작한다(최초 로드 후 호출)."""
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        if not self.ctrl.state_stream(host, port, key):
            self.conn_label.setText("연결: 수신 중")
        self.ctrl.log_stream(host, port, key)

    def _on_unload(self):
        """언로드 버튼: 로드된 모델을 내린다."""
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        self.unload_btn.setEnabled(False)
        self.unload_btn.setText("언로딩 중…")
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
        # 서버가 키를 요구할 때만 API 키 칸을 보여준다.
        if "API 키 필요" in text or text.startswith("인증 오류 401"):
            self.api_key_edit.setVisible(True)
            self.api_key_edit.setFocus()
        self.conn_label.setText(f"연결: {text}")

    def _save_splitter_state(self):
        if getattr(self, "_splitter", None) is not None:
            _save_splitter_sizes(self._splitter.sizes())

    # -- 탭 전환 -------------------------------------------------------------
    def _on_main_tab_changed(self, index: int):
        # 탭2로 돌아오면 숨겨진 동안 쌓인 데이터로 무거운 위젯을 한 번에 채운다.
        if index == 1:
            self._refresh_log_view()
            self._render_state(self._last_state, force=True)

    def _show_log_tab(self):
        """푸터 로그 티커를 클릭하면 로그 영역으로 포커스를 보낸다."""
        if self.tabs is not None:
            self.tabs.setCurrentIndex(1)
        if hasattr(self, "log_text"):
            self.log_text.setFocus()

    def eventFilter(self, obj, event):
        if (obj is getattr(self, "ticker_label", None)
                and event.type() == QEvent.Type.MouseButtonPress):
            self._show_log_tab()
            return True
        return super().eventFilter(obj, event)

    # -- 렌더링 ---------------------------------------------------------------
    def _on_state_update(self, data: dict):
        if not isinstance(data, dict):
            return
        self._last_state = data
        self.conn_label.setText("연결: 수신 중")
        visible = self.tabs is not None and self.tabs.currentIndex() == 1
        self._render_state(data, force=visible)
        self._render_log_ticker_latest()

    def _render_state(self, data: dict, force: bool):
        """상태 JSON으로 상단 라벨·그래프를 채우고(보일 때) 카드/표도 채운다."""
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

        # KPI: 현재값 + 추세 그래프(탭이 숨어 있어도 그래프 데이터는 쌓인다).
        tok_s = live.get("tok_s")
        prefill = live.get("prefill_tok_s_mean")
        spill = engine.get("spill") or {}
        value, graph = self._kpi["decode"]
        value.setText(f"{_fmt_num(tok_s)} tok/s")
        graph.push(tok_s if isinstance(tok_s, (int, float)) else None)
        value, graph = self._kpi["prefill"]
        value.setText(f"{_fmt_num(prefill)} tok/s")
        graph.push(prefill if isinstance(prefill, (int, float)) else None)
        expert_slots = engine.get("expert_slots")
        total_experts = spill.get("total")
        value, graph = self._kpi["vram"]
        value.setText(f"{_fmt_int(expert_slots)} / {_fmt_int(total_experts)}")
        graph.push(expert_slots if isinstance(expert_slots, (int, float)) else None)
        value, graph = self._kpi["ssd"]
        value.setText(_fmt_int(spill.get("experts")))
        graph.push(spill.get("experts")
                   if isinstance(spill.get("experts"), (int, float)) else None)

        # 누계(웹 UI의 사용량 버튼과 동일하게 버튼 글귀/툴팁으로 표시)
        self._update_totals_button(totals)

        if not force:
            return  # 탭2가 안 보이면 무거운 위젯은 건너뛴다(라벨/그래프만)

        self._render_hardware(data.get("hardware") or {},
                              data.get("hardware_static") or {})
        self._render_slots(data.get("slots") or [], engine, live)
        self._render_requests(data.get("requests") or [])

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

    def _ensure_gpu_cards(self, hw: dict, hw_static: dict):
        """GPU 수가 바뀌었을 때만 카드를 만들고 재활용한다."""
        names = {}
        for g in (hw_static or {}).get("gpus") or []:
            if isinstance(g, dict):
                names[g.get("index")] = g.get("name")
        keys = [g.get("index") for g in hw.get("gpus") or []
                if isinstance(g, dict) and g.get("index") is not None]
        if set(keys) != set(self._gpu_cards):
            for card in self._gpu_cards.values():
                card["box"].setParent(None)
                card["box"].deleteLater()
            self._gpu_cards = {}
            for key in keys:
                title = f"GPU {key} · {names.get(key) or '-'}"
                self._gpu_cards[key] = make_gpu_card(title)
                self._gpu_container.layout().addWidget(
                    self._gpu_cards[key]["box"])
        self._gpu_placeholder.setVisible(not self._gpu_cards)

    def _render_hardware(self, hw: dict, hw_static: dict):
        """GPU/호스트 카드에 실시간 사용량과 그래프를 채운다."""
        if not isinstance(hw, dict):
            return
        self._ensure_gpu_cards(hw, hw_static)
        for gpu in hw.get("gpus") or []:
            if not isinstance(gpu, dict):
                continue
            card = self._gpu_cards.get(gpu.get("index"))
            if card is None:
                continue
            mem_used = gpu.get("mem_used")
            mem_total = gpu.get("mem_total")
            mem_pct = None
            try:
                if mem_total:
                    mem_pct = float(mem_used or 0) / float(mem_total) * 100
            except (TypeError, ZeroDivisionError, ValueError):
                mem_pct = None
            card["util"].setText(f"{_fmt_int(gpu.get('util'))}%")
            card["temp"].setText(f"{_fmt_int(gpu.get('temp'))}°C")
            card["power"].setText(f"{_fmt_num(gpu.get('power'))}/"
                                 f"{_fmt_num(gpu.get('power_limit'))} W")
            card["mem"].setText(f"{_fmt_gib(mem_used)}/{_fmt_gib(mem_total)} GiB"
                                + (f" ({mem_pct:.0f}%)" if mem_pct is not None else ""))
            card["bw"].setText(f"↓{_fmt_num(gpu.get('pcie_rx_mb'))} "
                               f"↑{_fmt_num(gpu.get('pcie_tx_mb'))} MB/s")
            parts = gpu.get("vram_parts") or {}
            note = f"SM {_fmt_int(gpu.get('sm_clock'))}MHz"
            if gpu.get("throttle"):
                note += f" · 스로틀링 {gpu['throttle']}"
            if parts:
                note += (f" · 전문가 {_fmt_gib(parts.get('experts'))}"
                         f" / KV {_fmt_gib(parts.get('kv'))}"
                         f" / 기타 {_fmt_gib(parts.get('other'))} GiB")
            card["note"].setText(note)
            card["util_graph"].push(gpu.get("util")
                                   if isinstance(gpu.get("util"), (int, float)) else None)
            card["mem_graph"].push(mem_pct)

        host = self._host_card
        ram_used, ram_total = hw.get("ram_used"), hw.get("ram_total")
        ram_pct = None
        try:
            if ram_total:
                ram_pct = float(ram_used or 0) / float(ram_total) * 100
        except (TypeError, ZeroDivisionError, ValueError):
            ram_pct = None
        host["cpu"].setText(f"{_fmt_int(hw.get('cpu'))}%")
        host["ram"].setText(f"{_fmt_gib(ram_used)}/{_fmt_gib(ram_total)} GiB"
                            + (f" ({ram_pct:.0f}%)" if ram_pct is not None else ""))
        host["disk"].setText(f"{_fmt_num(hw.get('disk_read_mb'))} MB/s")
        host["cpu_graph"].push(hw.get("cpu")
                               if isinstance(hw.get("cpu"), (int, float)) else None)
        host["ram_graph"].push(ram_pct)
        names = ", ".join(
            str(g.get("name") or "-")
            for g in (hw_static or {}).get("gpus") or [] if isinstance(g, dict)
        ) or "-"
        host["header"].setText(
            f"GPU: {names} · 드라이버 {(hw_static or {}).get('driver') or '-'} · "
            f"CUDA {(hw_static or {}).get('cuda') or '-'} · "
            f"CPU {(hw_static or {}).get('cpu_name') or '-'} "
            f"({_fmt_int((hw_static or {}).get('cores'))}코어/"
            f"{_fmt_int((hw_static or {}).get('threads'))}스레드)")

    def _render_slots(self, slots: list, engine: dict, live: dict):
        """슬롯별 카드(상태/컨텍스트/속도/채택/히트 + 속도 그래프)."""
        rows = [s for s in slots if isinstance(s, dict)]
        keys = [s.get("id") for s in rows if s.get("id") is not None]
        if set(keys) != set(self._slot_cards):
            for card in self._slot_cards.values():
                card["box"].setParent(None)
                card["box"].deleteLater()
            self._slot_cards = {}
        container = self._slot_container.layout()
        for key in keys:
            if key not in self._slot_cards:
                card = make_slot_card()
                self._slot_cards[key] = card
                container.addWidget(card["box"])
        self._slot_placeholder.setVisible(not self._slot_cards)
        live_slots = live.get("slots") or {}
        # 엔진 요약은 카드 위에 작은 한 줄로 남긴다.
        self._slot_summary.setText(
            f"엔진: {engine.get('model') or '-'} v{engine.get('version') or '-'} · "
            f"컨텍스트 한도 {_fmt_int(engine.get('max_context'))} · "
            f"슬롯 {_fmt_int(live_slots.get('active'))}/"
            f"{_fmt_int(live_slots.get('total'))} 활성 · "
            f"대기열 {_fmt_int(live_slots.get('queue_depth'))} · "
            f"단계 {live.get('phase') or '-'}")
        for s in rows:
            card = self._slot_cards.get(s.get("id"))
            if card is None:
                continue
            state = str(s.get("state") or "-")
            used, n_ctx = s.get("ctx_used"), s.get("n_ctx")
            pct = ""
            try:
                pct = (f" ({int(float(used or 0) / max(1, int(n_ctx or 1)) * 100)}%)")
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            accepted, offered = s.get("drafts_accepted"), s.get("drafts_offered")
            draft_pct = ""
            try:
                if offered:
                    draft_pct = (f" ({int(float(accepted or 0) / float(offered) * 100)}%)")
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            card["header"].setText(
                f"슬롯 {_fmt_int(s.get('id'))} · "
                f"{self._SLOT_STATE_KO.get(state, state)}"
                + (" · 생성 중" if s.get("is_processing") else ""))
            card["state"].setText(self._SLOT_STATE_KO.get(state, state))
            card["ctx"].setText(f"{_fmt_int(used)} / {_fmt_int(n_ctx)}{pct}")
            card["speed"].setText(_fmt_num(s.get("tok_s")))
            card["draft"].setText(f"{_fmt_int(accepted)}/{_fmt_int(offered)}{draft_pct}")
            card["hit"].setText(_fmt_pct((s.get("hit") or {}).get("vram")))
            card["graph"].push(s.get("tok_s")
                               if isinstance(s.get("tok_s"), (int, float)) else None)