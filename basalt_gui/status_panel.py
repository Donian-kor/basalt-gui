"""Basalt 설정 도우미 - 서버 상태 대시보드 탭.

지표·GPU·슬롯을 '카드 + 미니 그래프'로 보여주고, 로그는 아래쪽 QSplitter로
배치해 상태와 로그 사이 높이를 사용자가 조절하게 한다.
MainWindow에 믹스인으로 섞인다. 위젯/상태(self.xxx)와 컨트롤러(self.ctrl)는
MainWindow가 들고 있으며, 이 모듈의 메서드는 self를 통해 접근한다.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .dashboard_widgets import (
    HardwareBoard,
    RequestList,
    SlotTiles,
    add_card_action,
    make_section_card,
    queue_tone,
    repolish,
    set_meter,
)
from .formatters import _big, _fmt_gib, _fmt_int, _fmt_num, _fmt_pct, _usd
from .status_cards import make_metric_card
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
        page.setObjectName("statusPage")
        col = QVBoxLayout(page)
        col.setContentsMargins(12, 10, 12, 8)
        col.setSpacing(8)

        # 1) 상단 제어 헤더(Stitch Light): 상태 배지·버전·모델·주소·주요 동작을 한 줄에 모은다.
        connection_box = QFrame()
        connection_box.setProperty("dashboardHeader", "true")
        connection_col = QVBoxLayout(connection_box)
        connection_col.setContentsMargins(14, 8, 14, 10)
        connection_col.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.conn_label = QLabel("연결: 대기 중")
        self.conn_label.setObjectName("connBadge")
        self.conn_label.setProperty("state", "checking")
        top.addWidget(self.conn_label)
        self._version_chip = QLabel("Basalt -")
        self._version_chip.setProperty("chip", "true")
        self._version_chip.setAccessibleName("현재 Basalt 버전")
        top.addWidget(self._version_chip)
        self.model_label = QLabel("모델: -")
        self.model_label.setProperty("heroModel", "true")
        top.addWidget(self.model_label)
        top.addStretch(1)
        divider = QFrame()
        divider.setProperty("divider", "true")
        divider.setFixedWidth(1)
        top.addWidget(divider)
        refresh_btn = QPushButton()
        refresh_btn.setProperty("flat", "true")
        _set_button_icon(refresh_btn, QStyle.StandardPixmap.SP_BrowserReload,
                         "서버 상태 다시 확인", icon_only=True)
        refresh_btn.clicked.connect(lambda: self._on_check(True))
        top.addWidget(refresh_btn)
        settings_btn = QPushButton()
        settings_btn.setProperty("flat", "true")
        _set_button_icon(settings_btn,
                         QStyle.StandardPixmap.SP_FileDialogDetailedView,
                         "설정 탭으로 이동", icon_only=True)
        settings_btn.clicked.connect(
            lambda: self.tabs.setCurrentIndex(0) if self.tabs is not None else None)
        top.addWidget(settings_btn)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("API 키")
        self.api_key_edit.setProperty("heroInput", "true")
        self.api_key_edit.setMaximumWidth(170)
        self.api_key_edit.setToolTip("서버가 API 키를 요구할 때만 입력합니다.\n"
                                     "입력 후 Enter를 누르면 스트림을 다시 연결합니다.")
        self.api_key_edit.returnPressed.connect(self._apply_api_key)
        self.api_key_edit.setVisible(False)
        top.addWidget(self.api_key_edit)
        connection_col.addLayout(top)
        # 엔진 요약은 둘째 줄 전체 폭에 표시해 좁은 창에서도 밀려 사라지지 않는다.
        self.engine_info_label = QLabel("엔진 정보 대기 중…")
        self.engine_info_label.setProperty("heroHint", "true")
        connection_col.addWidget(self.engine_info_label)
        col.addWidget(connection_box)

        # 2) 상단 4 KPI 카드: 대시보드의 핵심 질문(얼마나 빠른가·컨텍스트가 찼는가)에
        #    바로 답하는 지표만 큰 숫자로 둔다. 톤으로 네 지표를 빠르게 구분한다.
        metrics = QHBoxLayout()
        metrics.setSpacing(12)
        self._kpi: dict[str, QLabel] = {}
        self._kpi_captions: dict[str, QLabel] = {}
        self._kpi_graphs: dict = {}
        for key, title, tooltip, tone, caption, spark_color, use_progress in (
            ("decode", "디코드 속도", "현재 생성 속도(tok/s)",
             "sky", "현재 생성 중", "#0284C7", False),
            ("prefill", "프리필 속도", "프롬프트를 읽는 평균 속도(tok/s)",
             "green", "프롬프트 읽기", "#15803D", False),
            ("ttft", "첫토큰 (TTFT)", "요청 처리 시작 후 첫 토큰까지 걸린 시간(초)",
             "slate", "첫 응답까지", None, False),
            ("context", "컨텍스트 사용량", "현재 컨텍스트 사용량 / 최대값",
             "amber", "사용량 / 최대값", None, True),
        ):
            box, value, spark, bar = make_metric_card(
                title, tooltip, tone, caption, spark_color=spark_color,
                progress=use_progress)
            box.setAccessibleName(title)
            self._kpi[key] = value
            caption_label = box.findChild(QLabel, "kpiCaption")
            if caption_label is not None:
                self._kpi_captions[key] = caption_label
            if spark is not None:
                self._kpi_graphs[key] = spark
            if bar is not None:
                self._kpi_context_bar = bar
                bar.setProperty("tone", "amber")
            metrics.addWidget(box, 1)
        col.addLayout(metrics)

        # 2b) 보조 지표 스트립: 의미가 같은 것끼리(메모리·요청·누적 사용량) 묶고
        #     그룹 사이에 구분선을 넣어 7개 숫자가 한 덩어리로 보이지 않게 한다.
        strip = QFrame()
        strip.setProperty("summaryStrip", "true")
        strip_lay = QHBoxLayout(strip)
        strip_lay.setContentsMargins(16, 10, 16, 10)
        strip_lay.setSpacing(18)

        def _summary_group(title_text: str, specs):
            group = QWidget()
            group_col = QVBoxLayout(group)
            group_col.setContentsMargins(0, 0, 0, 0)
            group_col.setSpacing(4)
            title_label = QLabel(title_text)
            title_label.setProperty("summaryGroup", "true")
            group_col.addWidget(title_label)
            row = QHBoxLayout()
            row.setSpacing(20)
            values = {}
            for key, caption_text in specs:
                item = QWidget()
                item_col = QVBoxLayout(item)
                item_col.setContentsMargins(0, 0, 0, 0)
                item_col.setSpacing(1)
                cap = QLabel(caption_text)
                cap.setProperty("summaryLabel", "true")
                item_col.addWidget(cap)
                val = QLabel("-")
                val.setProperty("summaryValue", "true")
                item_col.addWidget(val)
                row.addWidget(item, 1)
                values[key] = val
            group_col.addLayout(row)
            return group, values

        def _summary_divider():
            line = QFrame()
            line.setProperty("divider", "true")
            line.setFixedWidth(1)
            return line

        mem_group, mem = _summary_group(
            "메모리", [("vram", "전문가 VRAM"), ("ssd", "SSD 전문가"),
                      ("conversation", "대화 캐시")])
        req_group, req = _summary_group(
            "요청", [("active", "활성 슬롯"), ("queue", "대기열")])
        use_group, use = _summary_group(
            "누적 사용량", [("tokens", "누적 토큰"), ("cost", "누적 비용")])
        for group in (mem_group, req_group, use_group):
            strip_lay.addWidget(group, 2 if group is mem_group else 1)
        strip_lay.insertWidget(1, _summary_divider())
        strip_lay.insertWidget(3, _summary_divider())
        self._summary_vram = mem["vram"]
        self._summary_ssd = mem["ssd"]
        self._summary_conversation = mem["conversation"]
        self._summary_active = req["active"]
        self._summary_queue = req["queue"]
        self._summary_tokens = use["tokens"]
        self._summary_cost = use["cost"]
        col.addWidget(strip)

        # 3) 위아래 스플리터: 위 = 대시보드(스크롤), 아래 = 로그.
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)   # 한쪽이 0으로 눌려 사라지지 않게
        splitter.setHandleWidth(6)

        dash = QWidget()
        dash.setObjectName("dashboardViewport")
        dash_col = QVBoxLayout(dash)
        dash_col.setContentsMargins(0, 0, 0, 0)
        dash_col.setSpacing(6)
        scroll = QScrollArea()
        scroll.setObjectName("statusScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner.setObjectName("dashboardContent")
        inner_col = QVBoxLayout(inner)
        inner_col.setSpacing(5)
        inner_col.setContentsMargins(2, 2, 2, 2)

        # 3a) 표 카드 헬퍼(Stitch Light 섹션 카드: 제목 + 오른쪽 힌트 + 표).
        from .ui_widgets import _bold_header

        def _make_table(headers, widths_key: str):
            table = QTableWidget(0, len(headers))
            table.setHorizontalHeaderLabels(headers)
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
            table.setAlternatingRowColors(True)
            table.verticalHeader().setVisible(False)
            table.verticalHeader().setDefaultSectionSize(26)
            table.horizontalHeader().setFixedHeight(28)
            header = table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            header.setStretchLastSection(False)
            _bold_header(header)
            widths = (_load_table_widths().get(widths_key)
                      or _TABLE_DEFAULT_WIDTHS[widths_key])
            for _c, _px in enumerate(widths):
                table.setColumnWidth(_c, _px)
            header.sectionResized.connect(self._on_table_resized)
            return table

        # 3b) 슬롯 카드: 슬롯 타일이 기본 화면이고, 자세한 표는 '상세 표 보기'로 펼친다.
        def _detail_toggle(title: str, table: QTableWidget) -> QPushButton:
            btn = QPushButton("상세 표 보기")
            btn.setProperty("flat", "true")
            btn.setCheckable(True)
            btn.setToolTip(title + "의 자세한 표를 펼치거나 숨깁니다.")
            btn.toggled.connect(
                lambda on: (table.setVisible(on),
                            btn.setText("상세 표 숨기기" if on else "상세 표 보기")))
            return btn

        slots_card, slots_col, self._slots_total_label = make_section_card(
            "슬롯", "총 0개")
        self._slot_tiles = SlotTiles()
        slots_col.addWidget(self._slot_tiles)
        self.slots_table = _make_table(
            ["슬롯", "상태", "생성 중", "컨텍스트", "출력 토큰",
             "tok/s", "MTP (수락/제안)", "전문가 VRAM 적중"], "slots")
        self.slots_table.setAccessibleName("슬롯 상세 표")
        hit_header = self.slots_table.horizontalHeaderItem(7)
        if hit_header is not None:
            hit_header.setToolTip(
                "라우팅된 전문가 조회 중 VRAM에서 처리된 비율입니다.\n"
                "MTP 초안 채택률(MTP 열)과는 별개입니다.")
        if self.slots_table.columnWidth(7) < 150:
            self.slots_table.setColumnWidth(7, 150)  # 긴 헤더가 잘리지 않게 최소 확보
        # 슬롯 표는 행 높이와 최대 높이를 낮춰 카드 세로 공간을 절반 정도로 줄인다(3행만 보이고 나머지는 스크롤).
        self.slots_table.verticalHeader().setDefaultSectionSize(25)
        self.slots_table.horizontalHeader().setFixedHeight(28)
        self.slots_table.setFixedHeight(28 + 25 * 2)
        slots_col.addWidget(self.slots_table)
        self.slots_table.setVisible(False)
        self._slots_detail_btn = _detail_toggle("슬롯", self.slots_table)
        add_card_action(slots_card, self._slots_detail_btn)
        inner_col.addWidget(slots_card)

        # 3c) 하드웨어 카드: GPU 중심 보드(기본) + 자세한 표(접힘).
        hw_card, hw_col, self._hw_hint = make_section_card(
            "하드웨어", "1초마다 갱신")
        self._hw_board = HardwareBoard()
        hw_col.addWidget(self._hw_board)
        self.hw_table = _make_table(
            ["기기", "사용량", "온도", "전력", "메모리", "대역폭", "비고"], "hw")
        self.hw_table.setAccessibleName("하드웨어 상세 표")
        # 하드웨어 표는 행 수만큼만 높이를 잡아 아래쪽 빈 여백을 줄인다(최대 5행).
        self.hw_table.setFixedHeight(28 + 26 * 2 + 14)
        hw_col.addWidget(self.hw_table)
        self.hw_table.setVisible(False)
        self._hw_detail_btn = _detail_toggle("하드웨어", self.hw_table)
        add_card_action(hw_card, self._hw_detail_btn)
        inner_col.addWidget(hw_card)

        # 3d) 최근 요청 카드: 요약 행이 기본이고, 자세한 표는 '상세 표 보기'로 펼친다.
        req_card, req_col, self._req_hint = make_section_card(
            "최근 요청", "최근 5건")
        req_card.setSizePolicy(QSizePolicy.Policy.Preferred,
                               QSizePolicy.Policy.Fixed)
        self._req_list = RequestList()
        req_col.addWidget(self._req_list)
        self.req_table = _make_table(
            ["id", "엔드포인트", "슬롯", "소요", "프롬프트", "출력", "속도",
             "첫토큰 (TTFT)", "재사용", "읽기 속도", "전문가 적중", "MTP"], "req")
        ttft_header = self.req_table.horizontalHeaderItem(7)
        if ttft_header is not None:
            ttft_header.setToolTip(
                "요청 처리를 시작한 뒤 모델이 첫 토큰을 만든 시간(초).\n"
                "프롬프트 읽기와 준비 시간이 포함됩니다.")
        if self.req_table.columnWidth(7) < 125:
            self.req_table.setColumnWidth(7, 125)  # 헤더가 잘리지 않게 최소 확보
        # 0.9.0: 요청별 재사용·읽기 속도·전문가 적중·드래프트 열의 의미를 툴팁으로 알린다.
        for _c, _tip in (
            (8, "프롬프트 캐시에서 재사용한 토큰 수(다시 읽지 않은 부분)."),
            (9, "순수 프롬프트 읽기 속도(재사용분 제외, tok/s)."),
            (10, "라우팅된 전문가 조회 중 VRAM에서 처리된 비율."),
            (11, "MTP 초안 수락/제안 수."),
        ):
            _h = self.req_table.horizontalHeaderItem(_c)
            if _h is not None:
                _h.setToolTip(_tip)
        # 헤더 + 최대 5행(26px) 높이로 고정 → 5행 초과분은 세로 스크롤
        self.req_table.setFixedHeight(28 + 5 * 26)
        self.req_table.setAccessibleName("최근 요청 기록")
        req_col.addWidget(self.req_table, 1)
        self.req_table.setVisible(False)
        self._req_detail_btn = _detail_toggle("최근 요청", self.req_table)
        add_card_action(req_card, self._req_detail_btn)
        inner_col.addWidget(req_card)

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
        # 창이 작으면 저장된 비율대로 나눠도 대시보드가 눌린다. 첫 배치 때 한 번만 보정한다.
        self._splitter_fitted = False
        splitter.installEventFilter(self)
        # 움직임이 멈춘 뒤 한 번만 저장한다(드래그 내내 쓰지 않게).
        self._splitter_save_timer = QTimer(self)
        self._splitter_save_timer.setSingleShot(True)
        self._splitter_save_timer.setInterval(SPLITTER_SAVE_MS)
        self._splitter_save_timer.timeout.connect(self._save_splitter_state)
        splitter.splitterMoved.connect(lambda *_: self._splitter_save_timer.start())
        col.addWidget(splitter, 1)

        # 4) 푸터 줄: 사용량 버튼만 둔다(최신 로그 한 줄 티커는 로그 패널이 있어 제거).
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch(1)
        self.totals_btn = QPushButton("사용량")
        self.totals_btn.setProperty("flat", "true")
        self.totals_btn.setToolTip("가격 및 누계")
        self.totals_btn.clicked.connect(self._open_pricing)
        footer.addWidget(self.totals_btn)
        col.addLayout(footer)

        self._last_state: dict = {}
        return page

    # -- 연결/웹 UI 보조 -----------------------------------------------------
    def _set_connection_status(self, text: str, state: str = "checking"):
        """연결 문구와 배지 색을 함께 갱신한다(ok/checking/down)."""
        self.conn_label.setText(text)
        if self.conn_label.property("state") == state:
            return
        self.conn_label.setProperty("state", state)
        style = self.conn_label.style()
        style.unpolish(self.conn_label)
        style.polish(self.conn_label)

    def _apply_api_key(self):
        """입력한 API 키로 스트림을 다시 연결한다."""
        key = self.api_key_edit.text().strip()
        host, port = self._status_host_port()
        self._set_connection_status("연결: 다시 연결 중…")
        self.ctrl.stop_streams()
        self.ctrl.state_stream(host, port, key)
        self.ctrl.log_stream(host, port, key)

    def _web_split_host_port(self):
        """폼의 웹 포트 분리가 켜져 있으면 (웹 주소, 웹 포트), 아니면 None.

        0.8.0부터 웹 페이지·상태 스트림·모델 제어는 웹 리스너로 가고
        API(/v1 등)는 원래 포트로 간다. GUI의 스트림/언로드/가격은 웹 쪽이다.
        """
        inputs = getattr(self, "inputs", {}) or {}
        w = inputs.get(("server", "web-port"))
        web_port = 0
        if isinstance(w, QSpinBox):
            web_port = w.value()
        elif isinstance(w, QLineEdit):
            try:
                web_port = int(w.text().strip())
            except ValueError:
                web_port = 0
        if web_port <= 0:
            return None
        web_host = "127.0.0.1"
        wh = inputs.get(("server", "web-host"))
        if isinstance(wh, QLineEdit):
            t = wh.text().strip()
            if t:
                web_host = t
        return web_host, int(web_port)

    def _status_host_port(self) -> tuple[str, int]:
        """스트림 연결 대상 주소: 웹 포트 분리가 있으면 웹 주소, 없으면 마지막 확인 주소."""
        split = self._web_split_host_port()
        if split is not None:
            return split
        return self._server_host or "127.0.0.1", int(self._server_port or 8080)

    def _web_ui_url(self) -> str:
        """웹 UI 주소: 폼에 현재 입력된 호스트/포트를 쓰고, 없으면 기본값."""
        host = "127.0.0.1"
        port = 8080
        inputs = getattr(self, "inputs", {}) or {}
        w = inputs.get(("server", "host"))
        if isinstance(w, QLineEdit):
            t = w.text().strip()
            if t:
                host = t
        w = inputs.get(("server", "port"))
        if isinstance(w, QSpinBox):
            port = w.value()
        elif isinstance(w, QLineEdit):
            try:
                port = int(w.text().strip())
            except ValueError:
                pass
        split_fn = getattr(self, "_web_split_host_port", None)
        split = split_fn() if callable(split_fn) else None
        if split is not None:
            host, port = split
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
        # 워커 개체가 살아 있어도 실제 수신 중이 아닐 수 있으므로(재연결 대기 등)
        # 여기서 '수신 중'으로 덮어쓰지 않는다. 실제 수신/오류는 stream_status가 알린다.
        self.ctrl.state_stream(host, port, key)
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

    def _on_cache_clear(self):
        """캐시 비우기 버튼(설정 탭): 대화 캐시를 비운다(0.8.0 POST /v1/cache/clear)."""
        host, port = self._status_host_port()
        key = self.api_key_edit.text().strip()
        btn = getattr(self, "cache_btn", None)
        if btn is not None:
            btn.setEnabled(False)
            btn.setText("지우는 중…")
        self.ctrl.clear_cache(host, port, key)

    def _on_cache_cleared(self, payload):
        btn = getattr(self, "cache_btn", None)
        if btn is not None:
            btn.setEnabled(True)
            btn.setText("캐시 비우기")
        if isinstance(payload, dict):
            code = payload.get("code")
            self.statusBar().showMessage(
                "대화 캐시를 비웠습니다" if code == 200
                else f"캐시 비우기 응답: {payload.get('body') or payload}", 8000)

    def _restore_action_buttons(self):
        """언로드/캐시 비우기 버튼 복구 — 요청이 실패로 끝나도 다시 누를 수 있게 한다.

        성공 시그널(_on_unloaded/_on_cache_cleared)은 오지 않으므로 뷰의 오류 처리가 호출한다.
        """
        self.unload_btn.setEnabled(True)
        self.unload_btn.setText("언로드")
        btn = getattr(self, "cache_btn", None)
        if btn is not None:
            btn.setEnabled(True)
            btn.setText("캐시 비우기")

    def _on_stream_status(self, status: str):
        text = str(status or "")
        # 서버가 키를 요구할 때만 API 키 칸을 보여준다.
        if "API 키 필요" in text or text.startswith("인증 오류 401"):
            self.api_key_edit.setVisible(True)
            self.api_key_edit.setFocus()
        is_down = any(word in text for word in ("오류", "끊", "실패", "중단", "종료"))
        is_live = "수신" in text or "연결됨" in text
        state = "down" if is_down else ("ok" if is_live else "checking")
        self._set_connection_status(f"연결: {text}", state)

    def _save_splitter_state(self):
        if getattr(self, "_splitter", None) is not None:
            _save_splitter_sizes(self._splitter.sizes())

    # -- 탭 전환 -------------------------------------------------------------
    def _on_main_tab_changed(self, index: int):
        # 탭2로 돌아오면 숨겨진 동안 쌓인 데이터로 무거운 위젯을 한 번에 채운다.
        if index == 1:
            self._refresh_log_view()
            self._render_state(self._last_state, force=True)
        elif index == 2:
            # 벤치 탭: 실행 중에 models 폴더가 바뀌어도 실제 파일 목록을 다시 읽는다.
            refresh = getattr(self, "_refresh_bench_models", None)
            if callable(refresh):
                refresh()

    def eventFilter(self, obj, event):
        # 벤치 탭의 모델 콤보 팝업 갱신은 BenchPanelMixin.eventFilter가 담당한다
        # (MainWindow MRO상 그 다음으로 이 클래스가 받는다). 여기선 스플리터만 본다.
        if (obj is getattr(self, "_splitter", None)
                and event.type() == QEvent.Type.Resize):
            self._fit_status_splitter()
        return super().eventFilter(obj, event)

    def _fit_status_splitter(self):
        """대시보드가 로그에 밀려 안 보이면 한 번만 비율을 다시 나눈다.

        저장된 비율은 큰 창 기준이라, 작은 창에서 그대로 쓰면 위 칸이
        60px 남짓으로 눌려 카드가 잘린다. 그럴 때만 위 칸을 넉넉히 준다.
        """
        if getattr(self, "_splitter_fitted", True):
            return
        splitter = getattr(self, "_splitter", None)
        if splitter is None:
            return
        total = splitter.height()
        sizes = splitter.sizes()
        if total < 120 or len(sizes) != 2:
            return
        self._splitter_fitted = True
        # 카드 한 장(슬롯·호스트·GPU)이 읽히는 높이를 기준으로 잡는다.
        need = 300
        if sizes[0] >= min(need, int(total * 0.75)):
            return
        if total < 260:                     # 아주 낮은 창: 대시보드 우선
            give = max(60, int(total * 0.6))
        else:
            give = min(int(total * 0.72), total - 80)   # 로그도 한 줄은 보이게
        if give > sizes[0]:
            splitter.setSizes([give, total - give])

    # -- 렌더링 ---------------------------------------------------------------
    def _on_state_update(self, data: dict):
        if not isinstance(data, dict):
            return
        self._last_state = data
        self._set_connection_status("연결: 수신 중", "ok")
        # 서버 시작 시각(Unix 초)을 헤더 경과 시간에 반영한다.
        started = data.get("started")
        if isinstance(started, (int, float)) and not isinstance(started, bool) and started > 0:
            self._server_started_at = float(started)
        if self._health_state == "ok":
            self._refresh_uptime_label()
        visible = self.tabs is not None and self.tabs.currentIndex() == 1
        self._render_state(data, force=visible)

    def _render_state(self, data: dict, force: bool):
        """상태 JSON으로 상단 라벨·그래프를 채우고(보일 때) 카드/표도 채운다."""
        if not isinstance(data, dict) or not data:
            return
        engine = data.get("engine") or {}
        live = data.get("live") or {}
        totals = data.get("totals") or {}
        models = data.get("models") or []

        # 모델 이름: models[]의 loaded 상태를 우선(0.9.0 다중 모델은 전부 나열), 없으면 engine.model
        loaded = [str(m.get("id") or "") for m in models
                  if isinstance(m, dict) and (m.get("status") or {}).get("value") == "loaded"]
        if loaded:
            shown = ", ".join(loaded[:2])
            if len(loaded) > 2:
                shown += f" 외 {len(loaded) - 2}"
        else:
            shown = str(engine.get("model") or "-")
        self.model_label.setText(f"모델: {shown} · v{engine.get('version') or '-'}")
        # 0.9.0: 모델별 상태·실행/대기/파킹 수치는 툴팁에 모아 보여준다.
        tips = []
        for m in models:
            if not isinstance(m, dict):
                continue
            st = (m.get("status") or {}).get("value") or "-"
            extra = []
            if m.get("running") is not None:
                extra.append(f"실행 {m['running']}")
            if m.get("queued"):
                extra.append(f"대기 {m['queued']}")
            if m.get("parked_mib"):
                extra.append(f"파킹 {m['parked_mib']} MiB")
            tips.append(f"{m.get('id') or '-'}: {st}"
                        + (f" ({', '.join(extra)})" if extra else ""))
        self.model_label.setToolTip("\n".join(tips))
        live_slots = live.get("slots") or {}
        # 0.9.0: KV 사용량(live.kv)과 선점된 슬롯 수(live.preempted)를 같은 줄에 덧붙인다.
        kv = live.get("kv") or {}
        kv_used, kv_cap = kv.get("used_tokens"), kv.get("capacity_tokens")
        kv_text = ""
        if isinstance(kv_used, (int, float)) and not isinstance(kv_used, bool):
            kv_text = (f" · KV {_fmt_int(kv_used)}"
                       + (f"/{_fmt_int(kv_cap)}" if isinstance(kv_cap, int) and not isinstance(kv_cap, bool) else ""))
        preempted = live.get("preempted")
        preempt_text = (f"선점 {int(preempted)}"
                        if isinstance(preempted, int) and not isinstance(preempted, bool) and preempted > 0 else "")
        # 슬롯 수·대기열은 바로 아래 요약 스트립과 겹치므로 헤더에는 컨텍스트·KV·단계만 둔다.
        engine_parts = [f"컨텍스트 {_fmt_int(engine.get('max_context'))} 토큰"]
        if kv_text:
            engine_parts.append(kv_text.replace(" · ", "", 1).strip())
        if preempt_text:
            engine_parts.append(preempt_text)
        engine_parts.append(f"단계 {live.get('phase') or '-'}")
        self.engine_info_label.setText(" · ".join(engine_parts))

        # KPI 4종: 디코드·프리필·첫토큰·컨텍스트(Stitch Light 순서).
        tok_s = live.get("tok_s")
        prefill = live.get("prefill_tok_s_mean")
        spill = engine.get("spill") or {}
        expert_slots = engine.get("expert_slots")
        total_experts = spill.get("total")
        self._kpi["decode"].setText(
            f"{_fmt_num(tok_s)} tok/s" if tok_s is not None else "-")
        self._kpi["prefill"].setText(
            f"{_fmt_num(prefill)} tok/s" if prefill is not None else "-")
        kpi_graphs = getattr(self, "_kpi_graphs", {}) or {}
        if "decode" in kpi_graphs:
            kpi_graphs["decode"].push(tok_s)
        if "prefill" in kpi_graphs:
            kpi_graphs["prefill"].push(prefill)

        # 첫토큰·컨텍스트는 활성 슬롯(없으면 첫 슬롯/최근 요청)에서 읽는다.
        slots_data = data.get("slots") or []
        active_slot = next(
            (s for s in slots_data
             if isinstance(s, dict) and s.get("is_processing")),
            next((s for s in slots_data if isinstance(s, dict)), {}))
        ttft = active_slot.get("ttft_s")
        if ttft is None:
            for req in reversed(data.get("requests") or []):
                if isinstance(req, dict) and req.get("ttft_s") is not None:
                    ttft = req.get("ttft_s")
                    break
        ctx_used = active_slot.get("ctx_used")
        ctx_max = active_slot.get("n_ctx") or engine.get("max_context")
        ctx_pct = 0
        try:
            if ctx_max:
                ctx_pct = max(0, min(100, round(float(ctx_used or 0)
                                                / float(ctx_max) * 100)))
        except (TypeError, ValueError, ZeroDivisionError):
            ctx_pct = 0
        self._kpi["ttft"].setText(f"{_fmt_num(ttft)}초" if ttft is not None else "-")
        # 컨텍스트 KPI는 큰 퍼센트 하나만 보여 주고, 실제 토큰 수는 캡션·툴팁에 둔다.
        if ctx_used is None or not ctx_max:
            self._kpi["context"].setText("-")
        else:
            self._kpi["context"].setText(f"{ctx_pct}%")
        context_caption = getattr(self, "_kpi_captions", {}).get("context")
        if context_caption is not None:
            if ctx_used is None or not ctx_max:
                context_caption.setText("사용량 / 최대값")
            else:
                context_caption.setText(
                    f"{_fmt_int(ctx_used)} / {_fmt_int(ctx_max)} 토큰")
        context_bar = getattr(self, "_kpi_context_bar", None)
        if context_bar is not None:
            set_meter(context_bar, ctx_pct)

        # 보조 스트립: 전문가 VRAM·SSD·활성 슬롯·대기열·누적 토큰·누적 비용.
        if hasattr(self, "_summary_vram"):
            vram_text = f"{_fmt_int(expert_slots)} / {_fmt_int(total_experts)}"
            vram_tip = "VRAM에 올라간 전문가 수 / 전체 전문가 수"
            try:
                if total_experts and expert_slots is not None:
                    vram_pct = round(float(expert_slots) / float(total_experts) * 100)
                    vram_text = f"{vram_text} ({vram_pct}%)"
                    vram_tip += f"\nVRAM 적재율: {vram_pct}%"
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            self._summary_vram.setText(vram_text)
            self._summary_vram.setToolTip(vram_tip)
            self._summary_ssd.setText(_fmt_int(spill.get("experts")))
            self._summary_ssd.setToolTip("VRAM에 다 올라가지 못해 SSD에서 읽는 전문가 수")
            self._summary_active.setText(
                f"{_fmt_int(live_slots.get('active'))}/"
                f"{_fmt_int(live_slots.get('total'))}")
            self._summary_active.setToolTip("지금 사용 중인 슬롯 / 전체 슬롯")
            queue_depth = live_slots.get("queue_depth")
            self._summary_queue.setText(_fmt_int(queue_depth))
            self._summary_queue.setToolTip("처리 순서를 기다리는 요청 수")
            repolish(self._summary_queue, "tone", queue_tone(queue_depth))
            if hasattr(self, "_summary_conversation"):
                # 0.9.0: 대화 캐시(파킹된 대화 수·보관 바이트)를 요약한다. 자세한 값은 툴팁에.
                conv = data.get("conversation") or {}
                parked, nbytes = conv.get("parked"), conv.get("bytes")
                if parked is None and nbytes is None:
                    self._summary_conversation.setText("-")
                    self._summary_conversation.setToolTip("대화 캐시 정보 없음")
                else:
                    text = f"{_fmt_int(parked)}개"
                    if nbytes is not None:
                        text += f" · {_fmt_gib(nbytes)} GiB"
                    self._summary_conversation.setText(text)
                    tips = []
                    for key, label in (("parked", "파킹된 대화"), ("bytes", "보관 바이트"),
                                       ("locked_mib", "페이지 잠금 MiB"),
                                       ("lock_skipped_mib", "잠금 건너뜀 MiB"),
                                       ("evictions", "내보냄"), ("refused", "RAM 거부")):
                        if conv.get(key) is not None:
                            tips.append(f"{label}: {conv[key]}")
                    self._summary_conversation.setToolTip("\n".join(tips))
            try:
                total_tokens = (float(totals.get("prompt") or 0)
                                + float(totals.get("written") or 0))
            except (TypeError, ValueError):
                total_tokens = 0
            # 큰 누적 숫자는 축약해 한눈에 읽고, 정확한 값은 툴팁에 남긴다.
            self._summary_tokens.setText(_big(total_tokens))
            self._summary_tokens.setToolTip(f"{_fmt_int(total_tokens)} 토큰")
            try:
                total_cost = float(totals.get("cost_usd") or 0)
            except (TypeError, ValueError):
                total_cost = 0
            self._summary_cost.setText(_usd(total_cost))

        # 누계(웹 UI의 사용량 버튼과 동일하게 버튼 글귀/툴팁으로 표시)
        self._update_totals_button(totals)

        if not force:
            return  # 탭2가 안 보이면 무거운 위젯은 건너뛴다(라벨/그래프만)

        self._render_hardware(data.get("hardware") or {},
                              data.get("hardware_static") or {})
        self._render_slots(data.get("slots") or [])
        self._render_requests(data.get("requests") or [])

    def _render_requests(self, requests: list):
        """최근 요청을 요약 행으로 보여 주고, 자세한 표도 함께 채운다."""
        rows = [r for r in requests if isinstance(r, dict)][:20]
        req_list = getattr(self, "_req_list", None)
        if req_list is not None:
            req_list.update_requests(requests)
        self.req_table.setRowCount(len(rows))
        self.req_table.setFixedHeight(28 + 26 * min(max(1, len(rows)), 5))
        # 카드 제목 옆에 건수와 평균 소요 시간을 요약한다(표를 읽기 전에 규모 파악).
        hint = getattr(self, "_req_hint", None)
        if hint is not None:
            durations = [float(r["duration_s"]) for r in rows
                         if isinstance(r.get("duration_s"), (int, float))
                         and not isinstance(r.get("duration_s"), bool)]
            if rows:
                avg = f" · 평균 {_fmt_num(sum(durations) / len(durations))}초" if durations else ""
                hint.setText(f"{len(rows)}건{avg}")
            else:
                hint.setText("기록 없음")
        for i, r in enumerate(rows):
            duration = r.get("duration_s")
            speed = r.get("decode_tok_s")
            # 0.9.0: 순수 읽기 속도 = (프롬프트 - 재사용) / 읽기 시간.
            read_tps = None
            try:
                given = float(r.get("prompt_tokens") or 0)
                held = float(r.get("reused") or 0)
                ms = float(r.get("prompt_ms") or 0)
                if ms > 0 and given - held >= 0:
                    read_tps = (given - held) / (ms / 1000)
            except (TypeError, ValueError):
                read_tps = None
            values = [
                str(r.get("id") or "-"),
                str(r.get("path") or "-"),
                _fmt_int(r.get("slot")),
                f"{_fmt_num(duration)}초" if duration is not None else "-",
                _fmt_int(r.get("prompt_tokens")),
                _fmt_int(r.get("output_tokens")),
                f"{_fmt_num(speed)} tok/s" if speed is not None else "-",
                _fmt_num(r.get("ttft_s")),
                _fmt_int(r.get("reused")),
                f"{_fmt_num(read_tps)} tok/s" if read_tps is not None else "-",
                _fmt_pct(r.get("hit_rate")),
                f"{_fmt_int(r.get('drafts_accepted'))}/{_fmt_int(r.get('drafts_offered'))}",
            ]
            for c, text in enumerate(values):
                item = self.req_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.req_table.setItem(i, c, item)
                else:
                    item.setText(text)
                # 텍스트(엔드포인트)는 왼쪽, 숫자는 오른쪽 정렬해 자리를 맞춘다.
                if c == 1:
                    align = Qt.AlignmentFlag.AlignLeft
                elif c in (0, 2):
                    align = Qt.AlignmentFlag.AlignHCenter
                else:
                    align = Qt.AlignmentFlag.AlignRight
                item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)

    # 슬롯 상태 영어→한글(웹 UI slotWord/WORD와 동일: 모르는 값은 원문 그대로).
    _SLOT_STATE_KO = {"idle": "대기", "processing": "생성 중",
                      "loading": "로딩", "prefill": "읽는 중",
                      "decode": "생성 중", "decoding": "생성 중",
                      "generated": "생성 중",
                      # 0.9.0: 배치 스케줄러가 KV 공간을 기다리며 슬롯을 선점한 상태.
                      "preempted": "선점됨", "asleep": "절전", "unloaded": "내려감"}

    def _render_hardware(self, hw: dict, hw_static: dict):
        """하드웨어 보드(GPU 중심 카드)와 자세한 표를 채운다."""
        if not isinstance(hw, dict):
            return
        board = getattr(self, "_hw_board", None)
        if board is not None:
            board.update_hardware(hw, hw_static if isinstance(hw_static, dict) else {})
        names = {}
        for g in (hw_static or {}).get("gpus") or []:
            if isinstance(g, dict):
                names[g.get("index")] = g.get("name")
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
                note += (f" · 전문가 {_fmt_gib(parts.get('experts'))}"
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
        self.hw_table.setFixedHeight(
            28 + 26 * min(max(1, len(rows)), 5) + 14)
        # 카드 힌트에 GPU 사용률·VRAM·CPU를 한 줄로 요약한다.
        hint = getattr(self, "_hw_hint", None)
        if hint is not None:
            parts = []
            gpus = [g for g in (hw.get("gpus") or []) if isinstance(g, dict)]
            if gpus:
                utils = [float(g["util"]) for g in gpus
                         if isinstance(g.get("util"), (int, float))
                         and not isinstance(g.get("util"), bool)]
                if utils:
                    parts.append(f"GPU 최대 {max(utils):.0f}%")
                used = sum(float(g.get("mem_used") or 0) for g in gpus)
                total = sum(float(g.get("mem_total") or 0) for g in gpus)
                if total > 0:
                    parts.append(f"VRAM {_fmt_gib(used)}/{_fmt_gib(total)} GiB")
                temps = [float(g["temp"]) for g in gpus
                         if isinstance(g.get("temp"), (int, float))
                         and not isinstance(g.get("temp"), bool)]
                if temps:
                    parts.append(f"최고 {max(temps):.0f}°C")
            if isinstance(hw.get("cpu"), (int, float)) and not isinstance(hw.get("cpu"), bool):
                parts.append(f"CPU {hw['cpu']:.0f}%")
            hint.setText(" · ".join(parts) if parts else "1초마다 갱신")
        for i, values in enumerate(rows):
            for c, text in enumerate(values):
                item = self.hw_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.hw_table.setItem(i, c, item)
                else:
                    item.setText(text)
                if c in (0, 6):
                    align = Qt.AlignmentFlag.AlignLeft
                else:
                    align = Qt.AlignmentFlag.AlignRight
                item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)

    def _render_slots(self, slots: list):
        """슬롯 표를 채운다(상태 배지 색 + tok/s 강조)."""
        rows = [s for s in slots if isinstance(s, dict)]
        self.slots_table.setRowCount(len(rows))
        # 보이는 행 수만큼만 높이를 잡아 빈 세로 공간을 만들지 않는다(최대 3행).
        self.slots_table.setFixedHeight(28 + 25 * min(max(1, len(rows)), 3))
        if hasattr(self, "_slots_total_label"):
            self._slots_total_label.setText(f"총 {len(rows)}개")
        tiles = getattr(self, "_slot_tiles", None)
        if tiles is not None:
            tiles.update_slots(rows, self._SLOT_STATE_KO)
        state_style = {
            "생성 중": ("#166534", "#DCFCE7"),
            "읽는 중": ("#92400E", "#FEF3C7"),
            "로딩": ("#1E40AF", "#DBEAFE"),
            "대기": ("#475569", "#F1F5F9"),
            "선점됨": ("#9A3412", "#FFEDD5"),
            "절전": ("#6B21A8", "#F3E8FF"),
        }
        for i, s in enumerate(rows):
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
            state_raw = str(s.get("state") or "-")
            state_ko = self._SLOT_STATE_KO.get(state_raw.strip().lower(), state_raw)
            values = [
                _fmt_int(s.get("id")),
                state_ko,
                "예" if s.get("is_processing") else "아니오",
                f"{_fmt_int(used)} / {_fmt_int(n_ctx)}{pct}",
                _fmt_int(s.get("generated")),
                _fmt_num(s.get("tok_s")),
                f"{_fmt_int(accepted)}/{_fmt_int(offered)}{draft_pct}",
                _fmt_pct((s.get("hit") or {}).get("vram")),
            ]
            for c, text in enumerate(values):
                item = self.slots_table.item(i, c)
                if item is None:
                    item = QTableWidgetItem(text)
                    self.slots_table.setItem(i, c, item)
                else:
                    item.setText(text)
                if c in (0, 1, 2):
                    align = Qt.AlignmentFlag.AlignHCenter
                else:
                    align = Qt.AlignmentFlag.AlignRight
                item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)
                if c == 1:
                    if state_ko in state_style:
                        fg, bg = state_style[state_ko]
                        item.setForeground(QBrush(QColor(fg)))
                        item.setBackground(QBrush(QColor(bg)))
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                    else:
                        # 셀을 재사용하므로 이전 상태의 배지 색·굵기를 지운다.
                        item.setData(Qt.ItemDataRole.ForegroundRole, None)
                        item.setData(Qt.ItemDataRole.BackgroundRole, None)
                        font = item.font()
                        font.setBold(False)
                        item.setFont(font)
                elif c == 5:
                    item.setForeground(QBrush(QColor("#0284C7")))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
