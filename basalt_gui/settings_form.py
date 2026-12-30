"""Basalt 설정 도우미 - 설정 탭(탭1) 조립 믹스인.

모델·엔진 폼, 서버 연결 박스, 프리셋·추천 버튼, 모델/프로필 찾아보기, 백업·저장 줄을
만들고 화면 위젯 값과 설정 dict를 오가게 한다. 저장·서버 시작 체인은 view.py의
MainWindow가 담당하고, 이 믹스는 MainWindow의 속성(self.inputs, self.cfg 등)을 공유한다.
폼 값 변환 순수 함수와 기준 사양 문구도 여기에 두고 view가 재수입해 기존 import 경로를
유지한다(tests/test_status_panel.py가 basalt_gui.view에서 직접 임포트한다).
"""

from __future__ import annotations

import copy
import json
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from . import config_io
from .adapter_dialog import (
    AdapterListDialog,
    adapter_entries_from_text,
    adapter_entries_to_text,
    adapter_entries_to_value,
)
from .fields import (
    ADAPTER_PATH, EXPERT_CACHE_PATH, FIELDS, KV_DISK_PATH, KV_POOL_PATH,
    KV_RESIDENT_PATH, LISTEN_FD_PATH, MODEL_PATH,
    PEER_RESERVE_PATH, PROFILE_PATH, SEED_PATH, SECTIONS, Field,
    _field_tooltip,
)
from .ui_widgets import _set_button_icon


# -- 폼 값 변환 순수 함수 ----------------------------------------------------
# MACHINE_OPTIMAL 벤치마크를 측정한 기준 PC 사양(추천 문구에 표시한다).
REFERENCE_SPEC_TEXT = "Ryzen 5 9600 · RTX 5060 8GB · RAM 32GB"


def _kv_pool_value(text):
    """KV 풀 입력칸 글자를 설정값(True/'full'/토큰 수)으로 바꾼다(0.8.0 신설 항목)."""
    t = str(text or "").strip()
    low = t.lower()
    if low in ("on", "true"):
        return True
    if low in ("off", "false"):
        # 0.8.0에서 제거된 예전 값도 bool 그대로 왕복시켜 validate() 안내를 유지한다.
        return False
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
    if t.isdigit() or (t[:1] in ("+", "-") and t[1:].isdigit()):
        try:
            return int(t)
        except ValueError:
            return t
    return t


def _expert_cache_value(text):
    """전문가 VRAM 캐시 입력칸 글자를 설정값(int 또는 'auto' 문자열)으로 바꾼다(0.8.0 신설 항목)."""
    return _optional_int_value(text)  # 'auto' 등은 그대로 보낸다(엔진이 N|auto를 받는다)


def _adapter_value(text):
    """LoRA/제어 벡터 입력칸 글자를 경로 문자열 또는 JSON 객체·목록으로 바꾼다(0.12.0).

    '{'나 '['로 시작하면 JSON으로 읽고, 해석에 실패하면 글자를 그대로 보낸다(저장 전 validate가 안내).
    """
    t = str(text or "").strip()
    if not t:
        return ""
    if t[:1] in ("{", "["):
        try:
            return json.loads(t)
        except ValueError:
            return t
    return t


