"""Basalt 설정 도우미 - PySide6 뷰 + 앱 시작점.

초보자용: 모든 항목에 한글 설명(라벨에 마우스를 올리면)과 하드웨어에 맞는 추천값 버튼.
저장은 항상 백업 후 BOM 없는 UTF-8로(엔진이 BOM을 거부하는 문제 방지).
백업 목록 같은 디스크 I/O는 컨트롤러 Signal로 받고, 폼 값 계산만 모델 순수 함수를 쓴다.
"""

from __future__ import annotations

import copy
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import config_io
from .controller import Controller, _is_newer_version, _parse_version_nums
from .gpu_plan_dialog import GpuPlanDialog
from .status_panel import StatusPanelMixin
from .pricing_dialog import PricingMixin
from .bench_panel import BenchPanelMixin
from .log_panel import LogPanelMixin
from .settings_form import (
    SettingsFormMixin,
    _adapter_value,
    _expert_cache_value,
    _kv_pool_value,
    _optional_int_value,
    _peer_reserve_value,
)
from .ui_styles import STYLESHEET
from .window_state import (
    _gui_log_path, _load_window_geometry,
    _save_table_widths, _save_window_geometry,
)
from .fields import (
    ADAPTER_PATH, EXPERT_CACHE_PATH, FIELDS, KV_DISK_PATH, KV_POOL_PATH,
    KV_RESIDENT_PATH, LISTEN_FD_PATH, MODEL_PATH,
    PEER_RESERVE_PATH, PROFILE_PATH, SEED_PATH, SECTIONS, Field,
    _field_tooltip,
)


POLL_INTERVAL_MS = 2000              # 시작 후 헬스 폴링 간격
POLL_MAX_TICKS = 45                  # 2초 × 45 = 90초

