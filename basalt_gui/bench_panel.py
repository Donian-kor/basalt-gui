"""Basalt 설정 도우미 - 벤치마크 탭(기능 4) UI 믹스인.

MainWindow에 믹스인으로 섞인다. 위젯/상태(self.xxx)와 컨트롤러(self.ctrl)는
MainWindow가 들고 있으며, 이 모듈의 메서드는 self를 통해 접근한다.
모델 목록은 설정 탭과 공유한다(models/ 팩 목록을 받아 콤보를 채운다).
"""

from __future__ import annotations

import os

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import bench, config_io
from .formatters import _fmt_num
from .ui_widgets import _bold_header, _set_button_icon

# 원시 로그 창에 유지하는 최대 줄 수(오래된 줄은 버린다).
_LOG_KEEP = 400


class BenchPanelMixin:
    # -- 벤치마크 탭(기능 4) -----------------------------------------------
    def _build_bench_tab(self) -> QWidget:
        """탭3 '벤치마크': 모델 팩을 골라 basalt-bench을 돌리고 결과를 눈으로 확인한다."""
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(10, 10, 10, 10)
        col.setSpacing(8)

        # 1) 측정 대상: 모델 팩 + 커뮤니티 제출 모드.
        box = QGroupBox("측정 대상")
        form = QVBoxLayout(box)
        form.setContentsMargins(10, 6, 10, 10)
        form.setSpacing(6)

        row = QHBoxLayout()
        row.addWidget(QLabel("모델 팩:"))
        self.bench_model_combo = QComboBox()
        # 설정 탭의 모델 목록처럼 편집 불가: 클릭하면 바로 파일 목록이 열린다
        # (직접 경로를 넣을 때는 옆의 찾아보기 버튼을 쓴다).
        self.bench_model_combo.setEditable(False)
        self.bench_model_combo.setToolTip(
            "models 폴더에서 찾은 .basalt 팩이 채워집니다.\n"
            "목록에 없으면 '찾아보기'로 파일을 직접 고르세요.")
        self.bench_model_combo.setAccessibleName("측정할 모델 팩")
        # 목록 팝업을 열 때마다 models 폴더를 다시 읽어 실제 파일 목록을 보여준다.
        self.bench_model_combo.view().installEventFilter(self)
        self._bench_models_refreshing = False
        row.addWidget(self.bench_model_combo, 1)
        browse_btn = QPushButton()
        browse_btn.setProperty("flat", "true")
        browse_btn.setToolTip("모델 팩 파일(.basalt)을 직접 선택합니다.")
        _set_button_icon(browse_btn, QStyle.StandardPixmap.SP_DirOpenIcon,
                         "모델 팩 찾아보기", icon_only=True)
        browse_btn.clicked.connect(self._on_bench_browse_model)
        row.addWidget(browse_btn)
        refresh_btn = QPushButton()
        refresh_btn.setProperty("flat", "true")
        refresh_btn.setToolTip("models 폴더를 다시 읽어 목록을 새로 고칩니다.")
        _set_button_icon(refresh_btn, QStyle.StandardPixmap.SP_BrowserReload,
                         "모델 목록 새로고침", icon_only=True)
        refresh_btn.clicked.connect(self._refresh_bench_models)
        row.addWidget(refresh_btn)
        form.addLayout(row)

        comm = QHBoxLayout()
        check = QCheckBox("커뮤니티 제출 모드")
        check.setToolTip(
            "공개 커뮤니티 표와 같은 조건(community-1 프리셋)으로 측정합니다.\n"
            "결과 파일을 PR로 올려 다른 사람 측정과 비교할 수 있습니다.")
        check.toggled.connect(self._on_bench_community_toggled)
        self.bench_community_check = check
        comm.addWidget(check)
        comm.addWidget(QLabel("submitter:"))
        self.bench_submitter_edit = QLineEdit()
        self.bench_submitter_edit.setPlaceholderText("표시할 이름(공백 없이, 40자 이하)")
        self.bench_submitter_edit.setEnabled(False)
        self.bench_submitter_edit.setToolTip(
            "커뮤니티 표에 표시될 이름입니다. 검증은 하지 않습니다.")
        comm.addWidget(self.bench_submitter_edit, 1)
        form.addLayout(comm)

        # 0.9.0: 현재 설정 파일로 실행(--config)과 단계별 타이밍(--decode-timing).
        extra = QHBoxLayout()
        cfg_check = QCheckBox("현재 설정 파일로 실행 (--config)")
        cfg_check.setToolTip(
            "모델·GPU·엔진 플래그를 지금 열려 있는 설정 파일에서 읽습니다.\n"
            "커뮤니티 제출 모드와는 함께 쓸 수 없습니다. (Python 필요)")
        cfg_check.toggled.connect(self._on_bench_config_toggled)
        self.bench_config_check = cfg_check
        extra.addWidget(cfg_check)
        timing_check = QCheckBox("단계별 타이밍 (--decode-timing)")
        timing_check.setToolTip(
            "0.9.0부터: 첫 토큰까지 걸린 시간을 단계별로 나눠 보고합니다.")
        self.bench_decode_timing_check = timing_check
        extra.addWidget(timing_check)
        extra.addStretch(1)
        form.addLayout(extra)

        # 품질 테스트(quality suite): BF16 reference 파일을 고르면 --quality로 실행한다.
        quality = QHBoxLayout()
        quality.addWidget(QLabel("품질 테스트 (reference):"))
        self.bench_quality_ref_edit = QLineEdit()
        self.bench_quality_ref_edit.setPlaceholderText(
            "BF16 reference .safetensors 경로 (비우면 품질 테스트를 하지 않습니다)")
        self.bench_quality_ref_edit.setToolTip(
            "basalt-bench --quality FILE: KLD / top-1 / PPL을 BF16 원본과 비교합니다.\n"
            "Qwen4-35B-A3B용 파일은 Hugging Face 데이터셋 jesdga/basalt-quality-v2의\n"
            "qwen4-35b-a3b/ref_qwen4_35b_assistant.safetensors (약 203 MB)입니다.")
        self.bench_quality_ref_edit.setAccessibleName("품질 테스트 reference 파일")
        self.bench_quality_ref_edit.textChanged.connect(
            self._on_bench_quality_ref_changed)
        quality.addWidget(self.bench_quality_ref_edit, 1)
        ref_btn = QPushButton()
        ref_btn.setProperty("flat", "true")
        ref_btn.setToolTip("reference 파일(.safetensors)을 직접 선택합니다.")
        _set_button_icon(ref_btn, QStyle.StandardPixmap.SP_DirOpenIcon,
                         "reference 파일 찾아보기", icon_only=True)
        ref_btn.clicked.connect(self._on_bench_browse_quality_ref)
        self.bench_quality_ref_btn = ref_btn
        quality.addWidget(ref_btn)
        smoke = QCheckBox("smoke (빠른 확인)")
        smoke.setToolTip(
            "품질 테스트: 21개 대화(약 1.4만 토큰)만 골라 빠르게 확인합니다.\n"
            "바뀐 것이 있는지 볼 때 쓰고, 실제 비교에는 끄고 전체를 돌리세요.")
        smoke.setEnabled(False)
        self.bench_quality_smoke_check = smoke
        quality.addWidget(smoke)
        form.addLayout(quality)

        self.bench_hint_label = QLabel(
            "측정 전 서버를 끄세요. 엔진을 여러 번 새로 켜며 측정하므로 수 분 걸릴 수 있습니다.")
        self.bench_hint_label.setProperty("hint", "true")
        self.bench_hint_label.setWordWrap(True)
        form.addWidget(self.bench_hint_label)
        col.addWidget(box)

        # 2) 실행/취소 + 상태.
        act = QHBoxLayout()
        self.bench_run_btn = QPushButton("벤치마크 실행")
        self.bench_run_btn.setToolTip(
            "basalt-bench을 실행합니다. 서버가 켜져 있으면 거부합니다.")
        _set_button_icon(self.bench_run_btn, QStyle.StandardPixmap.SP_MediaPlay,
                         "벤치마크 실행")
        self.bench_run_btn.clicked.connect(self._on_bench_run_clicked)
        act.addWidget(self.bench_run_btn)
        self.bench_cancel_btn = QPushButton("취소")
        self.bench_cancel_btn.setProperty("flat", "true")
        self.bench_cancel_btn.setEnabled(False)
        self.bench_cancel_btn.setToolTip("실행 중인 측정을 중단합니다.")
        _set_button_icon(self.bench_cancel_btn,
                         QStyle.StandardPixmap.SP_DialogCancelButton, "측정 취소")
        self.bench_cancel_btn.clicked.connect(self._on_bench_cancel_clicked)
        act.addWidget(self.bench_cancel_btn)
        self.bench_status_label = QLabel("대기 중")
        self.bench_status_label.setProperty("strong", "true")
        self.bench_status_label.setAccessibleName("벤치마크 상태")
        act.addWidget(self.bench_status_label, 1)
        col.addLayout(act)

        # 2b) 이전 측정 이력(실행/취소 버튼 바로 아래).
        hist = QHBoxLayout()
        hist.addWidget(QLabel("이전 측정:"))
        self.bench_history_combo = QComboBox()
        self.bench_history_combo.setToolTip("최근 20건이 저장됩니다.\n"
                                            "고르면 그때의 결과와 로그를 다시 보여줍니다.")
        self.bench_history_combo.setAccessibleName("이전 측정 이력")
        self.bench_history_combo.currentIndexChanged.connect(
            self._on_bench_history_changed)
        hist.addWidget(self.bench_history_combo, 1)
        open_dir_btn = QPushButton()
        open_dir_btn.setProperty("flat", "true")
        open_dir_btn.setToolTip("측정 로그가 모인 폴더를 엽니다.")
        _set_button_icon(open_dir_btn, QStyle.StandardPixmap.SP_DirIcon,
                         "측정 로그 폴더 열기", icon_only=True)
        open_dir_btn.clicked.connect(self._on_bench_open_dir)
        hist.addWidget(open_dir_btn)
        del_btn = QPushButton()
        del_btn.setProperty("flat", "true")
        del_btn.setToolTip("선택한 이전 측정 기록과 그 로그 파일을 실제로 삭제합니다.")
        _set_button_icon(del_btn, QStyle.StandardPixmap.SP_TrashIcon,
                         "이전 측정 삭제", icon_only=True)
        del_btn.clicked.connect(self._on_bench_delete_history)
        hist.addWidget(del_btn)
        col.addLayout(hist)

        # 3) 결과 표.
        res_box = QGroupBox("측정 결과")
        res_col = QVBoxLayout(res_box)
        res_col.setContentsMargins(6, 6, 6, 6)
        # 어떤 모델을 언제 측정했는지 표 위에 항상 보여준다.
        self.bench_result_meta = QLabel("아직 측정하지 않았습니다.")
        self.bench_result_meta.setProperty("hint", "true")
        self.bench_result_meta.setWordWrap(True)
        self.bench_result_meta.setAccessibleName("측정 결과 정보")
        res_col.addWidget(self.bench_result_meta)
        self.bench_table = QTableWidget(0, 4)
        self.bench_table.setHorizontalHeaderLabels(
            ["측정 항목", "속도 (tok/s)", "MTP 수락율 (%)", "드래프트 길이"])
        self.bench_table.setToolTip(
            "프롬프트 읽기 = 긴 입력을 한 번에 처리하는 속도\n"
            "생성 = 답변 토큰을 만들어 내는 속도\n"
            "MTP 수락율 = 미리 예측한 초안이 맞은 비율\n"
            "드래프트 길이 = 한 번에 검증한 예측 토큰 평균\n"
            "품질 행 = BF16 원본과 비교한 품질 테스트 결과\n"
            "  KLD = 분포 차이(낮을수록 좋음) · top-1 = 1등 예측 일치율(높을수록 좋음)\n"
            "  PPL 비율 = 테스트/원본 혼란도(1에 가까울수록 좋음) · ± 는 오차 막대")
        self.bench_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.bench_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.bench_table.setAlternatingRowColors(True)
        self.bench_table.verticalHeader().setVisible(False)
        _bold = self.bench_table.horizontalHeader()
        _bold.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        _bold_header(_bold)
        res_col.addWidget(self.bench_table)
        # 용어를 화면에 풀어 쓴다(툴팁을 열지 않아도 이해되게).
        self.bench_legend = QLabel(
            "프롬프트 읽기 = 입력을 한 번에 처리하는 속도 · 생성 = 답변을 만드는 속도 · "
            "MTP 수락율 = 예측 초안이 맞은 비율 · 드래프트 길이 = 한 번에 검증한 예측 토큰 수\n"
            "품질 = BF16 원본과 비교 · KLD 낮을수록 · top-1 높을수록 · PPL 비율 1에 가까울수록 좋음")
        self.bench_legend.setProperty("hint", "true")
        self.bench_legend.setWordWrap(True)
        res_col.addWidget(self.bench_legend)
        self.bench_summary_label = QLabel("아직 측정하지 않았습니다.")
        self.bench_summary_label.setProperty("hint", "true")
        self.bench_summary_label.setWordWrap(True)
        res_col.addWidget(self.bench_summary_label)
        col.addWidget(res_box, 3)

        # 4) 원시 로그.
        log_box = QGroupBox("원시 로그")
        log_col = QVBoxLayout(log_box)
        log_col.setContentsMargins(6, 6, 6, 6)
        self.bench_log = QPlainTextEdit()
        self.bench_log.setMaximumBlockCount(_LOG_KEEP)
        self.bench_log.setReadOnly(True)
        self.bench_log.setToolTip("벤치마크 진행이 한 줄씩 표시됩니다.")
        self.bench_log.setAccessibleName("벤치마크 원시 로그")
        log_col.addWidget(self.bench_log)
        col.addWidget(log_box, 2)

        self._refresh_bench_history()
        if self.bench_history_combo.count():
            # 첫 항목을 실제로 골라 지난 측정을 바로 보여준다(표·로그·콤보 일치).
            self.bench_history_combo.setCurrentIndex(0)
        return page

    # -- 벤치마크 탭: 상태/동작 ---------------------------------------------
    def _on_bench_community_toggled(self, checked: bool):
        """커뮤니티 모드를 켜면 submitter 입력을 연다(설정 파일 모드와는 배타)."""
        if checked and getattr(self, "bench_config_check", None) is not None \
                and self.bench_config_check.isChecked():
            self.bench_config_check.setChecked(False)
        self.bench_submitter_edit.setEnabled(bool(checked))
        if checked and not self.bench_submitter_edit.text().strip():
            # 처음 켤 때 빈칸이면 포커스를 줘 빠뜨리지 않게 한다.
            self.bench_submitter_edit.setFocus()
        # 커뮤니티 모드에서는 --quality를 함께 쓸 수 없다 - 품질 입력을 잠근다.
        ref_edit = getattr(self, "bench_quality_ref_edit", None)
        ref_btn = getattr(self, "bench_quality_ref_btn", None)
        smoke = getattr(self, "bench_quality_smoke_check", None)
        if ref_edit is not None:
            ref_edit.setEnabled(not checked)
        if ref_btn is not None:
            ref_btn.setEnabled(not checked)
        if smoke is not None:
            has_ref = bool(ref_edit.text().strip()) if ref_edit is not None else False
            smoke.setEnabled(not checked and has_ref)

    def _on_bench_config_toggled(self, checked: bool):
        """설정 파일 모드면 모델 콤보를 잠그고 커뮤니티 모드를 끈다(서로 함께 못 씀)."""
        self.bench_model_combo.setEnabled(not checked)
        if checked and self.bench_community_check.isChecked():
            self.bench_community_check.setChecked(False)
        has_quality = bool(getattr(self, "bench_quality_ref_edit", None)
                           and self.bench_quality_ref_edit.text().strip())
        self.bench_community_check.setEnabled(not checked and not has_quality)

    def _on_bench_quality_ref_changed(self, text: str):
        """reference가 있으면 smoke를 열고, 커뮤니티 모드와는 배타로 잠근다."""
        has_ref = bool(str(text or "").strip())
        smoke = getattr(self, "bench_quality_smoke_check", None)
        if smoke is not None:
            smoke.setEnabled(has_ref)
            if not has_ref:
                smoke.setChecked(False)
        community = getattr(self, "bench_community_check", None)
        config = getattr(self, "bench_config_check", None)
        if community is not None:
            community.setEnabled(
                not has_ref and not (config is not None and config.isChecked()))

    def _on_bench_browse_quality_ref(self):
        start = os.path.dirname(self.bench_quality_ref_edit.text().strip()) or ""
        path, _ = QFileDialog.getOpenFileName(
            self, "품질 reference 파일 선택", start,
            "safetensors (*.safetensors);;모든 파일 (*.*)")
        if path:
            self.bench_quality_ref_edit.setText(path)

    def _on_bench_browse_model(self):
        start = os.path.dirname(str(self.bench_model_combo.currentText() or "")) or ""
        path, _ = QFileDialog.getOpenFileName(
            self, "모델 팩 선택", start, "Basalt 팩 (*.basalt);;모든 파일 (*.*)")
        if path:
            self._bench_set_model(path)

    def _bench_set_model(self, path: str):
        """모델 콤보에 파일을 넣는다(목록에 없으면 항목을 하나 추가)."""
        combo = self.bench_model_combo
        idx = combo.findText(path)
        if idx < 0:
            combo.addItem(path)
            idx = combo.count() - 1
        combo.setCurrentIndex(idx)

    def _refresh_bench_models(self):
        """models 폴더를 다시 읽어 실제 파일 목록으로 콤보를 채운다(벤치 탭을 열 때).

        GUI 실행 중에 팩을 추가·삭제해도 설정을 다시 로드하지 않고 최신 목록이 보이게 한다.
        """
        try:
            packs = config_io.list_models(config_io.BASALT_ROOT)
        except Exception:  # noqa: BLE001 - 목록 실패가 벤치 탭을 막지 않는다
            return
        self._sync_bench_models(packs)

    def _sync_bench_models(self, packs: list[str]):
        """발견한 모델 팩 목록으로 콤보를 채운다(현재 선택은 유지)."""
        combo = self.bench_model_combo
        keep = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        combo.addItems([str(p) for p in (packs or [])])
        if keep and (combo.findText(keep) < 0):
            combo.addItem(keep)
        if keep:
            combo.setCurrentText(keep)
        combo.blockSignals(False)

    def eventFilter(self, obj, event):
        # 모델 목록 팝업(view()에 67행에서 설치한 필터)이 열리기 직전에
        # models 폴더를 다시 읽어 실제 파일 목록을 보여준다.
        # 다른 위젯(예: StatusPanelMixin의 스플리터)은 super()로 넘긴다.
        combo = getattr(self, "bench_model_combo", None)
        if (event.type() == QEvent.Type.Show
                and combo is not None and obj is combo.view()
                and not self._bench_models_refreshing):
            self._bench_models_refreshing = True
            try:
                self._refresh_bench_models()
            finally:
                self._bench_models_refreshing = False
        return super().eventFilter(obj, event)

    def _on_bench_run_clicked(self):
        model = self.bench_model_combo.currentText().strip()
        community = bool(self.bench_community_check.isChecked())
        submitter = self.bench_submitter_edit.text().strip()
        host = getattr(self, "_server_host", None) or "127.0.0.1"
        port = getattr(self, "_server_port", 8080)
        use_config = (str(getattr(self, "path", "") or "")
                      if self.bench_config_check.isChecked() else None)
        decode_timing = bool(self.bench_decode_timing_check.isChecked())
        quality_ref = self.bench_quality_ref_edit.text().strip() or None
        quality_smoke = bool(self.bench_quality_smoke_check.isChecked())
        # 커뮤니티 모드에서는 행 파일을 쓸 폴더를 붙인다(설치 폴더에 community가 있을 때).
        community_dir = None
        if community:
            target = bench.community_dir()
            community_dir = str(target) if target else None
        self._bench_log_reset()
        ok = self.ctrl.run_bench(model, community, submitter,
                                 community_dir, host, port,
                                 use_config=use_config,
                                 decode_timing=decode_timing,
                                 quality_ref=quality_ref,
                                 quality_smoke=quality_smoke)
        if ok:
            self.bench_run_btn.setEnabled(False)
            self.bench_cancel_btn.setEnabled(True)
            self.bench_status_label.setText("측정 중… (엔진을 띄우는 데 시간이 걸립니다)")

    def _on_bench_cancel_clicked(self):
        if self.ctrl.cancel_bench():
            self.bench_status_label.setText("취소 중…")

    def _bench_log_reset(self):
        self.bench_log.clear()

    def _on_bench_line(self, line: str):
        # 블록 수 상한(setMaximumBlockCount)이 오래된 줄을 자동 버려
        # 창이 무한히 커지는 것을 막는다. 사용자가 위로 스크롤해 읽는 중이면
        # 맨 아래로 끌어내리지 않고 보던 위치를 유지한다.
        bar = self.bench_log.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        self.bench_log.appendPlainText(line)
        if at_bottom:
            bar.setValue(bar.maximum())

    def _on_bench_result(self, entry: dict):
        self.bench_run_btn.setEnabled(True)
        self.bench_cancel_btn.setEnabled(False)
        self._bench_fill_table(entry)
        summary = entry.get("summary") or ""
        took = entry.get("elapsed_text") or ""
        parts = []
        if summary:
            parts.append(summary)
        quality = bench.quality_summary(entry.get("quality") or {})
        if quality:
            parts.append(f"품질: {quality}")
        if took:
            parts.append(f"소요 {took}")
        row_file = entry.get("row_file") or ""
        if entry.get("community_row") is None and row_file:
            parts.append(f"행 파일: {row_file}")
        elif entry.get("community_row") is not None:
            data = entry["community_row"]
            parts.append(f"커뮤니티 행 기록: decode {data.get('decode_tps')} t/s"
                         f" (파일: {row_file})")
        code = int(entry.get("exit_code") or 0)
        if code != 0:
            engine_error = str(entry.get("error") or "").strip()
            if engine_error:
                parts.append(f"실패(종료 코드 {code}): {engine_error}")
            else:
                parts.append(f"종료 코드 {code} — 엔진 출력을 확인하세요")
        self.bench_summary_label.setText(" · ".join(parts) or "측정 완료")
        self._set_bench_summary_error(False)
        self.bench_summary_label.setToolTip("")
        self.bench_status_label.setText(
            "측정 완료" if code == 0 else f"측정 완료(종료 코드 {code})")
        # 이력에 넣고 콤보를 최신으로 맞춘다.
        try:
            history = bench.append_history(entry)
        except OSError as e:
            self.bench_status_label.setText(f"이력 저장 실패: {e}")
            return
        self._refresh_bench_history(select_latest=True)

    def _on_bench_failed(self, message: str):
        # 워커 실패는 error 시그널을 거쳐 여기로 온다(인라인 표시가 친절하다).
        self.bench_run_btn.setEnabled(True)
        self.bench_cancel_btn.setEnabled(False)
        self.bench_status_label.setText("실패/거부")
        self.bench_summary_label.setText(str(message))
        self._set_bench_summary_error(True)
        self.bench_summary_label.setToolTip(str(message))

    def _set_bench_summary_error(self, error: bool):
        """요약 라벨의 오류 스타일을 켜고 끈다(성공 시 실패 색이 남지 않게)."""
        label = self.bench_summary_label
        label.setProperty("error", "true" if error else "false")
        label.style().unpolish(label)
        label.style().polish(label)

    def _bench_fill_table(self, entry: dict):
        self.bench_table.setRowCount(0)
        self._bench_show_meta(entry)
        speed_rows = entry.get("rows", [])
        # 품질 테스트만 돌린 기록은 속도 행이 없다 - 값 열로 바꾼다.
        self.bench_table.setHorizontalHeaderLabels(
            ["측정 항목", "속도 (tok/s)" if speed_rows else "값",
             "MTP 수락율 (%)", "드래프트 길이"])
        for r in speed_rows:
            row = self.bench_table.rowCount()
            self.bench_table.insertRow(row)
            cells = [
                bench.row_display_name(r),  # 예전 이력의 영문 라벨도 한글로
                _fmt_num(r.get("tps")),
                "-" if r.get("accept") is None else f"{r['accept']:.1f}",
                "-" if r.get("draft") is None else f"{r['draft']:.2f}",
            ]
            tip = bench.row_help(r)
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                if tip:
                    item.setToolTip(tip)
                self.bench_table.setItem(row, c, item)
        # 품질 결과(있으면)를 표 아래에 이어서 보여준다.
        for r in bench.quality_rows(entry.get("quality") or {}):
            row = self.bench_table.rowCount()
            self.bench_table.insertRow(row)
            for c, text in enumerate([r["label"], r["value"], "-", "-"]):
                item = QTableWidgetItem(text)
                if c > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                if r.get("help"):
                    item.setToolTip(r["help"])
                self.bench_table.setItem(row, c, item)

    def _bench_show_meta(self, entry: dict):
        """측정 결과 표 위에 모델·빌드·소요·커뮤니티 여부를 한 줄로 보여준다."""
        model = str(entry.get("model") or "").strip() or "-"
        parts = [f"모델: {model}"]
        if entry.get("version"):
            parts.append(f"빌드 {entry['version']}")
        if entry.get("power"):
            parts.append(str(entry["power"]))
        if entry.get("elapsed_text"):
            parts.append(f"소요 {entry['elapsed_text']}")
        if entry.get("community"):
            who = str(entry.get("submitter") or "").strip()
            parts.append(f"커뮤니티{f' · {who}' if who else ''}")
        if entry.get("quality_ref"):
            parts.append("품질" + (" · smoke" if entry.get("quality_smoke") else ""))
        code = int(entry.get("exit_code") or 0)
        if code:
            parts.append(f"종료 코드 {code}")
        self.bench_result_meta.setText(" · ".join(parts))

    def _refresh_bench_history(self, select_latest: bool = False):
        try:
            history = bench.load_history()
        except OSError:
            history = []
        # 로그 파일이 사라진 측정은 목록에서 숨긴다(다시 열어 볼 수 없음).
        history = bench.history_with_logs(history)
        self.bench_history_combo.blockSignals(True)
        self.bench_history_combo.clear()
        for entry in history:
            self.bench_history_combo.addItem(bench.format_entry_label(entry), entry)
        if select_latest and history:
            self.bench_history_combo.setCurrentIndex(0)
        else:
            # 시그널을 막은 채 채우면 0번이 묵시적으로 선택되어, 나중에 0번을
            # 다시 골라도(또는 삭제 후 0번을 골라도) 변경 신호가 오지 않는다.
            self.bench_history_combo.setCurrentIndex(-1)
        self.bench_history_combo.blockSignals(False)

    def _on_bench_history_changed(self, index: int):
        if index < 0:
            return
        entry = self.bench_history_combo.itemData(index)
        if not isinstance(entry, dict):
            return
        self._bench_fill_table(entry)
        summary = entry.get("summary") or ""
        quality = bench.quality_summary(entry.get("quality") or {})
        took = entry.get("elapsed_text") or ""
        text = " · ".join(x for x in (summary, f"품질: {quality}" if quality else "",
                                     f"소요 {took}" if took else "") if x)
        self.bench_summary_label.setText(text or "이전 측정")
        log_path = entry.get("log_path") or ""
        if log_path:
            try:
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    body = f.read()
            except OSError:
                self.bench_log.setPlainText("(로그 파일을 읽을 수 없습니다)")
            else:
                self.bench_log.setPlainText(body)
                bar = self.bench_log.verticalScrollBar()
                bar.setValue(bar.maximum())
        else:
            self.bench_log.clear()
        self.bench_status_label.setText("이전 측정 보는 중")

    def _on_bench_open_dir(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(bench.logs_dir())))

    def _on_bench_delete_history(self):
        """선택한 이전 측정을 이력과 로그 파일에서 함께 삭제한다(확인 후)."""
        combo = self.bench_history_combo
        entry = combo.itemData(combo.currentIndex())
        if not isinstance(entry, dict):
            return
        log_path = str(entry.get("log_path") or "")
        reply = QMessageBox.question(
            self, "이전 측정 삭제",
            "이 측정 기록과 로그 파일을 삭제할까요? 되돌릴 수 없습니다.\n\n"
            f"{combo.currentText()}\n{log_path or '(로그 파일 없음)'}")
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            removed = bench.delete_history_entry(entry)
        except OSError as e:
            QMessageBox.warning(self, "삭제 실패", f"기록을 삭제하지 못했습니다.\n{e}")
            return
        self._refresh_bench_history()
        if self.bench_history_combo.count():
            self.bench_history_combo.setCurrentIndex(0)
        else:
            self._bench_clear_view()
        self.statusBar().showMessage(
            "이전 측정을 삭제했습니다." if removed else "이미 삭제된 기록입니다.", 4000)

    def _bench_clear_view(self):
        """이전 측정을 다 지웠을 때 결과 표·로그를 초기 상태로 되돌린다."""
        self.bench_table.setRowCount(0)
        self.bench_result_meta.setText("아직 측정하지 않았습니다.")
        self.bench_summary_label.setText("아직 측정하지 않았습니다.")
        self.bench_log.clear()
        self.bench_status_label.setText("대기 중")