def _adapter_text(value) -> str:
    """설정의 adapter 값(경로·객체·목록)을 입력칸에 보여줄 글자로 바꾼다."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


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

class SettingsFormMixin:
    """설정 탭 조립 + 폼 값 입출력 믹스인 — MainWindow의 self.* 속성을 공유한다."""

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
        # 서버 필드는 2열(라벨+입력) × 2묶음 그리드로 정리한다.
        # 라벨 폭과 입력 높이를 통일하고, 입력칸은 남는 폭을 똑같이 나눠 쓴다.
        server_grid = QGridLayout()
        server_grid.setContentsMargins(0, 0, 0, 0)
        server_grid.setHorizontalSpacing(10)
        server_grid.setVerticalSpacing(6)
        _server_rows = [
            (("server", "host"), ("server", "port")),
            (("server", "web-host"), ("server", "web-port")),
            (("server", "max-loaded-models"), ("server", "max-queue")),
            (("server", "queue-timeout"), ("server", "health-loading")),
            (("server", "log-colors"), ("server", "listen-fd")),
        ]
        _server_pos = {}
        for _row, (_left, _right) in enumerate(_server_rows):
            _server_pos[_left] = (_row, 0)
            _server_pos[_right] = (_row, 1)
        _server_pos[("server", "totals-file")] = (len(_server_rows), 0)
        _checks_row = len(_server_rows) + 1
        _server_pos[("server", "open")] = (_checks_row, 0)
        _server_pos[("server", "pool-spread")] = (_checks_row, 1)
        _server_field_order = {f.path: i for i, f in enumerate(FIELDS)}
        for f in sorted(
                (x for x in FIELDS if x.path[:1] == ("server",)),
                key=lambda x: (_server_pos.get(x.path, (99, 0)),
                               _server_field_order[x.path])):
            row, slot = _server_pos.get(f.path, (99, 0))
            w = self._make_input(f)
            w.setToolTip(_field_tooltip(f))
            self._watch_field_changes(w, f.path)
            self.inputs[f.path] = w
            base = slot * 2
            if f.kind == "check":
                # 체크박스는 입력칸과 같은 시작 위치(슬롯 왼쪽)에 맞춘다.
                w.setText(f.label)
                server_grid.addWidget(w, row, base + 1)
                continue
            label = QLabel(f.label)
            label.setProperty("fieldLabel", "true")
            label.setFixedWidth(82)
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            label.setToolTip(_field_tooltip(f))
            self._field_labels[f.path] = label
            # 입력 높이를 고정해 라인에디트·콤보·스핀박스가 같은 줄에 나란히 서게 한다.
            w.setFixedHeight(30)
            w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if f.path == ("server", "totals-file"):
                # 누계 경로는 두 입력칸 폭을 합쳐 쓴다.
                server_grid.addWidget(label, row, 0)
                server_grid.addWidget(w, row, 1, 1, 3)
            else:
                server_grid.addWidget(label, row, base)
                server_grid.addWidget(w, row, base + 1)
        server_grid.setColumnStretch(1, 1)
        server_grid.setColumnStretch(3, 1)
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
            "basalt serve MODEL --gpu-plan으로 시작 전 메모리 배치를 미리 계산해 보여줍니다.\n"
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
                wide = f.path in (MODEL_PATH, PROFILE_PATH, ADAPTER_PATH)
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
                self._watch_field_changes(w, f.path)
                if wide:
                    # 긴 경로 입력은 한 줄 전체를 쓰고, 찾기·관리·추천 버튼은 오른쪽 끝에 둔다.
                    if f.path == ADAPTER_PATH:
                        # 찾아보기(하나 고르기) + 관리(목록 편집) + 추천 버튼을 입력칸과
                        # 한 컨테이너에 묶는다. 그리드 5열에 버튼을 따로 넣으면 왼쪽·오른쪽
                        # 열의 늘어나는 폭이 비대칭이 되어 우측이 쏠리므로 컨테이너로 합친다.
                        row_box = QWidget()
                        row_layout = QHBoxLayout(row_box)
                        row_layout.setContentsMargins(0, 0, 0, 0)
                        row_layout.setSpacing(1)
                        row_layout.addWidget(w, 1)
                        row_layout.addWidget(self._make_adapter_browse_button())
                        row_layout.addWidget(self._make_adapter_manage_button())
                        row_layout.addWidget(self._make_rec_button(f))
                        grid.addWidget(row_box, r, base + 1, 1, cols - 1)
                    else:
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

    def _mark_field_touched(self, path, *_args):
        """사용자가(또는 추천·프리셋 버튼으로) 이 항목을 실제로 바꿨다고 표시한다."""
        if getattr(self, "_loading_form", False):
            return
        touched = getattr(self, "_touched_paths", None)
        if touched is None:
            touched = set()
            self._touched_paths = touched
        touched.add(path)

    def _watch_field_changes(self, w: QWidget, path=None):
        """입력 위젯의 값이 바뀔 때마다 변경 표시(changed 속성)를 갱신한다."""
        if path is not None:
            mark = partial(self._mark_field_touched, path)
            if isinstance(w, QLineEdit):
                w.textChanged.connect(mark)
            elif isinstance(w, QComboBox):
                w.currentIndexChanged.connect(mark)
            elif isinstance(w, QCheckBox):
                w.toggled.connect(mark)
            elif isinstance(w, (QDoubleSpinBox, QSpinBox)):
                w.valueChanged.connect(mark)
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

    def _make_adapter_browse_button(self) -> QPushButton:
        """LoRA/제어 벡터 파일 또는 PEFT 폴더를 한 버튼 메뉴로 고른다."""
        browse = QPushButton()
        browse.setProperty("flat", "true")
        browse.setToolTip(
            "LoRA/제어 벡터 파일 또는 PEFT LoRA 폴더를 고릅니다.\n"
            "파일: .safetensors 어댑터 또는 .gguf LoRA·제어 벡터\n"
            "폴더: adapter_config.json과 adapter_model.safetensors가 함께 있는 LoRA 폴더")
        _set_button_icon(browse, QStyle.StandardPixmap.SP_DialogOpenButton,
                         "LoRA/제어 벡터 찾아보기", icon_only=True)
        browse.setFixedSize(22, 22)  # 압축 배치용
        menu = QMenu(browse)
        file_action = menu.addAction("파일 선택...")
        file_action.triggered.connect(self._on_browse_adapter_file)
        folder_action = menu.addAction("폴더 선택...")
        folder_action.triggered.connect(self._on_browse_adapter_folder)
        # setMenu 대신 클릭 때 띄운다: 22px 버튼에 메뉴 화살표가 붙어 아이콘이 잘리는 것을 막는다.
        browse.clicked.connect(lambda _checked=False: self._show_adapter_browse_menu(browse, menu))
        return browse

    def _show_adapter_browse_menu(self, button: QPushButton, menu: QMenu):
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _make_adapter_manage_button(self) -> QPushButton:
        """LoRA/제어 벡터 여러 개를 목록으로 관리하는 버튼."""
        manage = QPushButton()
        manage.setProperty("flat", "true")
        manage.setToolTip(
            "LoRA/제어 벡터 목록 관리\n"
            "파일·폴더를 여러 개 추가하거나 빼고, 순서와 강도(scale)를 조절합니다.\n"
            "여러 개를 넣으면 합쳐서 적용됩니다.")
        _set_button_icon(manage, QStyle.StandardPixmap.SP_FileDialogListView,
                         "LoRA/제어 벡터 목록 관리", icon_only=True)
        manage.setFixedSize(22, 22)  # 압축 배치용
        manage.clicked.connect(self._on_manage_adapters)
        return manage

    def _adapter_base_dir(self) -> str:
        """목록 관리 대화상자가 처음 열릴 폴더(adapters 우선)."""
        base = Path(getattr(self, "path", "") or config_io.DEFAULT_CONFIG).parent
        adapters_dir = base / "adapters"
        if adapters_dir.is_dir():
            return str(adapters_dir)
        if base.is_dir():
            return str(base)
        return str(config_io.BASALT_ROOT)

    def _on_manage_adapters(self):
        """LoRA/제어 벡터 목록 관리 대화상자를 연다."""
        w = self.inputs.get(ADAPTER_PATH)
        if not isinstance(w, QLineEdit):
            return
        text = w.text().strip()
        try:
            entries = adapter_entries_from_text(text)
        except ValueError as exc:
            QMessageBox.warning(
                self, "LoRA/제어 벡터 관리",
                "지금 입력칸의 값을 목록으로 바꿀 수 없습니다.\n"
                f"{exc}\n\n"
                "입력칸을 비우거나 형식을 고친 뒤 다시 열어 주세요.")
            return
        dlg = AdapterListDialog(
            entries, self._adapter_path_to_text, self._adapter_base_dir(), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_entries = dlg.result_entries()
        try:
            new_value = adapter_entries_to_value(new_entries)
        except ValueError as exc:
            QMessageBox.warning(self, "LoRA/제어 벡터 관리", str(exc))
            return
        if new_value == _adapter_value(text):
            return
        w.setText(adapter_entries_to_text(new_entries))
        if new_entries:
            self.statusBar().showMessage(
                f"LoRA/제어 벡터 {len(new_entries)}개로 바꿨습니다(저장 전).", 4000)
        else:
            self.statusBar().showMessage(
                "LoRA/제어 벡터를 모두 뺐습니다(저장 전).", 4000)

    def _adapter_dialog_start(self) -> str:
        """어댑터 선택 대화상자가 처음 열릴 폴더를 정한다."""
        text = ""
        w = self.inputs.get(ADAPTER_PATH) if getattr(self, "inputs", None) else None
        if isinstance(w, QLineEdit):
            text = w.text().strip()
        base = Path(getattr(self, "path", "") or config_io.DEFAULT_CONFIG).parent
        if text:
            p = Path(text)
            if not p.is_absolute():
                p = base / p
            if p.is_dir():
                return str(p)
            if p.is_file():
                return str(p.parent)
        adapters_dir = base / "adapters"
        if adapters_dir.is_dir():
            return str(adapters_dir)
        return str(base) if base.is_dir() else str(config_io.BASALT_ROOT)

    def _adapter_path_to_text(self, path: str) -> str:
        """설정 파일 폴더 기준 상대경로로 바꾼다(폴더 밖이면 절대경로)."""
        p = Path(path)
        base = Path(getattr(self, "path", "") or config_io.DEFAULT_CONFIG).parent
        try:
            rel = p.resolve().relative_to(base.resolve())
            return rel.as_posix()
        except (ValueError, OSError):
            return str(p)

    def _set_adapter_text(self, text: str, message: str):
        w = self.inputs.get(ADAPTER_PATH)
        if isinstance(w, QLineEdit):
            w.setText(text)
        self.statusBar().showMessage(f"{message}: {text}", 3000)

    def _on_browse_adapter_file(self):
        path, _fltr = QFileDialog.getOpenFileName(
            self, "LoRA/제어 벡터 파일 선택", self._adapter_dialog_start(),
            "LoRA·제어 벡터 (*.safetensors *.gguf);;모든 파일 (*.*)")
        if path:
            self._set_adapter_text(self._adapter_path_to_text(path), "LoRA/제어 벡터 파일")

    def _on_browse_adapter_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "LoRA/제어 벡터 폴더 선택", self._adapter_dialog_start())
        if path:
            self._set_adapter_text(self._adapter_path_to_text(path), "LoRA/제어 벡터 폴더")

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

    def _set_widget(self, w: QWidget, f: Field, v):
        # 로드 중이 아닌 호출(추천·프리셋 적용)은 사용자가 값을 고른 것으로 본다.
        if not getattr(self, "_loading_form", False):
            self._mark_field_touched(f.path)
        if isinstance(w, QLineEdit):
            if f.path == KV_POOL_PATH:
                # True는 칸에 on으로 보여준다. False(0.8.0에서 제거된 값)도 그대로 보존해 보인다.
                w.setText("on" if v is True else "" if v is None else "false" if v is False else str(v))
            elif f.path == PEER_RESERVE_PATH and isinstance(v, (list, tuple)):
                # 카드별 목록은 '1024, 2048'처럼 보여준다.
                w.setText(", ".join(str(x) for x in v))
            elif f.path == ADAPTER_PATH:
                w.setText(_adapter_text(v))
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

    def _missing_value_is_neutral(self, f: Field) -> bool:
        """원래 설정 파일에 없던 항목이 아직 손대지 않은 기본 표시값인지.

        숫자 스핀박스는 최솟값이 0보다 크면 QSpinBox가 0을 최솟값으로 바꿔
        표시하므로, 설정에 키가 없을 때의 값은 종류별 중립값이 아니라
        그 위젯의 최솟값이다.
        """
        if f.path in self._orig_paths:
            return False
        if f.path in getattr(self, "_touched_paths", ()):
            return False
        val = self._value(f.path)
        w = self.inputs.get(f.path)
        if isinstance(w, QDoubleSpinBox):
            # _set_widget은 0을 넣으므로 범위가 0을 포함하면 0, 아니면 가까운 끝값이 된다.
            neutral_f = min(max(0.0, float(w.minimum())), float(w.maximum()))
            return val == round(neutral_f, 2)
        if isinstance(w, QSpinBox):
            neutral_i = min(max(0, int(w.minimum())), int(w.maximum()))
            return val == neutral_i
        neutral = {"int": 0, "float": 0.0, "check": False, "line": "", "combo": ""}
        return val == neutral.get(f.kind)

    def _gather(self) -> dict:
        cfg = copy.deepcopy(self.cfg)
        for section in ("engine", "server", "models"):
            if section == "models":
                if not isinstance(cfg.get("models"), list) or not cfg["models"]:
                    cfg["models"] = [{}]
            else:
                cfg.setdefault(section, {})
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
            if f.path == KV_RESIDENT_PATH:
                # 0.12.0: 숫자 셀 수는 int로, host/auto는 문자열로. 빈 값은 항목 삭제(끔).
                val = _optional_int_value(val)
                if val == "":
                    first = cfg.get("models", [{}])[0] if isinstance(cfg.get("models"), list) else {}
                    if isinstance(first, dict):
                        first.pop("kv-resident", None)
                    continue
            if f.path == ADAPTER_PATH:
                # 0.12.0: 경로 문자열 또는 JSON 객체·목록. 빈 값은 항목 삭제(끔).
                val = _adapter_value(val)
                if val == "":
                    first = cfg.get("models", [{}])[0] if isinstance(cfg.get("models"), list) else {}
                    if isinstance(first, dict):
                        first.pop("adapter", None)
                    continue
            if f.path == LISTEN_FD_PATH and val == 0:
                # 0은 항목 삭제로 처리한다(0.11.0 listen-fd: 끔). 0이 그대로 저장되면 시작이 거부된다.
                srv = cfg.get("server")
                if isinstance(srv, dict):
                    srv.pop("listen-fd", None)
                continue
            # 원본 파일에 없던 경로는 중립 기본값일 때 넣지 않는다(기본값이 새로 생기지 않음).
            # 프리셋/추천으로 값을 바꾸면 중립값이 아니어서 정상 기록된다.
            if self._missing_value_is_neutral(f):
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