class MainWindow(PricingMixin, BenchPanelMixin, StatusPanelMixin, LogPanelMixin, SettingsFormMixin, QMainWindow):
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
        self._touched_paths: set[tuple] = set()  # 사용자가 직접 손댄 항목
        self._preset_removed: set[tuple] = set()  # 엔진 기본값 프리셋으로 지우기로 한 경로
        self._loading_form = False             # 로드 중 프로그램적으로 채우는 중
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
        self._check_release_once()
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
        self.version_label.setOpenExternalLinks(True)
        title_col.addWidget(self.version_label)
        self._local_basalt_version = ""
        self._latest_release = {}
        self._release_check_done = False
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

    def _connect(self):
        self.ctrl.loaded.connect(self._on_loaded)
        self.ctrl.saved.connect(self._on_saved)
        self.ctrl.restored.connect(self._on_loaded)
        self.ctrl.health.connect(self._on_health)
        version_signal = getattr(self.ctrl, "basalt_version", None)
        if version_signal is not None:
            version_signal.connect(self._on_basalt_version)
        release_signal = getattr(self.ctrl, "release_info", None)
        if release_signal is not None:
            release_signal.connect(self._on_release_info)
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
        self._touched_paths = set()
        self._preset_removed = set()
        self.clamped = {}
        self._unknown_combo = {}
        self._loading_form = True
        try:
            for f in FIELDS:
                w = self.inputs[f.path]
                v = config_io.get_path(self.cfg, f.path)
                self._set_widget(w, f, v)
            self._sync_model_combo(model_packs)
            self._sync_bench_models(model_packs)
            self._sync_profile_combo(profiles)
        finally:
            self._loading_form = False
        self._touched_paths = set()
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

    def _on_check(self, fetch_version: bool = False, reset_badge: bool = True):
        host = str(self._value(("server", "host")) or "127.0.0.1")
        try:
            port = int(self._value(("server", "port")) or 8080)
        except (TypeError, ValueError):
            port = 8080
        if reset_badge:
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
        # 초보자용 요약(배지·게이지·표)으로 풀어 보여주고, 원문 JSON은 대화상자 안에서
        # 접어 볼 수 있다(이전에는 JSON 텍스트만 보여줬다).
        GpuPlanDialog(result, self).exec()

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

    def _check_release_once(self):
        """프로그램 시작 시 한 번만 원본 Basalt 최신 릴리즈를 확인한다."""
        if self._release_check_done:
            return
        self._release_check_done = True
        try:
            self.ctrl.fetch_latest_release()
        except Exception:  # noqa: BLE001 - 업데이트 확인 실패는 앱 사용을 막지 않는다
            pass

    def _on_release_info(self, info: dict):
        """최신 릴리즈 정보를 받아 두고, 필요하면 업데이트 안내를 표시한다."""
        self._latest_release = info if isinstance(info, dict) else {}
        self._refresh_update_notice()

    def _refresh_update_notice(self):
        """현재 버전과 최신 릴리즈를 비교해 버전 라벨 하나에 상태를 표시한다."""
        label = getattr(self, "version_label", None)
        if label is None:
            return
        current = str(getattr(self, "_local_basalt_version", "") or "").strip()
        release = self._latest_release if isinstance(self._latest_release, dict) else {}
        latest = str(release.get("version") or "").strip()
        url = str(release.get("html_url") or release.get("url") or "").strip()
        published = str(release.get("published_date") or "").strip()
        comparable = bool(_parse_version_nums(latest) and _parse_version_nums(current))

        if not current:
            label.setText("Basalt 버전 확인 불가")
            label.setToolTip("")
            return

        base = f"Basalt {current}"
        if not comparable:
            label.setText(base)
            label.setToolTip("")
            return

        date_text = f" ({published} 출시)" if published else ""
        if _is_newer_version(latest, current):
            link = (
                f'<a href="{url}">v{latest}{date_text} 업데이트 확인</a>' if url
                else f"v{latest}{date_text} 업데이트 가능"
            )
            label.setText(f"{base} · 새 릴리즈 {link}")
            tooltip = f"원본 Basalt 최신 릴리즈: v{latest}"
            if published:
                tooltip += f" (출시일: {published})"
            label.setToolTip(tooltip)
            return

        # 최신 릴리즈와 같거나 로컬이 더 새로우면 최신 상태로 표시한다.
        tooltip = f"원본 Basalt 최신 릴리즈: v{latest}"
        if published:
            tooltip += f" (출시일: {published})"
        label.setText(f"{base} · 최신 버전 사용 중")
        label.setToolTip(tooltip)

    def _on_basalt_version(self, version):
        """조회된 현재 Basalt 버전을 헤더 라벨과 상태 카드 칩에 표시한다."""
        text = str(version or "").strip()
        self._local_basalt_version = text
        label = getattr(self, "version_label", None)
        if label is not None and not text:
            label.setText("Basalt 버전 확인 불가")
        chip = getattr(self, "_version_chip", None)
        if chip is not None:
            chip.setText(f"Basalt {text}" if text else "Basalt -")
        self._refresh_update_notice()


    # -- 서버 시작/끄기(기능 2) ---------------------------------------------
    def _editing_default_config(self) -> bool:
        try:
            return Path(self.path).resolve() == config_io.DEFAULT_CONFIG.resolve()
        except OSError:
            return False

    def _on_start_server(self):
        if not self.load_ok or self._busy_ui:
            return
        if self._server_op:
            # 시작/끄기/재시작 진행 중 버튼이 잠긴 이유를 상태바로 알린다(무음 무시 방지).
            self.statusBar().showMessage(
                {"starting": "서버 시작 대기 중…", "restarting": "서버 재시작 중…",
                 "stopping": "서버 끄는 중…"}.get(self._server_op, "서버 작업 중…"), 4000)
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
            # Popen 직후 콘솔(cmd) 프로세스가 이미 죽었는지 확인한다.
            # 서버가 에러로 즉시 종료돼 창이 자동으로 닫히면 90초 폴링 없이
            # 바로 실패로 복구한다(버튼 고정 방지).
            dead, rc = self.ctrl.start_console_dead()
            if dead:
                self._server_op = None
                self._update_button_states()
                code_text = f" (종료 코드 {rc})" if rc is not None else ""
                self.statusBar().showMessage(
                    f"서버 시작 실패{code_text}: 콘솔 창이 자동으로 닫혔습니다.", 10000)
                QMessageBox.critical(
                    self, "서버 시작 실패",
                    f"Basalt 서버가 시작 직후 종료됐습니다{code_text}.\n"
                    "콘솔 창에 표시된 오류를 확인하고 다시 시도해 주세요.")
                return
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
        if st in ("stopped", "already"):
            # 끄기 워커가 포트 닫힘을 확인한 순간이므로, 헬스 재확인을 기다리지 않고
            # 배지·버튼·경과 시간을 곧바로 '꺼짐'으로 반영한다.
            self._on_health("down")
            self._set_connection_status("연결: 서버 꺼짐", "down")
        else:
            self._update_button_states()
        if st == "stopped":
            self.statusBar().showMessage(str(res.get("detail") or "서버를 껐습니다."), 8000)
            self._on_check(reset_badge=False)
        elif st == "already":
            self.statusBar().showMessage("서버가 이미 꺼져 있습니다.", 5000)
            self._on_check(reset_badge=False)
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
        # 시작 콘솔(cmd)이 먼저 죽었는지 확인한다: 서버가 에러로 즉시 종료돼
        # 창이 자동으로 닫힌 경우 90초를 기다리지 않고 바로 실패로 복원한다.
        dead, rc = self.ctrl.start_console_dead()
        if dead:
            self._poll_timer.stop()
            if self._server_op:
                self._server_op = None
            self._update_button_states()
            code_text = f" (종료 코드 {rc})" if rc is not None else ""
            self.statusBar().showMessage(
                f"서버 콘솔이 종료돼 시작을 중단합니다{code_text}.", 10000)
            self._on_check()  # 배지·버튼을 실제 상태(꺼짐)로 갱신
            QMessageBox.critical(
                self, "서버 시작 실패",
                f"Basalt 서버 프로세스가 시작 직후 종료됐습니다{code_text}.\n"
                "콘솔 창에 표시된 오류를 확인한 뒤 다시 시도해 주세요.")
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
            if path == KV_RESIDENT_PATH:
                return _optional_int_value(text)
            if path == ADAPTER_PATH:
                return _adapter_value(text)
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
        if f.path in getattr(self, "_preset_removed", ()):
            # 엔진 기본값 프리셋: 설정 파일에 키가 남아 있으면 저장 때 지워진다.
            return config_io.has_path(self.cfg, f.path)
        val = self._value(f.path)
        # _gather에서 파일에 쓰지 않는 '원래 없던 중립값'은 변경으로 세지 않는다.
        if self._missing_value_is_neutral(f):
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
                if f.path in getattr(self, "_preset_removed", ()):
                    lines.append(f"{f.path[-1]}: {before} → 지움(엔진 기본값)")
                else:
                    lines.append(f"{f.path[-1]}: {before} → {self._value(f.path)}")
        return lines

    def _on_save(self):
        if self._busy_ui:
            # Ctrl+S 단축키로도 진입할 수 있으므로 작업 중엔 항상 막는다.
            # 닫기/서버 시작으로 이어지는 저장의 완료·실패 신호는 플래그가 관리한다.
            self.statusBar().showMessage("작업이 끝나기를 기다리고 있습니다…", 3000)
            return
        if not self.load_ok:
            self._pending_after_save = None  # 저장 불가 → 저장 후 시작 체인도 중단
            QMessageBox.warning(self, "저장 불가", "설정을 읽을 수 없어 저장할 수 없습니다. 파일 경로를 확인해 주세요.")
            return
        new_cfg = self._gather()
        seed_val = config_io.get_path(new_cfg, SEED_PATH)
        if isinstance(seed_val, str) and seed_val.strip():
            # seed는 config_io가 정수만 허용한다. 글자를 저장하면 다음 로드에서
            # GUI가 자기 설정 파일을 열지 못하므로 저장 전에 막는다.
            self._pending_after_save = None
            QMessageBox.warning(
                self, "저장 불가",
                "시드는 정수만 입력할 수 있습니다(예: 42). 비우면 요청마다 랜덤입니다.\n"
                f"입력한 값: {seed_val}")
            return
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
        # 저장 후에는 위젯 값이 파일에 반영됐으므로 자동 조정 표시와 편집 표시를 비운다.
        # 남겨 두면 다음 저장 때도 같은 '자동 조정됨' 줄이 변경으로 다시 떠오른다.
        self.clamped = {}
        self._touched_paths = set()
        self._preset_removed = set()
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
        """메인 화면 우측 상단 큰 배지: 실행 중(초록)/꺼짐·이상(빨강)/확인 중(노랑)."""
        if state == "ok":
            text, visual_state = "● 서버 실행 중", "ok"
        elif state == "down":
            text, visual_state = "● 서버 꺼짐", "down"
        elif state.startswith("http-"):
            # 포트는 열렸지만 /health가 200이 아닌 서버(프록시·고장 등).
            text, visual_state = f"● 서버 응답 이상 ({state})", "down"
        elif state == "stalled":
            # 포트는 열렸지만 /health가 시간 안에 응답하지 않는 서버.
            text, visual_state = "● 서버 응답 지연", "down"
        else:
            text, visual_state = "● 서버 확인 중…", "checking"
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
        if kind in ("pricing", "totals_reset"):
            # 비-HTTP 실패(연결 거부 등): 대화상자가 열려 있으면 안에 사유를 보여준다.
            self._show_pricing_error(msg)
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