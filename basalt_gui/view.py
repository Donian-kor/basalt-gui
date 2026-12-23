"""Basalt 설정 도우미 - PySide6 뷰 + 앱 시작점.

초보자용: 모든 항목에 한글 설명(라벨에 마우스를 올리면)과 하드웨어에 맞는 추천값 버튼.
저장은 항상 백업 후 BOM 없는 UTF-8로(엔진이 BOM을 거부하는 문제 방지).
백업 목록 같은 디스크 I/O는 컨트롤러 Signal로 받고, 폼 값 계산만 모델 순수 함수를 쓴다.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import time
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import config_io
from .controller import Controller
from .status_panel import StatusPanelMixin
from .pricing_dialog import PricingMixin
from .bench_panel import BenchPanelMixin
from .log_panel import LogPanelMixin
from .ui_widgets import _set_button_icon
from .ui_styles import STYLESHEET
from .window_state import (
    _gui_log_path, _load_window_geometry,
    _save_table_widths, _save_window_geometry,
)
from .fields import (
    EXPERT_CACHE_PATH, FIELDS, KV_DISK_PATH, KV_POOL_PATH, LISTEN_FD_PATH, MODEL_PATH,
    PEER_RESERVE_PATH, PROFILE_PATH, SEED_PATH, SECTIONS, Field,
    _field_tooltip,
)


POLL_INTERVAL_MS = 2000              # 시작 후 헬스 폴링 간격
POLL_MAX_TICKS = 45                  # 2초 × 45 = 90초
# MACHINE_OPTIMAL 벤치마크를 측정한 기준 PC 사양(추천 문구에 표시한다).
REFERENCE_SPEC_TEXT = "Ryzen 5 9600 · RTX 5060 8GB · RAM 32GB"


def _kv_pool_value(text):
    """KV 풀 입력칸 글자를 설정값(True/'full'/토큰 수)으로 바꾼다(0.8.0 신설 항목)."""
    t = str(text or "").strip()
    low = t.lower()
    if low in ("on", "true"):
        return True
    if low == "full":
        return "full"
    if t.lstrip("-").isdigit():
        try:
            return int(t)
        except ValueError:
            return t
    return t


def _optional_int_value(text):
    """입력칸 글자를 ''(빈 값) | int | 글자 그대로 로 바꾼다(선택 숫자 항목 공통).

    빈 값은 호출부가 '항목 삭제'로 처리해 엔진 기본값을 쓰게 한다.
    """
    t = str(text or "").strip()
    if t.isdigit():
        try:
            return int(t)
        except ValueError:
            return t
    return t


def _expert_cache_value(text):
    """전문가 VRAM 캐시 입력칸 글자를 설정값(int 또는 'auto' 문자열)으로 바꾼다(0.8.0 신설 항목)."""
    return _optional_int_value(text)  # 'auto' 등은 그대로 보낸다(엔진이 N|auto를 받는다)


def _peer_reserve_value(text):
    """peer 예비 VRAM 입력칸 글자를 숫자 또는 카드별 숫자 목록으로 바꾼다(0.9.0 신설 항목).

    '1024' → 1024, '1024, 2048' → [1024, 2048]. 해석할 수 없으면 글자를 그대로 보낸다(서버가 검사).
    """
    t = str(text or "").strip()
    if not t:
        return ""
    parts = [p.strip() for p in t.split(",") if p.strip()]
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return t
    return nums[0] if len(nums) == 1 else nums

class MainWindow(PricingMixin, BenchPanelMixin, StatusPanelMixin, LogPanelMixin, QMainWindow):
    def __init__(self, controller: Controller, path: str):
        super().__init__()
        self.ctrl = controller
        self.path = path
        self.cfg: dict = {}
        self.inputs: dict[tuple, QWidget] = {}
        self._field_labels: dict[tuple, QLabel] = {}
        try:
            self._hardware: dict = config_io.detect_hardware()
        except Exception:  # noqa: BLE001 - 감지 실패 시 보수적으로 기준 PC가 아닌 것으로 본다
            self._hardware = {}
        # 로드 성공 전까지는 저장을 막는다(실패한 설정으로 덮어쓰기 방지).
        self.load_ok = False
        self._last_good_path = path
        self._orig_paths: set[tuple] = set()   # 로드된 파일에 원래 있던 경로들
        self.clamped: dict[tuple, object] = {}  # 범위 밖이라 자동 조정된 원래값
        self._unknown_combo: dict[tuple, str] = {}  # 선택지에 없던 콤보 값
        self._busy_ui = False
        self._close_after_save = False
        self._pending_after_save = None
        self._health_state = ""              # 마지막 헬스 결과(""/"ok"/"down"/...)
        self._server_started_at: float | None = None  # 서버 시작 시각(Unix 초), 상태 프레임의 started
        self._server_op: str | None = None   # "starting"/"stopping"/"restarting"
        self._model_combo: QComboBox | None = None
        self._model_packs: list[str] = []
        self._profile_combo: QComboBox | None = None
        self._profile_files: list[str] = []
        self._poll_left = 0
        self.start_btn: QPushButton | None = None
        self.stop_btn: QPushButton | None = None
        self.preset_btns: list[QPushButton] = []
        self.rec_btns: list[tuple[QPushButton, Field]] = []
        self.save_btn: QPushButton | None = None
        self.restore_btn: QPushButton | None = None
        self.bom_label: QLabel | None = None
        # 시작 요청 후 2초 간격 헬스 폴링(최대 90초). 시작 대기 중에만 돈다.
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_tick)
        # 서버 상태 탭(기능 3) 상태: 마지막으로 확인한 주소·누적 로그 버퍼.
        self._server_host: str | None = None
        self._server_port: int = 8080
        self._log_buffer: list[str] = []       # 탭2가 숨었을 때 쌓아 두는 로그 줄
        self._last_log_line: str = ""
        self._log_filter: str = "all"
        self._log_file_path: str = _gui_log_path()
        self._log_file_handle = None
        self._log_file_started: bool = False
        # 탭 위젯은 _build()에서 만든다. 시그널이 조립 중에 올 수도 있으니 미리 잡아 둔다.
        self.tabs: QTabWidget | None = None

        self.setWindowTitle("Basalt 설정 도우미")
        self.setMinimumSize(880, 560)
        self.resize(1180, 880)
        # 사용자가 조정한 창 크기·위치를 기억해 다음에 시작할 때 복원한다.
        geo = _load_window_geometry()
        if geo:
            self.restoreGeometry(geo)
        # 리사이즈/이동 후 0.8초 뒤 저장(강제 종료에도 크기가 lost되지 않게).
        self._geo_timer = QTimer(self)
        self._geo_timer.setSingleShot(True)
        self._geo_timer.setInterval(800)
        self._geo_timer.timeout.connect(self._save_window_state)
        # 표 열 너비는 드래그 후 0.4초 뒤 저장(조절한 상태를 껏다 켜도 유지).
        self._tables_ready = False
        self._table_width_timer = QTimer(self)
        self._table_width_timer.setSingleShot(True)
        self._table_width_timer.setInterval(400)
        self._table_width_timer.timeout.connect(self._save_table_widths_now)
        # 서버 경과 시간 표시: 30초마다 갱신(초 단위 표시가 아니라 분 단위라 충분).
        self._uptime_timer = QTimer(self)
        self._uptime_timer.setInterval(30000)
        self._uptime_timer.timeout.connect(self._refresh_uptime_label)

        self._build()
        self._tables_ready = True  # 빌드 중 폭 설정은 저장을(trigger)하지 않는다
        self._connect()
        self.ctrl.load()

    # -- UI 조립 ------------------------------------------------------------
    def _build(self):
        central = QWidget()
        self._build_settings_tab(central)
        # 메인 윈도우를 탭으로 감싼다: 탭1은 기존 설정 화면(그대로), 탭2는 서버 상태.
        tabs = QTabWidget()
        tabs.addTab(central, "설정")
        tabs.addTab(self._build_status_tab(), "서버 상태")
        tabs.addTab(self._build_bench_tab(), "벤치마크")
        # 탭2가 숨겨질 때는 무거운 표 갱신을 건너뛴다(라벨만 갱신).
        tabs.currentChanged.connect(self._on_main_tab_changed)
        self.tabs = tabs
        # 앱 제목과 서버 상태를 한 카드에 배치해 어디에서든 현재 상태를 읽게 한다.
        header = QFrame()
        header.setObjectName("headerCard")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(16, 8, 16, 8)
        header_row.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Basalt 설정 도우미")
        title.setProperty("title", "true")
        title_col.addWidget(title)
        subtitle = QLabel("설정 저장 · 서버 제어 · 상태 · 로그")
        subtitle.setProperty("hint", "true")
        title_col.addWidget(subtitle)
        self.version_label = QLabel("Basalt 버전 확인 중…")
        self.version_label.setProperty("hint", "true")
        self.version_label.setAccessibleName("현재 Basalt 버전")
        title_col.addWidget(self.version_label)
        header_row.addLayout(title_col, 1)
        # 우측: 위 = 경과 시간 + 서버 배지, 아래 = 서버 제어 버튼 줄.
        right_col = QVBoxLayout()
        right_col.setSpacing(4)
        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        self.server_uptime_label = QLabel("")
        self.server_uptime_label.setObjectName("serverUptime")
        self.server_uptime_label.setProperty("hint", "true")
        self.server_uptime_label.setAccessibleName("서버 경과 시간")
        self.server_uptime_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.server_uptime_label.setVisible(False)
        self.server_uptime_label.setToolTip("서버가 시작된 시각부터 지금까지의 경과 시간입니다.")
        badge_row.addWidget(self.server_uptime_label)
        badge_row.addStretch(1)
        self.server_big_label = QLabel("● 서버 확인 중…")
        self.server_big_label.setObjectName("serverBadge")
        self.server_big_label.setAccessibleName("서버 상태")
        self.server_big_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.server_big_label.setMinimumWidth(110)
        self._set_server_big_state("")
        badge_row.addWidget(self.server_big_label)
        right_col.addLayout(badge_row)
        right_col.addLayout(self._action_row)
        header_row.addLayout(right_col)
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(10, 10, 10, 8)
        outer_layout.setSpacing(8)
        outer_layout.addWidget(header)
        outer_layout.addWidget(tabs, 1)
        self.setCentralWidget(outer)

    def _build_settings_tab(self, central: QWidget):
        """탭1 '설정': 배너·경로·프리셋·서버섹션·모델|엔진 폼·되돌리기·저장."""
        outer = QVBoxLayout(central)
        outer.setContentsMargins(10, 6, 10, 6)
        outer.setSpacing(6)

        banner_card = QFrame()
        banner_card.setObjectName("bannerCard")
        banner_row = QHBoxLayout(banner_card)
        banner_row.setContentsMargins(12, 5, 12, 5)
        if self._is_reference_machine():
            banner_text = (
                f"체크(✓) 추천 버튼은 내 컴퓨터 사양({REFERENCE_SPEC_TEXT})에서 "
                "측정한 벤치마크 추천값을 넣습니다. "
                "저장 후 서버를 다시 시작해야 적용됩니다. "
                "항목에 마우스를 올리면 설명을 볼 수 있어요.")
        else:
            banner_text = (
                "체크(✓) 추천 버튼은 공식 기본값과 안전한 값만 제공합니다. "
                f"기준 사양({REFERENCE_SPEC_TEXT})에서 측정한 벤치마크 추천값은 "
                "다른 컴퓨터에서 사용하지 않습니다. "
                "저장 후 서버를 다시 시작해야 적용됩니다. "
                "항목에 마우스를 올리면 설명을 볼 수 있어요.")
        banner = QLabel(banner_text)
        banner.setWordWrap(True)
        banner_row.addWidget(banner)
        outer.addWidget(banner_card)

        # BOM이 붙은 파일을 읽었을 때만 보인다(저장하면 자동으로 제거된다).
        self.bom_label = QLabel("이 파일에는 BOM이 붙어 있어 저장 시 자동으로 제거됩니다.")
        self.bom_label.setStyleSheet("color: #92400E; font-weight: 600;")
        self.bom_label.setVisible(False)
        outer.addWidget(self.bom_label)

        file_box = QGroupBox("설정 파일 · 프리셋")
        file_col = QVBoxLayout(file_box)
        file_col.setContentsMargins(10, 2, 10, 6)
        file_col.setSpacing(4)
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_label = QLabel("파일 경로")
        path_label.setMinimumWidth(64)
        path_row.addWidget(path_label)
        self.path_edit = QLineEdit(self.path)
        self.path_edit.setAccessibleName("설정 파일 경로")
        path_row.addWidget(self.path_edit, 1)
        browse = QPushButton()
        browse.setProperty("flat", "true")
        _set_button_icon(browse, QStyle.StandardPixmap.SP_DialogOpenButton,
                         "설정 파일 찾아보기", icon_only=True)
        browse.clicked.connect(self._on_browse)
        path_row.addWidget(browse)
        reload_btn = QPushButton()
        reload_btn.setProperty("flat", "true")
        _set_button_icon(reload_btn, QStyle.StandardPixmap.SP_BrowserReload,
                         "설정 파일 다시 읽기", icon_only=True)
        reload_btn.clicked.connect(self._on_reload)
        path_row.addWidget(reload_btn)
        file_col.addLayout(path_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_label = QLabel("빠른 설정")
        preset_label.setMinimumWidth(64)
        preset_row.addWidget(preset_label)
        opt_name = ("이 PC 최적"
                    if self._is_reference_machine() else "공식 기본값")
        opt_tip = (f"내 컴퓨터 사양({REFERENCE_SPEC_TEXT})에서 측정한 최적값을 넣습니다."
                   if self._is_reference_machine() else "공식 기본값을 넣습니다.")
        for name, key, tip in ((opt_name, "opt", opt_tip),
                              ("메모리 여유", "lean",
                               "속도를 내려주는 대신 VRAM/RAM을 가장 아끼는 값으로 넣습니다.")):
            btn = QPushButton(name)
            btn.setProperty("flat", "true")
            btn.setToolTip(tip)
            btn.clicked.connect(partial(self._apply_preset, key))
            preset_row.addWidget(btn)
            self.preset_btns.append(btn)
        preset_row.addStretch(1)
        file_col.addLayout(preset_row)
        # 설정 파일 박스와 서버 박스를 좌우로 나란히 둔다(각 박스 가로폭을 줄이고 세로 공간 확보).
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        top_row.addWidget(file_box, 2)

        # 서버 연결 정보(제어 버튼은 상단 헤더로 옮겼다).
        server_box = QGroupBox("서버 연결")
        server_col = QVBoxLayout(server_box)
        server_col.setContentsMargins(10, 4, 10, 8)
        server_col.setSpacing(8)
        # 서버 필드는 그리드로 정렬한다: 라벨 폭·입력 높이를 통일해 줄마다 흔들리지 않게.
        server_grid = QGridLayout()
        server_grid.setContentsMargins(0, 0, 0, 0)
        server_grid.setHorizontalSpacing(8)
        server_grid.setVerticalSpacing(6)
        _server_pos = {
            ("server", "host"): (0, 0), ("server", "port"): (0, 1),
            ("server", "web-host"): (0, 2), ("server", "web-port"): (0, 3),
            ("server", "max-loaded-models"): (1, 0), ("server", "max-queue"): (1, 1),
            ("server", "queue-timeout"): (1, 2), ("server", "health-loading"): (1, 3),
            ("server", "totals-file"): (2, 0), ("server", "open"): (2, 1),
            ("server", "pool-spread"): (2, 2),
        }
        _server_widths = {
            ("server", "host"): 110, ("server", "port"): 70,
            ("server", "web-host"): 90, ("server", "web-port"): 60,
            ("server", "max-loaded-models"): 50, ("server", "max-queue"): 60,
            ("server", "queue-timeout"): 60, ("server", "health-loading"): 50,
            ("server", "totals-file"): 120,
        }
        for f in FIELDS:
            if f.path[:1] != ("server",):
                continue
            row, col = _server_pos.get(f.path, (2, 3))
            w = self._make_input(f)
            w.setToolTip(_field_tooltip(f))
            self._watch_field_changes(w)
            self.inputs[f.path] = w
            if f.kind == "check":
                w.setText(f.label)
                server_grid.addWidget(w, row, col * 2, 1, 2)
                continue
            label = QLabel(f.label)
            label.setProperty("fieldLabel", "true")
            label.setFixedWidth(80)
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            label.setToolTip(_field_tooltip(f))
            self._field_labels[f.path] = label
            # 입력 높이를 고정해 라인에디트와 스핀박스가 같은 줄에 나란히 서게 한다.
            w.setFixedSize(_server_widths.get(f.path, 90), 30)
            server_grid.addWidget(label, row, col * 2)
            server_grid.addWidget(w, row, col * 2 + 1)
        server_grid.setColumnStretch(8, 1)  # 남는 폭은 오른쪽 빈 열로 보낸다
        server_col.addLayout(server_grid)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.start_btn = QPushButton("서버 시작")
        self.start_btn.setToolTip(
            "Basalt 설치 폴더의 서버(basalt.exe serve)를 콘솔 창 없이 백그라운드로 실행합니다.\n"
            "모델 로드에 수십 초가 걸리며, 상태가 '실행 중'으로 바뀌면 자동 갱신됩니다.")
        _set_button_icon(self.start_btn, QStyle.StandardPixmap.SP_MediaPlay, "서버 시작")
        self.start_btn.clicked.connect(self._on_start_server)
        action_row.addWidget(self.start_btn)
        self.stop_btn = QPushButton("서버 끄기")
        self.stop_btn.setProperty("danger", "true")
        self.stop_btn.setToolTip("실행 중인 Basalt 서버를 점진적으로 종료합니다.\n"
                                 "필요하면 강제 종료 전에 한 번 더 묻습니다.")
        _set_button_icon(self.stop_btn, QStyle.StandardPixmap.SP_MediaStop, "서버 끄기")
        self.stop_btn.clicked.connect(self._on_stop_server)
        action_row.addWidget(self.stop_btn)
        check_btn = QPushButton()
        check_btn.setProperty("flat", "true")
        _set_button_icon(check_btn, QStyle.StandardPixmap.SP_BrowserReload,
                         "서버 상태 다시 확인", icon_only=True)
        check_btn.clicked.connect(lambda: self._on_check(True))
        action_row.addWidget(check_btn)
        cfg_check_btn = QPushButton()
        cfg_check_btn.setProperty("flat", "true")
        cfg_check_btn.setToolTip(
            "공식 설정 검사(basalt.exe config check --json)를 실행해 결과를 보여줍니다.\n"
            "지금 열려 있는 설정 파일을 검사합니다.")
        _set_button_icon(cfg_check_btn, QStyle.StandardPixmap.SP_DialogApplyButton,
                         "공식 설정 검사", icon_only=True)
        cfg_check_btn.clicked.connect(self._on_config_check_clicked)
        action_row.addWidget(cfg_check_btn)
        plan_btn = QPushButton()
        plan_btn.setProperty("flat", "true")
        plan_btn.setToolTip(
            "basalt serve MODEL --gpu-plan의 JSON 메모리 계획을 미리 봅니다.\n"
            "모델을 로드하지 않고 팩을 읽어 계산만 하므로 팩 크기에 따라 시간이 걸릴 수 있습니다.\n"
            "현재 폼의 gpu·gpu-mode·gpu-share 값으로 계산합니다.")
        _set_button_icon(plan_btn, QStyle.StandardPixmap.SP_FileDialogDetailedView,
                         "메모리 계획 미리보기", icon_only=True)
        plan_btn.clicked.connect(self._on_gpu_plan_clicked)
        action_row.addWidget(plan_btn)
        web_btn = QPushButton()
        web_btn.setProperty("flat", "true")
        web_btn.setToolTip("기본 브라우저로 Basalt 웹 UI를 엽니다.\n"
                           "위 주소/포트 입력란의 값을 사용합니다.")
        _set_button_icon(web_btn, QStyle.StandardPixmap.SP_ComputerIcon,
                         "Basalt 웹 UI 열기", icon_only=True)
        web_btn.clicked.connect(self._open_web_ui)
        action_row.addWidget(web_btn)
        self.unload_btn = QPushButton("언로드")
        self.unload_btn.setProperty("flat", "true")
        self.unload_btn.setProperty("dangerOutline", "true")
        self.unload_btn.setToolTip("로드된 모델을 내립니다(POST /v1/unload).\n"
                                   "다음 요청에서 자동으로 다시 로드합니다.")
        _set_button_icon(self.unload_btn, QStyle.StandardPixmap.SP_ArrowUp,
                         "모델 언로드")
        self.unload_btn.clicked.connect(self._on_unload)
        action_row.addWidget(self.unload_btn)
        self.cache_btn = QPushButton("캐시 비우기")
        self.cache_btn.setProperty("flat", "true")
        self.cache_btn.setToolTip("대화 캐시(RAM+디스크)를 비웁니다(POST /v1/cache/clear).\n"
                                   "실행 중인 요청은 건드리지 않습니다.\n"
                                   "다음 요청은 처음부터 다시 읽습니다.")
        _set_button_icon(self.cache_btn, QStyle.StandardPixmap.SP_DialogResetButton,
                         "대화 캐시 비우기")
        self.cache_btn.clicked.connect(self._on_cache_clear)
        action_row.addWidget(self.cache_btn)
        # 헤더에 놓이므로 버튼 높이를 통일해 줄을 가지런히 맞춘다.
        for _i in range(action_row.count()):
            _item = action_row.itemAt(_i)
            _btn = _item.widget() if _item is not None else None
            if isinstance(_btn, QPushButton):
                if _btn.property("iconOnly"):
                    _btn.setFixedSize(30, 30)
                else:
                    _btn.setFixedHeight(30)
        # 버튼 줄은 상단 헤더(서버 배지 쪽)에 붙인다.
        self._action_row = action_row
        top_row.addWidget(server_box, 3)
        outer.addLayout(top_row)

        # 폼 섹션들(스크롤): 모델은 3열, 엔진은 2열로 빽빽하게 배치해 한 화면에 들어오게 한다.
        # 모델 파일·프로필 경로처럼 긴 입력은 한 줄 전체(wide)를 쓴다.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form = QWidget()
        form.setMinimumWidth(1120)  # 이보다 좁으면 글자를 자르는 대신 가로 스크롤을 제공한다.
        form_layout = QHBoxLayout(form)
        form_layout.setContentsMargins(2, 2, 2, 2)
        form_layout.setSpacing(6)
        for title, _prefix in SECTIONS:
            if title == "서버":
                continue
            per_row = 2                              # 모델·엔진 모두 2열
            cols = per_row * 4                       # 칸마다 라벨·입력·찾기·추천 4열
            box = QGroupBox(title)
            box.setProperty("compactForm", "true")
            grid = QGridLayout(box)
            grid.setContentsMargins(8, 0, 8, 2)
            grid.setHorizontalSpacing(1)
            grid.setVerticalSpacing(3)  # 항목 사이를 균일하게 띄운다
            for c in range(per_row):
                base = c * 4
                grid.setColumnMinimumWidth(base, 40)      # 라벨(내용에 맞게, 최대 82)
                grid.setColumnMinimumWidth(base + 1, 76)  # 입력
                grid.setColumnMinimumWidth(base + 2, 22)  # 찾기 버튼
                grid.setColumnMinimumWidth(base + 3, 20)  # 추천 버튼
                grid.setColumnStretch(base + 1, 1)
            r, cell_in_row = 0, 0
            for f in FIELDS:
                if not f.path[:len(_prefix)] == _prefix:
                    continue
                wide = f.path in (MODEL_PATH, PROFILE_PATH)
                if wide and cell_in_row:
                    r += 1
                    cell_in_row = 0
                base = cell_in_row * 4
                label = QLabel(f.label)
                label.setProperty("fieldLabel", "true")  # 작은 글꼴(한 줄에 들어가게)
                label.setWordWrap(True)  # 그래도 넘치면 앞부분이 잘리지 않고 2줄로 표시
                label.setMinimumWidth(88)
                label.setMaximumWidth(96)
                label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                label.setToolTip(_field_tooltip(f))
                grid.addWidget(label, r, base)
                self._field_labels[f.path] = label
                w = self._make_input(f)
                # 긴 경로 등 내용이 sizeHint를 키워 폼 폭을 밀지 않게 한다(열 stretch가 폭을 결정).
                w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                # 스핀박스는 위/아래 화살표가 눌릴 최소 높이가 필요해 기본 크기를 유지한다.
                if not isinstance(w, (QSpinBox, QDoubleSpinBox)):
                    w.setProperty("compact", "true")  # 낮은 입력칸(세로 공간 절약)
                w.setToolTip(_field_tooltip(f))
                self._watch_field_changes(w)
                if wide:
                    # 긴 경로 입력은 한 줄 전체를 쓰고, 찾기·추천 버튼은 오른쪽 끝에 둔다.
                    grid.addWidget(w, r, base + 1, 1, cols - 3)
                    if f.path == MODEL_PATH:
                        grid.addWidget(self._make_model_browse_button(), r, cols - 2)
                    else:
                        grid.addWidget(self._make_profile_browse_button(), r, cols - 2)
                    grid.addWidget(self._make_rec_button(f), r, cols - 1)
                else:
                    w.setMinimumWidth(76)
                    grid.addWidget(w, r, base + 1)
                    grid.addWidget(self._make_rec_button(f), r, base + 3)
                self.inputs[f.path] = w
                if wide:
                    r += 1
                else:
                    cell_in_row += 1
                    if cell_in_row >= per_row:
                        r += 1
                        cell_in_row = 0
            # 남는 세로 공간은 마지막 빈 행이 차지하게 해 필드는 위에 모으고 카드는 꽉 채운다.
            grid.setRowStretch(grid.rowCount(), 1)
            # 두 패널을 같은 폭으로 두고 창 높이를 꽉 채운다(하단 여백 없앰).
            form_layout.addWidget(box, 1)
        scroll.setWidget(form)
        outer.addWidget(scroll, 1)

        # 되돌리기 + 저장 줄: 세로 공간을 아끼려고 한 줄에 둔다.
        btn_row = QHBoxLayout()
        btn_row.addWidget(QLabel("백업"))
        self.backup_combo = QComboBox()
        self.backup_combo.setAccessibleName("백업 파일 선택")
        btn_row.addWidget(self.backup_combo, 1)
        restore_btn = QPushButton()
        restore_btn.setProperty("flat", "true")
        _set_button_icon(restore_btn, QStyle.StandardPixmap.SP_DialogResetButton,
                         "선택한 백업으로 되돌리기", icon_only=True)
        restore_btn.setToolTip("선택한 백업으로 되돌리기")
        restore_btn.clicked.connect(self._on_restore)
        btn_row.addWidget(restore_btn)
        self.restore_btn = restore_btn
        btn_row.addStretch(1)
        save_btn = QPushButton("저장")
        save_btn.setMinimumWidth(104)
        save_btn.setToolTip("변경한 내용을 확인한 뒤 파일로 씁니다 (Ctrl+S)")
        _set_button_icon(save_btn, QStyle.StandardPixmap.SP_DialogSaveButton, "설정 저장")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(save_btn)
        self.save_btn = save_btn
        quit_btn = QPushButton("닫기")
        quit_btn.setProperty("flat", "true")
        _set_button_icon(quit_btn, QStyle.StandardPixmap.SP_DialogCloseButton, "창 닫기")
        quit_btn.clicked.connect(self.close)
        btn_row.addWidget(quit_btn)
        outer.addLayout(btn_row)

        self.setCentralWidget(central)
        sb = self.statusBar()
        sb.showMessage("준비")
        self._update_button_states()

        # 단축키: Ctrl+S 저장, Esc 닫기
        from PySide6.QtGui import QAction
        a_save = QAction("저장", self)
        a_save.setShortcut("Ctrl+S")
        a_save.triggered.connect(self._on_save)
        self.addAction(a_save)
        a_close = QAction("닫기", self)
        a_close.setShortcut("Esc")
        a_close.triggered.connect(self.close)
        self.addAction(a_close)

    def _make_input(self, f: Field) -> QWidget:
        if f.path == MODEL_PATH:
            # 모델 파일은 별도 입력칸 없이 models 폴더의 팩 드롭다운 하나로 고른다.
            w = QComboBox()
            w.setAccessibleName("모델 파일 선택")
            w.setToolTip(_field_tooltip(f))
            w.activated.connect(self._on_model_combo_activated)
            self._model_combo = w
            return w
        if f.path == PROFILE_PATH:
            # 프로필 저장 경로도 직접 입력 없이 목록에서 고르게 한다.
            w = QComboBox()
            w.setAccessibleName("프로필 저장 경로 선택")
            w.setToolTip(_field_tooltip(f))
            w.activated.connect(self._on_profile_combo_activated)
            self._profile_combo = w
            return w
        if f.kind == "line":
            w = QLineEdit()
            w.setAccessibleName(f.label)
            return w
        if f.kind == "combo":
            w = QComboBox()
            w.addItems(f.opts)
            w.setAccessibleName(f.label)
            return w
        if f.kind == "check":
            w = QCheckBox()
            w.setAccessibleName(f.label)
            return w
        if f.kind == "float":
            w = QDoubleSpinBox()
            w.setDecimals(f.decimals)
            w.setRange(float(f.lo), float(f.hi))
            w.setSingleStep(f.step)
            w.setAccessibleName(f.label)
            return w
        w = QSpinBox()
        w.setRange(f.lo, f.hi)
        w.setSingleStep(f.step)
        w.setKeyboardTracking(True)
        w.setAccessibleName(f.label)
        return w

    def _watch_field_changes(self, w: QWidget):
        """입력 위젯의 값이 바뀔 때마다 변경 표시(changed 속성)를 갱신한다."""
        if isinstance(w, QLineEdit):
            w.textChanged.connect(self._refresh_field_marks)
        elif isinstance(w, QComboBox):
            w.currentIndexChanged.connect(self._refresh_field_marks)
        elif isinstance(w, QCheckBox):
            w.toggled.connect(self._refresh_field_marks)
        elif isinstance(w, (QDoubleSpinBox, QSpinBox)):
            w.valueChanged.connect(self._refresh_field_marks)
        w.setProperty("changed", "false")
        return w

    def _is_reference_machine(self) -> bool:
        """MACHINE_OPTIMAL을 측정한 기준 PC로 감지됐는지."""
        return bool((getattr(self, "_hardware", {}) or {}).get("is_reference"))

    def _recommended_value(self, f: Field):
        """이 컴퓨터에서 권할 추천값. 기준 PC가 아니면 공식 기본값만 돌려준다."""
        if f.rec is None:
            return None
        if self._is_reference_machine():
            return f.rec
        return config_io.UNIVERSAL_RECOMMENDATIONS.get(f.path)

    def _make_rec_button(self, f: Field):
        # 좁은 다단 배치를 위해 아이콘 전용 버튼으로 둔다(툴팁이 값을 설명한다).
        rec = QPushButton()
        rec.setProperty("recommend", "true")
        rec_value = self._recommended_value(f)
        if rec_value is not None:
            rec_tip = (f"내 컴퓨터 사양({REFERENCE_SPEC_TEXT})에서 측정한 "
                       f"벤치마크 추천값: {rec_value}"
                       if self._is_reference_machine()
                       else f"기본 추천값: {rec_value}")
        elif not self._is_reference_machine() and f.rec is not None:
            rec_tip = (f"기준 사양({REFERENCE_SPEC_TEXT})에서 측정한 벤치마크 "
                       "추천이라 이 컴퓨터에서는 사용하지 않습니다")
        else:
            rec_tip = "추천값 없음"
        rec.setToolTip(f"{_field_tooltip(f)}\n{rec_tip}")
        _set_button_icon(rec, QStyle.StandardPixmap.SP_DialogApplyButton,
                         f"{f.label} 추천값 적용", icon_only=True)
        rec.setFixedSize(20, 20)  # _set_button_icon의 30x30을 압축 배치용으로 줄인다
        rec.setEnabled(rec_value is not None)
        rec.clicked.connect(partial(self._apply_recommend, f))
        self.rec_btns.append((rec, f))
        return rec

    # -- 모델 팩 선택(기능 1) ------------------------------------------------
    def _make_browse_button(self, callback, accessible_name: str, tooltip: str) -> QPushButton:
        browse = QPushButton()
        browse.setProperty("flat", "true")
        browse.setToolTip(tooltip)
        _set_button_icon(browse, QStyle.StandardPixmap.SP_DialogOpenButton,
                         accessible_name, icon_only=True)
        browse.setFixedSize(22, 22)  # 압축 배치용
        browse.clicked.connect(callback)
        return browse

    def _make_model_browse_button(self) -> QPushButton:
        """models 폴더 밖의 모델을 고를 때 쓰는 보조 버튼."""
        browse = self._make_browse_button(
            self._on_browse_model, "모델 파일 찾아보기",
            ".basalt 모델 팩을 고릅니다(models 폴더 아래면 상대경로로 넣습니다).")
        return browse

    def _make_profile_browse_button(self) -> QPushButton:
        """data/profiles 폴더 밖의 프로필을 고를 때 쓰는 보조 버튼."""
        browse = self._make_browse_button(
            self._on_browse_profile, "프로필 파일 찾아보기",
            ".prof 프로필 파일을 고릅니다(data/profiles 폴더 아래면 상대경로로 넣습니다).")
        return browse

    def _sync_model_combo(self, packs):
        """models 폴더의 팩 목록을 드롭다운에 반영한다.

        현재 설정값이 폴더 밖 경로면 선택 항목에 보존하고, 값이 없으면
        빈 항목을 선택해 두어 저장할 때 임의의 팩이 새로 생기지 않게 한다.
        """
        self._model_packs = [str(p) for p in (packs or [])]
        combo = self._model_combo
        if combo is None:
            return
        cur = str(combo.currentText() or "").strip()
        items = list(self._model_packs)
        if cur and cur not in items:
            items.insert(0, cur)
        if not cur:
            items.insert(0, "")
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItems(items)
            combo.setCurrentIndex(combo.findText(cur))
            combo.setVisible(True)
        finally:
            combo.blockSignals(False)

    def _on_model_combo_activated(self, index: int):
        """드롭다운에서 팩을 고르면 선택값이 곧 모델 경로가 된다."""
        combo = self._model_combo
        if combo is None or index < 0:
            return
        text = combo.itemText(index).strip()
        combo.setCurrentIndex(index)
        if text:
            self.statusBar().showMessage(f"모델 팩 선택: {text}", 3000)

    def _sync_profile_combo(self, profiles):
        """data/profiles의 프로필 목록을 드롭다운에 반영한다(현재값 보존)."""
        self._profile_files = [str(p) for p in (profiles or [])]
        combo = self._profile_combo
        if combo is None:
            return
        cur = str(combo.currentText() or "").strip()
        items = list(self._profile_files)
        if cur and cur not in items:
            items.insert(0, cur)
        if not cur:
            items.insert(0, "")
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItems(items)
            combo.setCurrentIndex(combo.findText(cur))
            combo.setVisible(True)
        finally:
            combo.blockSignals(False)

    def _on_profile_combo_activated(self, index: int):
        """드롭다운에서 프로필을 고르면 선택값이 곧 저장 경로가 된다."""
        combo = self._profile_combo
        if combo is None or index < 0:
            return
        text = combo.itemText(index).strip()
        combo.setCurrentIndex(index)
        if text:
            self.statusBar().showMessage(f"프로필 선택: {text}", 3000)

    def _model_path_to_text(self, path: str) -> str:
        """models 폴더 아래면 'models/xxx.basalt' 상대경로, 밖이면 절대경로."""
        p = Path(path)
        models_root = config_io.BASALT_ROOT / "models"
        try:
            rel = p.resolve().relative_to(models_root.resolve())
        except (ValueError, OSError):
            return str(p)
        return (Path("models") / rel).as_posix()

    def _on_browse_model(self):
        start = str(config_io.BASALT_ROOT / "models")
        if not Path(start).is_dir():
            start = str(config_io.BASALT_ROOT)
        path, _fltr = QFileDialog.getOpenFileName(
            self, "모델 팩 선택", start, "Basalt 모델 팩 (*.basalt);;모든 파일 (*.*)")
        if not path:
            return
        text = self._model_path_to_text(path)
        combo = self._model_combo
        if combo is not None:
            idx = combo.findText(text)
            if idx < 0:
                combo.addItem(text)
                idx = combo.count() - 1
            combo.setCurrentIndex(idx)
        self.statusBar().showMessage(f"모델 파일: {text}", 3000)

    def _profile_path_to_text(self, path: str) -> str:
        """Basalt 폴더 아래면 상대경로, 밖이면 절대경로로 돌려준다."""
        p = Path(path)
        try:
            return p.resolve().relative_to(config_io.BASALT_ROOT.resolve()).as_posix()
        except (ValueError, OSError):
            return str(p)

    def _on_browse_profile(self):
        start = str(config_io.BASALT_ROOT / "data" / "profiles")
        if not Path(start).is_dir():
            start = str(config_io.BASALT_ROOT)
        path, _fltr = QFileDialog.getOpenFileName(
            self, "프로필 저장 경로 선택", start, "Basalt 프로필 (*.prof);;모든 파일 (*.*)")
        if not path:
            return
        text = self._profile_path_to_text(path)
        combo = self._profile_combo
        if combo is not None:
            idx = combo.findText(text)
            if idx < 0:
                combo.addItem(text)
                idx = combo.count() - 1
            combo.setCurrentIndex(idx)
        self.statusBar().showMessage(f"프로필 파일: {text}", 3000)

    def _connect(self):
        self.ctrl.loaded.connect(self._on_loaded)
        self.ctrl.saved.connect(self._on_saved)
        self.ctrl.restored.connect(self._on_loaded)
        self.ctrl.health.connect(self._on_health)
        version_signal = getattr(self.ctrl, "basalt_version", None)
        if version_signal is not None:
            version_signal.connect(self._on_basalt_version)
        self.ctrl.error.connect(self._on_error)
        self.ctrl.busy_changed.connect(self._set_busy_ui)
        self.ctrl.server_started.connect(self._on_server_started)
        self.ctrl.server_stopped.connect(self._on_server_stopped)
        # 서버 상태 패널(기능 3): 스트림 시그널 → 위젯 갱신
        self.ctrl.state_update.connect(self._on_state_update)
        self.ctrl.log_line.connect(self._on_log_line)
        self.ctrl.unloaded.connect(self._on_unloaded)
        self.ctrl.cache_cleared.connect(self._on_cache_cleared)
        self.ctrl.pricing_saved.connect(self._on_pricing_saved)
        self.ctrl.totals_reset.connect(self._on_totals_reset)
        self.ctrl.stream_status.connect(self._on_stream_status)
        self.ctrl.config_check.connect(self._on_config_check)
        self.ctrl.gpu_plan.connect(self._on_gpu_plan)
        # 벤치마크(기능 4): 진행 줄과 결과 한 건은 탭 안에서 바로 처리한다.
        self.ctrl.bench_line.connect(self._on_bench_line)
        self.ctrl.bench_result.connect(self._on_bench_result)

    def _start_status_streams(self, host: str, port: int):
        """로드/확인으로 확정된 주소로 스트림 워커를 띄운다(주소가 같으면 유지)."""
        self.set_stream_addr(host, port)
        self.start_streams()

    # -- 값 채우기 / 모으기 -------------------------------------------------
    def _on_loaded(self, payload):
        # 컨트롤러가 보낸 {"cfg", "bom", "backups", "models", "profiles"} dict를 푼다.
        model_packs: list = []
        profiles: list = []
        if isinstance(payload, dict) and "cfg" in payload:
            cfg = payload.get("cfg") or {}
            had_bom = bool(payload.get("bom"))
            backups = payload.get("backups") or []
            model_packs = payload.get("models") or []
            profiles = payload.get("profiles") or []
        elif isinstance(payload, tuple) and len(payload) == 2:
            cfg, had_bom = payload
            backups = []
        else:
            cfg, had_bom, backups = payload or {}, False, []
        self.cfg = copy.deepcopy(cfg) if isinstance(cfg, dict) else {}
        self.load_ok = True
        self._last_good_path = self.path
        self.path_edit.setText(self.path)
        self._remember_orig_paths(self.cfg)
        self.clamped = {}
        self._unknown_combo = {}
        for f in FIELDS:
            w = self.inputs[f.path]
            v = config_io.get_path(self.cfg, f.path)
            self._set_widget(w, f, v)
        self._sync_model_combo(model_packs)
        self._sync_bench_models(model_packs)
        self._sync_profile_combo(profiles)
        self._refresh_field_marks()
        if self.bom_label is not None:
            self.bom_label.setVisible(had_bom)
        self._refresh_backups(backups)
        self._update_button_states()
        parts = [f"불러옴: {self.path}"]
        if had_bom:
            parts.append("이 파일에는 BOM이 붙어 있어 저장 시 자동으로 제거됩니다")
        parts.extend(self._clamped_lines())
        self.statusBar().showMessage(" | ".join(parts))
        host = str(config_io.get_path(self.cfg, ("server", "host")) or "127.0.0.1")
        try:
            port = int(config_io.get_path(self.cfg, ("server", "port")) or 8080)
        except (TypeError, ValueError):
            port = 8080
        self._start_status_streams(host, port)
        self.ctrl.check(host, port)
        try:
            self.ctrl.fetch_version(host, port)
        except Exception:  # noqa: BLE001 - 버전 표시는 부가 정보라 로드를 막지 않는다
            pass

    def _remember_orig_paths(self, cfg: dict):
        self._orig_paths = {f.path for f in FIELDS if config_io.has_path(cfg, f.path)}

    def _clamped_lines(self) -> list[str]:
        lines = []
        for path, orig in self.clamped.items():
            cur = self._value(path)
            if orig != cur:
                lines.append(f"자동 조정됨: {path[-1]} {orig}→{cur}")
        return lines

    def _unknown_combo_line(self) -> str:
        items = []
        for f in FIELDS:
            if f.kind != "combo":
                continue
            cur = self._value(f.path)
            if cur and cur not in f.opts:
                items.append(f"{f.path[-1]}={cur}")
        if not items:
            return ""
        return f"선택지에 없던 값 {len(items)}개({', '.join(items)})"

    def _set_widget(self, w: QWidget, f: Field, v):
        if isinstance(w, QLineEdit):
            if f.path == KV_POOL_PATH:
                # True는 칸에 on으로 보여준다. False(0.8.0에서 제거된 값)도 그대로 보존해 보인다.
                w.setText("on" if v is True else "" if v is None else "false" if v is False else str(v))
            elif f.path == PEER_RESERVE_PATH and isinstance(v, (list, tuple)):
                # 카드별 목록은 '1024, 2048'처럼 보여준다.
                w.setText(", ".join(str(x) for x in v))
            else:
                w.setText("" if v is None else str(v))
        elif isinstance(w, QComboBox):
            if f.path in (MODEL_PATH, PROFILE_PATH):
                # 팩/프로필 목록은 전용 sync 함수가 다시 만들므로 여기서 지우지 않는다.
                text = "" if v is None else str(v)
                idx = w.findText(text)
                if idx >= 0:
                    w.setCurrentIndex(idx)
                elif text:
                    w.addItem(text)
                    w.setCurrentIndex(w.count() - 1)
                else:
                    w.setCurrentIndex(-1)
                w.setToolTip(_field_tooltip(f))
                self._unknown_combo.pop(f.path, None)
                return
            # 지난 로드 때 임시로 넣은 값은 지운다(선택지 목록을 되돌림).
            for i in range(w.count() - 1, -1, -1):
                if w.itemText(i) not in f.opts:
                    w.removeItem(i)
            if v is None:
                w.setCurrentIndex(-1)
                w.setToolTip(_field_tooltip(f))
                self._unknown_combo.pop(f.path, None)
            else:
                text = str(v)
                idx = w.findText(text)
                if idx >= 0:
                    w.setCurrentIndex(idx)
                    w.setToolTip(_field_tooltip(f))
                    self._unknown_combo.pop(f.path, None)
                else:
                    # 선택지에 없던 값도 버리지 않고 골라 둔다(round-trip 보존).
                    w.addItem(text)
                    w.setCurrentIndex(w.count() - 1)
                    w.setToolTip(f"{_field_tooltip(f)}\n파일에는 있던 값입니다")
                    self._unknown_combo[f.path] = text
        elif isinstance(w, QCheckBox):
            w.setChecked(bool(v))
        elif isinstance(w, QDoubleSpinBox):
            try:
                num = float(v) if v is not None else 0.0
            except (TypeError, ValueError):
                num = 0.0
            if v is not None and (num < float(f.lo) or num > float(f.hi)):
                self.clamped[f.path] = v
            elif v is not None:
                self.clamped.pop(f.path, None)
            w.setValue(num)
        elif isinstance(w, QSpinBox):
            try:
                num = int(v) if v is not None else 0
            except (TypeError, ValueError):
                try:
                    num = int(float(v))
                except (TypeError, ValueError):
                    num = 0
            if v is not None and (num < f.lo or num > f.hi):
                self.clamped[f.path] = v
            elif v is not None:
                self.clamped.pop(f.path, None)
            w.setValue(num)

    def _gather(self) -> dict:
        cfg = copy.deepcopy(self.cfg)
        for section in ("engine", "server", "models"):
            if section == "models":
                if not isinstance(cfg.get("models"), list) or not cfg["models"]:
                    cfg["models"] = [{}]
            else:
                cfg.setdefault(section, {})
        neutral = {"int": 0, "float": 0.0, "check": False, "line": "", "combo": ""}
        for f in FIELDS:
            w = self.inputs[f.path]
            if isinstance(w, QLineEdit):
                val = w.text().strip()
            elif isinstance(w, QComboBox):
                val = w.currentText()
            elif isinstance(w, QCheckBox):
                val = w.isChecked()
            elif isinstance(w, QDoubleSpinBox):
                val = round(w.value(), 2)
            else:
                val = w.value()
            if f.path == KV_POOL_PATH:
                val = _kv_pool_value(val)
                if val == "":
                    # 비우면 항목 자체를 지운다(기본값 on으로 동작). 빈 문자열을 쓰면 서버가 거부한다.
                    first = cfg.get("models", [{}])[0] if isinstance(cfg.get("models"), list) else {}
                    if isinstance(first, dict):
                        first.pop("kv-pool", None)
                    continue
            if f.path == EXPERT_CACHE_PATH:
                val = _expert_cache_value(val)
                if val == "":
                    # 비우면 항목 자체를 지운다(auto = 기본값). 빈 문자열을 쓰면 서버가 거부한다.
                    eng = cfg.get("engine")
                    if isinstance(eng, dict):
                        eng.pop("expert-cache", None)
                    continue
            if f.path == PEER_RESERVE_PATH:
                val = _peer_reserve_value(val)
                if val == "":
                    # 비우면 항목 자체를 지운다(엔진 기본값). 빈 문자열을 쓰면 서버가 거부한다.
                    eng = cfg.get("engine")
                    if isinstance(eng, dict):
                        eng.pop("peer-reserve-mib", None)
                    continue
            if f.path == SEED_PATH:
                val = _optional_int_value(val)
                if val == "":
                    # 비우면 항목 자체를 지운다(랜덤 = 요청 기본값). 0은 0번 고정 시드다.
                    first = cfg.get("models", [{}])[0] if isinstance(cfg.get("models"), list) else {}
                    if isinstance(first, dict):
                        first.pop("seed", None)
                    continue
            if f.path == KV_DISK_PATH and val == "":
                # 빈 값은 항목 삭제로 처리한다(0.11.0 kv-disk: 비우면 끔).
                first = cfg.get("models", [{}])[0] if isinstance(cfg.get("models"), list) else {}
                if isinstance(first, dict):
                    first.pop("kv-disk", None)
                continue
            if f.path == LISTEN_FD_PATH and val == 0:
                # 0은 항목 삭제로 처리한다(0.11.0 listen-fd: 끔). 0이 그대로 저장되면 시작이 거부된다.
                srv = cfg.get("server")
                if isinstance(srv, dict):
                    srv.pop("listen-fd", None)
                continue
            # 원본 파일에 없던 경로는 중립 기본값일 때 넣지 않는다(기본값이 새로 생기지 않음).
            # 프리셋/추천으로 값을 바꾸면 중립값이 아니어서 정상 기록된다.
            if f.path not in self._orig_paths and val == neutral.get(f.kind):
                continue
            config_io.set_path(cfg, f.path, val)
        return cfg

    # -- 동작 ----------------------------------------------------------------
    def _apply_recommend(self, f: Field):
        value = self._recommended_value(f)
        if value is None:
            return
        self._set_widget(self.inputs[f.path], f, value)
        self.statusBar().showMessage(f"{f.label} ← 추천값 {value}", 3000)

    def _apply_preset(self, which: str):
        if which == "opt":
            if self._is_reference_machine():
                src = config_io.MACHINE_OPTIMAL
                name = f"이 PC 최적 ({REFERENCE_SPEC_TEXT})"
            else:
                src = config_io.UNIVERSAL_RECOMMENDATIONS
                name = "공식 기본값"
        elif self._is_reference_machine():
            src = config_io.MEMORY_LEAN
            name = "메모리 여유 우선"
        else:
            # 크기(메모리 예산 등)는 컴퓨터마다 달라 함부로 넣지 않는다.
            src = {
                ("models", 0, "kv"): "nvfp4",
                ("models", 0, "fit-max-tokens"): True,
                ("models", 0, "vision"): "off",
                ("models", 0, "max-running"): 1,
            }
            name = "메모리 여유 우선"
        for f in FIELDS:
            if f.path in src:
                self._set_widget(self.inputs[f.path], f, src[f.path])
        self.statusBar().showMessage(f"프리셋 적용: {name} (저장은 아직 안 됨)", 5000)

    def _update_button_states(self):
        enabled = self.load_ok and not self._busy_ui
        for btn in self.preset_btns:
            btn.setEnabled(enabled)
        for btn, field in self.rec_btns:
            btn.setEnabled(enabled and self._recommended_value(field) is not None)
        self.save_btn.setEnabled(enabled)
        self.restore_btn.setEnabled(enabled and bool(self._orig_paths))
        # 서버 버튼: 꺼졌을 때만 시작, 응답 중(ok/http-*/stalled)일 때는 끄기만 활성.
        # 첫 확인 전엔 둘 다 잠근다. 고장 난 서버도 GUI에서 끌 수 있어야 한다.
        server_ready = enabled and self._server_op is None and self._health_state != ""
        server_down = self._health_state == "down"
        self.start_btn.setEnabled(server_ready and server_down)
        self.stop_btn.setEnabled(server_ready and not server_down)

    def _set_busy_ui(self, busy: bool, message: str | None = None):
        self._busy_ui = busy
        self._update_button_states()
        if busy:
            self.statusBar().showMessage(message or "작업 중...", 0)
        else:
            # 작업이 끝나면 상태바를 "준비"로 되돌린다. 서버 시작/끄기 폴링 중의
            # 버튼 상태는 _update_button_states가 _server_op를 확인해 유지한다.
            self.statusBar().showMessage(message or "준비", 5000)

    def _on_browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "설정 파일 선택", str(config_io.DEFAULT_CONFIG.parent),
            "JSON 설정 (*.json);;모든 파일 (*.*)")
        if path:
            self._set_path_and_load(path)

    def _set_path_and_load(self, path: str):
        self.path = path
        # 마지막 정상 경로는 로드 성공(_on_loaded) 때만 갱신한다(실패한 경로를
        # 정상 경로로 착각해 복원이 무효가 되는 것을 방지).
        self.load_ok = False
        self._update_button_states()
        self.ctrl.path = path
        self.ctrl.load()

    def _on_reload(self):
        path = self.path_edit.text().strip()
        if path:
            self._set_path_and_load(path)

    def _on_check(self, fetch_version: bool = False):
        host = str(self._value(("server", "host")) or "127.0.0.1")
        try:
            port = int(self._value(("server", "port")) or 8080)
        except (TypeError, ValueError):
            port = 8080
        self._set_server_big_state("")
        self._start_status_streams(host, port)
        self.ctrl.check(host, port)
        if fetch_version:
            try:
                self.ctrl.fetch_version(host, port)
            except Exception:  # noqa: BLE001
                pass

    # -- 0.9.0 도구: 공식 설정 검사 / 메모리 계획 ----------------------------
    def _on_config_check_clicked(self):
        if not self.ctrl.check_config():
            self.statusBar().showMessage("설정 검사가 이미 실행 중입니다…", 3000)
            return
        self.statusBar().showMessage("공식 설정 검사 중…", 0)

    def _on_config_check(self, result: dict):
        self.statusBar().clearMessage()
        result = result if isinstance(result, dict) else {}
        errors = result.get("errors") or []
        ok = bool(result.get("ok"))
        lines = [f"파일: {result.get('file') or self.path}",
                 "결과: 통과 (오류 없음)" if ok else f"결과: 오류 {len(errors)}건"]
        for e in errors:
            if isinstance(e, dict):
                lines.append(f"- {e.get('path') or ''}: {e.get('message') or e}")
            else:
                lines.append(f"- {e}")
        raw = str(result.get("raw") or "").strip()
        if raw:
            lines += ["", "원문 출력:", raw]
        self._show_text_dialog("공식 설정 검사 (basalt config check)", "\n".join(lines))

    def _on_gpu_plan_clicked(self):
        model = str(self._value(MODEL_PATH) or "").strip()
        if not model:
            QMessageBox.warning(self, "메모리 계획", "먼저 모델 파일을 선택하세요.")
            return
        gpu = str(self._value(("models", 0, "gpu")) or "").strip()
        mode = str(self._value(("models", 0, "gpu-mode")) or "").strip()
        share = str(self._value(("models", 0, "gpu-share")) or "").strip()
        ctx = self._value(("models", 0, "max-context"))
        kv = str(self._value(("models", 0, "kv")) or "").strip()
        if not self.ctrl.preview_gpu_plan(model, gpu, mode, share, ctx, kv):
            self.statusBar().showMessage("메모리 계획을 이미 계산 중입니다…", 3000)
            return
        self.statusBar().showMessage("메모리 계획 계산 중…(팩을 읽는 동안 기다려 주세요)", 0)

    def _on_gpu_plan(self, result: dict):
        self.statusBar().clearMessage()
        result = result if isinstance(result, dict) else {}
        body = {k: v for k, v in result.items() if k not in ("exit_code", "stderr")}
        text = json.dumps(body, ensure_ascii=False, indent=2) if body else "(출력 없음)"
        err = str(result.get("stderr") or "").strip()
        if err:
            text += "\n\n[오류 출력]\n" + err
        self._show_text_dialog("메모리 계획 미리보기 (--gpu-plan)", text)

    def _show_text_dialog(self, title: str, text: str):
        """읽기 전용 결과 텍스트를 복사/닫기 버튼과 함께 보여준다."""
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(760, 520)
        lay = QVBoxLayout(dlg)
        edit = QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(text)
        lay.addWidget(edit)
        row = QHBoxLayout()
        copy_btn = QPushButton("복사")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(edit.toPlainText()))
        close_btn = QPushButton("닫기")
        close_btn.clicked.connect(dlg.accept)
        row.addStretch(1)
        row.addWidget(copy_btn)
        row.addWidget(close_btn)
        lay.addLayout(row)
        dlg.exec()

    def _on_basalt_version(self, version):
        """조회한 현재 Basalt 버전을 제목 아래와 상태 헤더 칩에 표시한다."""
        text = str(version or "").strip()
        shown = f"Basalt {text}" if text else "Basalt 버전 확인 불가"
        label = getattr(self, "version_label", None)
        if label is not None:
            label.setText(shown)
        chip = getattr(self, "_version_chip", None)
        if chip is not None:
            chip.setText(f"Basalt {text}" if text else "Basalt -")

    # -- 서버 시작/끄기(기능 2) ---------------------------------------------
    def _editing_default_config(self) -> bool:
        try:
            return Path(self.path).resolve() == config_io.DEFAULT_CONFIG.resolve()
        except OSError:
            return False

    def _on_start_server(self):
        if not self.load_ok or self._busy_ui or self._server_op:
            return
        if self._health_state not in ("", "down"):
            # ok뿐 아니라 http-*/stalled도 포트를 쓰는 서버가 있다는 뜻 → 바로 시작 금지.
            reply = QMessageBox.question(
                self, "서버 재시작", "서버가 이미 실행 중입니다. 끄고 다시 시작할까요?")
            if reply == QMessageBox.StandardButton.Yes:
                self._begin_restart()
            return
        dirty = self._check_dirty()
        if dirty:
            # 저장 없이 띄우면 서버가 이전 설정으로 읽는다 → 먼저 저장을 권한다.
            reply = QMessageBox.question(
                self, "저장 후 시작",
                "먼저 저장해야 서버가 새 설정으로 뜹니다. 저장할까요?")
            if reply != QMessageBox.StandardButton.Yes:
                return
            self._pending_after_save = "start"
            self._on_save()  # 저장 확인 대화상자가 이어서 나온다
            return
        self._do_start()

    def _do_start(self):
        if self._server_op or self._busy_ui:
            return
        self._server_op = "starting"
        self._update_button_states()
        self.statusBar().showMessage("서버 시작 중…(모델 로드에 수십 초)", 0)
        if not self.ctrl.start_server():
            self._server_op = None
            self._update_button_states()

    def _begin_restart(self):
        if self._server_op or self._busy_ui or not self.load_ok:
            return
        self._server_op = "restarting"
        self._update_button_states()
        self.statusBar().showMessage("서버 끄는 중…(재시작)", 0)
        if not self.ctrl.restart_server():
            self._server_op = None
            self._update_button_states()

    def _on_stop_server(self):
        if not self.load_ok or self._busy_ui or self._server_op:
            return
        self._server_op = "stopping"
        self._update_button_states()
        self._poll_timer.stop()
        self.statusBar().showMessage("서버 끄는 중…", 0)
        if not self.ctrl.stop_server():
            self._server_op = None
            self._update_button_states()

    def _on_server_started(self, payload):
        st = payload.get("status") if isinstance(payload, dict) else ""
        if st == "launched":
            # Popen이 끝나도 모델 로드 중이므로 건강 확인이 성공할 때까지
            # starting 상태를 유지해 시작 버튼의 중복 실행을 막는다.
            self._server_op = "starting"
            self._update_button_states()
            self.statusBar().showMessage("서버 시작 중…(모델 로드에 수십 초)", 0)
            self._begin_poll()
        else:
            self._server_op = None
            self._update_button_states()
            self.statusBar().showMessage(f"서버 시작 요청: {st or '알 수 없음'}", 5000)

    def _on_server_stopped(self, payload):
        res = payload if isinstance(payload, dict) else {}
        st = res.get("status")
        if st == "needs_force":
            # 강제 종료는 한 번 더 묻고 진행한다(Defender 경고 가능 안내).
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("강제 종료 확인")
            box.setText("일반 종료가 되지 않아 강제 종료를 시도합니다.\n"
                        "(보안 프로그램이 경고할 수 있습니다)")
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.button(QMessageBox.StandardButton.Yes).setText("계속")
            box.button(QMessageBox.StandardButton.No).setText("취소")
            if box.exec() == QMessageBox.StandardButton.Yes:
                self.statusBar().showMessage("서버 끄는 중…(강제 종료)", 0)
                self.ctrl.force_stop(res.get("pids") or {})
            else:
                self.ctrl.cancel_server_op()
            return
        self._server_op = None
        self._update_button_states()
        if st == "stopped":
            self.statusBar().showMessage(str(res.get("detail") or "서버를 껐습니다."), 8000)
            self._on_check()
        elif st == "already":
            self.statusBar().showMessage("서버가 이미 꺼져 있습니다.", 5000)
            self._on_check()
        elif st == "busy":
            notes = "\n".join(f"- {n}" for n in (res.get("notes") or []))
            QMessageBox.warning(
                self, "서버 끄기 실패",
                "강제 종료 후에도 포트가 점유되어 있습니다.\n"
                "작업 관리자에서 basalt.exe / basalt-serve.bat 관련 프로세스를 직접 종료해 주세요.\n\n"
                f"{res.get('detail') or ''}" + (f"\n{notes}" if notes else ""))
            self._on_check()
        elif st == "cancelled":
            self.statusBar().showMessage(
                str(res.get("detail") or "강제 종료가 취소되었습니다."), 5000)
            self._on_check()

    # -- 시작 후 헬스 폴링(2초 간격, 최대 90초) ------------------------------
    def _begin_poll(self):
        self._poll_left = POLL_MAX_TICKS
        self._poll_timer.start()

    def _poll_tick(self):
        if self._health_state == "ok":
            self._poll_timer.stop()
            return
        self._poll_left -= 1
        if self._poll_left <= 0:
            self._poll_timer.stop()
            if self._server_op:
                self._server_op = None
                self._update_button_states()
            self.statusBar().showMessage(
                "서버가 90초 안에 실행 상태가 되지 않았습니다."
                " '서버 확인'으로 상태를 확인해 주세요.", 10000)
            return
        self._on_check()  # 기존 확인 경로 재사용(라벨 갱신 + ctrl.check)

    def _value(self, path: tuple):
        w = self.inputs.get(path)
        if w is None:
            return None
        if isinstance(w, QLineEdit):
            text = w.text().strip()
            if path == KV_POOL_PATH:
                return _kv_pool_value(text)
            if path == EXPERT_CACHE_PATH:
                return _expert_cache_value(text)
            if path == PEER_RESERVE_PATH:
                return _peer_reserve_value(text)
            if path == SEED_PATH:
                return _optional_int_value(text)
            return text
        if isinstance(w, QComboBox):
            return w.currentText()
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QDoubleSpinBox):
            return round(w.value(), 2)
        if isinstance(w, QSpinBox):
            return w.value()
        return None

    def _save_window_state(self):
        """현재 창 형태(크기·위치·최대화 여부)를 QByteArray로 저장한다."""
        try:
            _save_window_geometry(self.saveGeometry())
        except Exception:  # noqa: BLE001 - 저장 실패로 닫기를 막지 않는다
            pass

    # -- 표 열 너비 기억(드래그로 조절한 상태를 껏다 켜도 유지) --------------
    def _on_table_resized(self, _index, _old, _new):
        """열 너비가 바뀌면 0.4초 뒤 일괄 저장(드래그 중 반복 저장 방지)."""
        if self._tables_ready:
            self._table_width_timer.start()

    def _save_table_widths_now(self):
        """세 표의 현재 열 너비를 저장한다."""
        try:
            _save_table_widths({
                "slots": [self.slots_table.columnWidth(c)
                          for c in range(self.slots_table.columnCount())],
                "hw": [self.hw_table.columnWidth(c)
                       for c in range(self.hw_table.columnCount())],
                "req": [self.req_table.columnWidth(c)
                        for c in range(self.req_table.columnCount())],
            })
        except Exception:  # noqa: BLE001 - 저장 실패로 닫기를 막지 않는다
            pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._geo_timer.start()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._geo_timer.start()

    def _accept_close(self, event):
        """실제로 닫기가 확정된 뒤에만 폴링과 스트림을 정리한다."""
        self._poll_timer.stop()
        self._uptime_timer.stop()
        try:
            self.ctrl.stop_streams()
        except Exception:  # noqa: BLE001 - 정리 실패로 닫기를 막지 않는다
            pass
        self._close_log_file()
        event.accept()

    def closeEvent(self, event):
        """미저장 변경을 확인하고, 저장 후 닫기는 저장 완료까지 미룬다."""
        self._save_window_state()
        if self._tables_ready:
            self._save_table_widths_now()
        if not self.load_ok:
            event.ignore()
            reply = QMessageBox.question(self, "닫기", "설정을 읽지 못했습니다. 닫으시겠습니까?")
            if reply == QMessageBox.StandardButton.Yes:
                self._accept_close(event)
            return
        dirty = self._check_dirty()
        if dirty:
            reply = QMessageBox.question(self, "변경 사항",
                f"저장하지 않고 닫으면 변경 사항이 모두 사라집니다.\n"
                f"변경된 항목: {len(dirty)}\n\n"
                "저장하시겠습니까?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
            if reply == QMessageBox.StandardButton.Save:
                event.ignore()
                if self._busy_ui:
                    # 이전 저장 스냅샷에 방금 편집한 값이 없을 수 있으므로
                    # 그 완료를 닫기 저장으로 재사용하지는 않는다.
                    self.statusBar().showMessage(
                        "현재 작업이 끝난 뒤 다시 닫아 주세요.", 5000)
                    return
                self._close_after_save = True
                self._on_save()
                # 확인 취소·변경 없음·즉시 오류처럼 비동기 저장이 시작되지 않았으면
                # 다음 닫기 시도에 영향을 남기지 않는다.
                if not self._busy_ui:
                    self._close_after_save = False
                return
            if reply == QMessageBox.StandardButton.Discard:
                self._accept_close(event)
                return
            event.ignore()
            return
        self._accept_close(event)

    def _field_is_changed(self, f: Field) -> bool:
        """필드값이 마지막으로 불러온/저장한 값과 다른지."""
        if f.path not in self.inputs:
            return False
        val = self._value(f.path)
        neutral = {"int": 0, "float": 0.0, "check": False, "line": "", "combo": ""}
        # _gather에서 파일에 쓰지 않는 '원래 없던 중립값'은 변경으로 세지 않는다.
        if f.path not in self._orig_paths and val == neutral.get(f.kind):
            return False
        return config_io.get_path(self.cfg, f.path) != val

    def _refresh_field_marks(self, *_args):
        """바뀐 필드에만 changed 속성을 켜서 색으로 표시한다."""
        def _apply_mark(widget, desired):
            if widget is not None and widget.property("changed") != desired:
                widget.setProperty("changed", desired)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
                widget.update()

        labels = getattr(self, "_field_labels", {}) or {}
        for f in FIELDS:
            desired = "true" if self._field_is_changed(f) else "false"
            _apply_mark(self.inputs.get(f.path), desired)
            _apply_mark(labels.get(f.path), desired)

    def _check_dirty(self) -> list[str]:
        """현재 화면과 self.cfg 사이의 실제 저장 대상 변경 사항을 반환한다."""
        lines = []
        for f in FIELDS:
            if self._field_is_changed(f):
                before = config_io.get_path(self.cfg, f.path)
                lines.append(f"{f.path[-1]}: {before} → {self._value(f.path)}")
        return lines

    def _on_save(self):
        if self._busy_ui and (self._close_after_save or self._pending_after_save):
            # 닫기/서버 시작으로 이어지는 저장을 두 번 실행하지 않는다.
            # 기존 저장의 완료·실패 신호가 플래그를 관리하도록 그대로 둔다.
            self.statusBar().showMessage("저장이 끝나기를 기다리고 있습니다…", 3000)
            return
        if not self.load_ok:
            self._pending_after_save = None  # 저장 불가 → 저장 후 시작 체인도 중단
            QMessageBox.warning(self, "저장 불가", "설정을 읽을 수 없어 저장할 수 없습니다. 파일 경로를 확인해 주세요.")
            return
        new_cfg = self._gather()
        before = self.cfg
        diff_lines = config_io.diff(before, new_cfg, [f.path for f in FIELDS])
        warnings = config_io.validate(new_cfg)
        # M2: 선택지에 없던 값 표시
        extra = self._unknown_combo_line()
        if extra:
            diff_lines = [extra] + diff_lines
        # M8: 스핀박스 자동 조정 표시
        clamped = self._clamped_lines()
        if clamped:
            diff_lines = clamped + diff_lines
        if not diff_lines:
            if self._pending_after_save == "start":
                # 저장할 변경이 없으니 곧바로 서버 시작으로 넘어간다.
                self._pending_after_save = None
                self._do_start()
                return
            QMessageBox.information(self, "변경 없음", "바꾼 내용이 없습니다.")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("저장할까요?")
        box.setText("아래 내용으로 설정 파일을 고칩니다(이전 파일은 자동 백업).")
        box.setInformativeText("\n".join(diff_lines))
        if warnings:
            box.setDetailedText("\n".join(f"- {w}" for w in warnings))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("저장")
        box.button(QMessageBox.StandardButton.No).setText("취소")
        if box.exec() != QMessageBox.StandardButton.Yes:
            self._pending_after_save = None  # 저장 취소 → 저장 후 시작 체인도 중단
            return
        self.ctrl.save(new_cfg, diff_lines)

    def _on_saved(self, payload):
        if isinstance(payload, tuple) and len(payload) == 3:
            # (backup_path, saved_cfg, diff_lines)
            backup, saved_cfg, diff_lines = payload
            self.cfg = copy.deepcopy(saved_cfg)
            self.load_ok = True
            self._remember_orig_paths(self.cfg)
            self._refresh_backups()
            self.statusBar().showMessage(
                f"저장 완료 - 서버를 재시작해야 적용됩니다. 백업: {Path(backup).name if backup else '없음(새 파일)'}",
                10000)
        else:
            # 예전 형태 호환
            backup = payload
            self._refresh_backups()
            self.statusBar().showMessage(
                f"저장 완료 - 서버를 재시작해야 적용됩니다. 백업: {Path(backup).name if backup else '없음(새 파일)'}",
                10000)
        self._refresh_field_marks()
        close_after_save = self._close_after_save
        self._close_after_save = False
        if close_after_save:
            # 디스크 저장이 끝난 지금 닫아야 사용자가 고른 '저장 후 닫기'가 보장된다.
            self._pending_after_save = None
            self.close()
            return
        pending = self._pending_after_save
        self._pending_after_save = None
        if pending == "start":
            self._do_start()
            return
        # 서버가 실행 중이면 저장한 설정을 바로 적용할 수 있게 재시작을 권한다.
        self._maybe_offer_restart_after_save()

    def _maybe_offer_restart_after_save(self):
        """서버 실행 중에 저장했다면 재시작을 권한다(기본 설정 파일을 열 때만)."""
        if (self._pending_after_save is not None or self._server_op is not None
                or self._busy_ui or self._health_state != "ok"
                or not self._editing_default_config()):
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("서버 재시작")
        box.setText("서버가 실행 중입니다. 지금 재시작할까요?(모델/설정 변경 적용)")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("재시작")
        box.button(QMessageBox.StandardButton.No).setText("나중에")
        if box.exec() == QMessageBox.StandardButton.Yes:
            self._begin_restart()

    def _set_server_big_state(self, state: str):
        """메인 화면 우측 상단 큰 배지: 실행 중(초록)/꺼짐(빨강)/확인 중(노랑)."""
        text = {"ok": "● 서버 실행 중", "down": "● 서버 꺼짐"}.get(
            state, "● 서버 확인 중…")
        visual_state = state if state in ("ok", "down") else "checking"
        self.server_big_label.setText(text)
        self.server_big_label.setProperty("state", visual_state)
        # 동적 QSS 속성이 바뀐 뒤 배지 색을 다시 계산한다.
        self.server_big_label.style().unpolish(self.server_big_label)
        self.server_big_label.style().polish(self.server_big_label)
        if state != "ok":
            self._server_started_at = None
        self._refresh_uptime_label()

    def _refresh_uptime_label(self):
        """헤더의 서버 경과 시간 라벨을 갱신한다(실행 중이 아니면 숨김)."""
        label = self.server_uptime_label
        if self._health_state != "ok" or self._server_started_at is None:
            label.setVisible(False)
            self._uptime_timer.stop()
            return
        elapsed = max(0, int(time.time() - self._server_started_at))
        hours, minutes = divmod(elapsed // 60, 60)
        if hours >= 24:
            days, hours = divmod(hours, 24)
            text = f"{days}일 {hours:02d}시 {minutes:02d}분간 서버 실행 중"
        else:
            text = f"{hours:02d}시 {minutes:02d}분간 서버 실행 중"
        label.setText(text)
        label.setVisible(True)
        if not self._uptime_timer.isActive():
            self._uptime_timer.start()

    def _on_health(self, state: str):
        self._health_state = str(state)
        self._set_server_big_state(state)
        if self._poll_timer.isActive() and state == "ok":
            # 시작 대기 폴링: '실행 중' 전환을 확인했으니 폴링을 끝낸다.
            self._poll_timer.stop()
            if self._server_op:
                self._server_op = None
            self.statusBar().showMessage("서버가 실행 중입니다.", 8000)
            # 방금 뜬 서버의 실제 버전을 /props로 다시 읽는다.
            try:
                host, port = self._status_host_port()
                self.ctrl.fetch_version(host, port)
            except Exception:  # noqa: BLE001
                pass
        self._update_button_states()

    def _on_error(self, kind_msg):
        if isinstance(kind_msg, tuple) and len(kind_msg) == 2:
            kind, msg = kind_msg
        else:
            kind, msg = "unknown", str(kind_msg)
        self.statusBar().showMessage(f"오류: {msg}", 10000)
        if kind == "bench":
            # 벤치마크 실패/거부(서버 실행 중 등): 탭 안 요약 라벨에 인라인으로 보인다.
            self._on_bench_failed(msg)
            return
        if kind in ("unload", "cache_clear"):
            # 서버가 꺼져 있는 등 실패: 성공 시그널이 오지 않으므로 버튼 상태를 직접 복구한다.
            self._restore_action_buttons()
            return
        if kind in ("start", "stop"):
            # 서버 시작/끄기 실패: 진행 표시를 풀고 모달로 알린다.
            self._server_op = None
            self._update_button_states()
            QMessageBox.critical(self, "서버 작업 오류", msg)
            return
        if kind == "load":
            # 로드 실패: 메시지 내용과 무관하게 항상 마지막 정상 경로로 되돌린다.
            # 첫 로드 실패 등으로 마지막 정상 경로가 없으면 복원은 생략한다.
            self.load_ok = False
            if self._last_good_path:
                self.path_edit.setText(self._last_good_path)
            self._update_button_states()
            QMessageBox.critical(self, "설정 파일 문제", msg)
            return
        if kind in ("save", "restore"):
            self._pending_after_save = None  # 저장 실패 → 저장 후 시작 체인도 중단
            self._close_after_save = False   # 저장 실패 시 창은 열어 두고 오류를 보인다.
            QMessageBox.critical(self, "설정 파일 문제", f"파일: {self.path_edit.text()}\n{msg}")
            self.load_ok = True  # 이미 로드된 것이므로 다시 읽어야 함
            self._update_button_states()

    def _refresh_backups(self, backups: list[str] = None):
        self.backup_combo.clear()
        items = backups if backups is not None else [str(p) for p in config_io.backups(self.path)]
        for b in items[:15]:
            p = Path(b)
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            self.backup_combo.addItem(f"{p.name}  ({size} 바이트)", b)
        if not items:
            self.backup_combo.addItem("(백업 없음)", "")

    def _on_restore(self):
        data = self.backup_combo.currentData()
        if not data:
            QMessageBox.information(self, "되돌리기", "되돌릴 백업이 없습니다.")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("정말 되돌릴까요?")
        box.setText(f"이 백업으로 설정을 되돌립니다:\n{Path(data).name}\n"
                    "현재 파일은 그 전에 한 번 더 백업됩니다.")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("되돌리기")
        box.button(QMessageBox.StandardButton.No).setText("취소")
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.ctrl.restore(data)


def main():
    # Qt6는 이미 High DPI 스케일링을 기본으로 지원한다.
    # Qt5 호환을 위한 속성은 필요하지 않다.
    app = QApplication(sys.argv)
    app.setApplicationName("Basalt 설정 도우미")
    app.setFont(QFont("Malgun Gothic", 10))
    app.setStyleSheet(STYLESHEET)
    path = sys.argv[1] if len(sys.argv) > 1 else str(config_io.DEFAULT_CONFIG)
    ctrl = Controller(path, parent=app)
    win = MainWindow(ctrl, path)
    win.show()
    # m8: selftest 환경 변수 설정 시 헬스체크 타임아웃(최대 3초)보다 넉넉한
    # 6초 후, 살아 있는 워커를 정리한 뒤 종료한다(오프스크린 검증용, 워커가
    # 살아 있는 채 종료돼 abort가 날 여지를 없앤다).
    if os.environ.get("BASALT_GUI_SELFTEST"):
        def _selftest_quit():
            ctrl.shutdown()  # 일반 워커 + 스트림 워커까지 함께 정리
            app.quit()
        QTimer.singleShot(6000, _selftest_quit)
    exit_code = app.exec()
    # 창만 닫고 바로 sys.exit하면 실행 중인 QThread가 파괴될 수 있으므로
    # 일반 종료 경로에서도 일반 워커와 스트림을 모두 정리한다.
    try:
        win._close_log_file()
    except Exception:  # noqa: BLE001
        pass
    ctrl.shutdown()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()