"""UI 패널 회귀 테스트: 슬롯 상태 색 초기화, 벤치 로그 스크롤, 이력 선택/삭제."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QApplication,
        QComboBox,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
        QTableWidget,
        QWidget,
    )
    from basalt_gui import bench_panel, fields, pricing_dialog, settings_form, status_panel
except ImportError:  # PySide6 없는 환경
    QApplication = None
    bench_panel = pricing_dialog = status_panel = None


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class SlotStateResetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_badge_style_cleared_when_state_has_no_style(self):
        class _Stub(status_panel.StatusPanelMixin):
            def __init__(self):
                self.slots_table = QTableWidget(0, 8)
                self._slots_total_label = QLabel()

        stub = _Stub()
        stub._render_slots([{"state": "processing"}])
        item = stub.slots_table.item(0, 1)
        self.assertIsNotNone(item.data(Qt.ItemDataRole.ForegroundRole))
        self.assertTrue(item.font().bold())

        # 'unloaded' → '내려감'은 state_style에 없다. 이전 초록 배지가 남으면 안 된다.
        stub._render_slots([{"state": "unloaded"}])
        item = stub.slots_table.item(0, 1)
        self.assertEqual(item.text(), "내려감")
        self.assertIsNone(item.data(Qt.ItemDataRole.ForegroundRole))
        self.assertIsNone(item.data(Qt.ItemDataRole.BackgroundRole))
        self.assertFalse(item.font().bold())


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class BenchPanelBehaviorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def _stub(self):
        class _Stub(bench_panel.BenchPanelMixin):
            def __init__(self):
                self.bench_history_combo = QComboBox()
                self.bench_history_combo.currentIndexChanged.connect(
                    self._on_bench_history_changed)
                self.bench_table = QTableWidget(0, 4)
                self.bench_result_meta = QLabel()
                self.bench_summary_label = QLabel()
                self.bench_log = QPlainTextEdit()
                self.bench_status_label = QLabel()
                self._status = mock.MagicMock()

            def statusBar(self):
                return self._status

        return _Stub()

    def _entry(self, model: str, tps: float) -> dict:
        return {"ts": "2026-12-27 10:00", "model": model,
                "rows": [{"label": "decode conv", "tps": tps}],
                "summary": "", "log_path": ""}

    def test_log_keeps_scroll_when_reading_above_bottom(self):
        # 실제 위젯을 show/processEvents로 돌리면 다른 테스트의 QApplication 상태에 따라
        # 오프스크린에서 프로세스가 죽을 수 있어(test_sparkline 주석 참고) 스크롤바를 흉내 낸다.
        class _Bar:
            def __init__(self):
                self.value_ = 0
                self.max_ = 100

            def value(self):
                return self.value_

            def maximum(self):
                return self.max_

            def setValue(self, v):
                self.value_ = max(0, min(int(v), self.max_))

        class _Log:
            def __init__(self):
                self.bar = _Bar()
                self.lines = []

            def appendPlainText(self, line):
                self.lines.append(line)

            def verticalScrollBar(self):
                return self.bar

        class _Stub:
            pass

        stub = _Stub()
        stub.bench_log = _Log()
        bar = stub.bench_log.bar
        bar.setValue(0)  # 위로 스크롤해 과거 줄을 읽는 중
        bench_panel.BenchPanelMixin._on_bench_line(stub, "new line")
        self.assertEqual(bar.value(), 0)
        self.assertEqual(stub.bench_log.lines, ["new line"])

        bar.setValue(bar.maximum())  # 맨 아래에 있을 때는 새 줄을 따라간다
        bench_panel.BenchPanelMixin._on_bench_line(stub, "last line")
        self.assertEqual(bar.value(), bar.maximum())

    def test_refresh_leaves_combo_unselected_so_first_pick_loads(self):
        stub = self._stub()
        history = [self._entry("models/new.basalt", 50.0),
                   self._entry("models/old.basalt", 30.0)]
        with mock.patch.object(bench_panel.bench, "load_history", return_value=history), \
                mock.patch.object(bench_panel.bench, "history_with_logs",
                                  side_effect=lambda h: h):
            bench_panel.BenchPanelMixin._refresh_bench_history(stub)
            self.assertEqual(stub.bench_history_combo.count(), 2)
            self.assertEqual(stub.bench_history_combo.currentIndex(), -1)
            stub.bench_history_combo.setCurrentIndex(0)
        self.assertIn("new.basalt", stub.bench_result_meta.text())
        self.assertEqual(stub.bench_status_label.text(), "이전 측정 보는 중")

    def test_delete_shows_remaining_entry(self):
        stub = self._stub()
        history = [self._entry("models/new.basalt", 50.0),
                   self._entry("models/old.basalt", 30.0)]

        def fake_delete(entry):
            # QComboBox.itemData가 dict 복사본을 줄 수 있으므로 모델명으로 대조한다.
            history[:] = [e for e in history if e.get("model") != entry.get("model")]
            return True

        with mock.patch.object(bench_panel.bench, "load_history",
                               side_effect=lambda: list(history)), \
                mock.patch.object(bench_panel.bench, "history_with_logs",
                                  side_effect=lambda h: h), \
                mock.patch.object(bench_panel.bench, "delete_history_entry",
                                  side_effect=fake_delete), \
                mock.patch.object(bench_panel.QMessageBox, "question",
                                  return_value=bench_panel.QMessageBox.StandardButton.Yes):
            stub._refresh_bench_history()
            stub.bench_history_combo.setCurrentIndex(0)
            bench_panel.BenchPanelMixin._on_bench_delete_history(stub)
        # 삭제 전 보던 new.basalt가 사라지고 남은 old.basalt가 표시돼야 한다.
        self.assertEqual(stub.bench_history_combo.count(), 1)
        self.assertIn("old.basalt", stub.bench_result_meta.text())


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class PricingTimerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_reset_timer_stops_when_dialog_closes(self):
        class _Stub(QWidget, pricing_dialog.PricingMixin):
            def __init__(self):
                QWidget.__init__(self)
                self._last_state = {}
                self.ctrl = mock.MagicMock()
                self.api_key_edit = QLineEdit()
                self.armed_in_dialog = {}

        stub = _Stub()

        class _FakeDialog(pricing_dialog.QDialog):
            def exec(self):
                stub._on_reset_totals()
                stub.armed_in_dialog["active"] = stub._reset_timer.isActive()
                stub.armed_in_dialog["text"] = stub._p_reset.text()
                return 0

        with mock.patch.object(pricing_dialog, "QDialog", _FakeDialog):
            stub._open_pricing()
        self.assertTrue(stub.armed_in_dialog["active"])
        self.assertEqual(stub.armed_in_dialog["text"], "다시 눌러 초기화")
        # 대화상자가 닫힌 뒤에는 타이머가 다음 대화상자의 무장을 풀 수 없어야 한다.
        self.assertFalse(stub._reset_timer.isActive())


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class PricingDefaultTest(unittest.TestCase):
    """가격 기본값(Qwen4-35B-A3B 공식 API 가격) 내장 동작을 확인한다."""

    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def _open_with_totals(self, totals):
        class _Stub(QWidget, pricing_dialog.PricingMixin):
            def __init__(self):
                QWidget.__init__(self)
                self._last_state = {"totals": dict(totals)}
                self.ctrl = mock.MagicMock()
                self.api_key_edit = QLineEdit()

        stub = _Stub()

        class _FakeDialog(pricing_dialog.QDialog):
            def exec(self):
                return 0

        with mock.patch.object(pricing_dialog, "QDialog", _FakeDialog):
            stub._open_pricing()
        return stub

    def test_missing_server_pricing_uses_qwen4_official_default(self):
        stub = self._open_with_totals({
            "prompt": 1000000, "reused": 0, "written": 0})
        self.assertEqual(stub._p_in.text(), "0.06")
        self.assertEqual(stub._p_out.text(), "0.36")
        # 캐시 쓰기는 비워 입력 가격(0.06)이 적용되게 한다.
        self.assertEqual(stub._p_cw.text(), "")
        self.assertEqual(stub._p_ch.text(), "0.003")
        # 미리보기 비용도 기본 가격으로 계산돼야 한다(입력 1M = $0.06).
        self.assertEqual(stub._p_cost.text(), "$0.060")

    def test_saved_server_pricing_is_kept(self):
        stub = self._open_with_totals({
            "prompt": 1000000, "reused": 0, "written": 0,
            "cost_input_per_million": 1.0,
            "cost_output_per_million": 2.0,
            "cost_cache_write_per_million": None,
            "cost_cache_hit_per_million": 1.0,
        })
        self.assertEqual(stub._p_in.text(), "1")
        self.assertEqual(stub._p_out.text(), "2")
        self.assertEqual(stub._p_cw.text(), "")
        self.assertEqual(stub._p_ch.text(), "")

    def test_default_button_restores_official_prices(self):
        stub = self._open_with_totals({})
        stub._p_in.setText("9")
        stub._p_out.setText("9")
        stub._p_ch.setText("9")
        stub._apply_default_pricing()
        self.assertEqual(stub._p_in.text(), "0.06")
        self.assertEqual(stub._p_out.text(), "0.36")
        self.assertEqual(stub._p_cw.text(), "")
        self.assertEqual(stub._p_ch.text(), "0.003")

    def test_preset_combo_offers_latest_paid_apis(self):
        stub = self._open_with_totals({})
        labels = [stub._p_preset.itemText(i)
                  for i in range(stub._p_preset.count())]
        self.assertEqual(len(labels), len(pricing_dialog.PRICE_PRESETS))
        for name in ("GPT-6.2 Sol", "GPT-6.3 Astra", "Claude Sonnet 5.6",
                     "Claude Opus 5.6", "Gemini 3.8 Flash", "Gemini 4 Argon"):
            self.assertTrue(any(name in t for t in labels), name)
        # 첫 항목은 기본값(Qwen4)이어야 한다.
        self.assertIn("Qwen4-35B-A3B", labels[0])

    def test_preset_selection_fills_official_prices(self):
        stub = self._open_with_totals({
            "prompt": 1000000, "reused": 0, "written": 0})
        idx = next(i for i in range(stub._p_preset.count())
                   if "Claude Sonnet 5.6" in stub._p_preset.itemText(i))
        stub._p_preset.setCurrentIndex(idx)
        # Claude Sonnet 5.6 공식 가격: 입력 $2 · 출력 $10 · 캐시 쓰기(5분) $2.5 · 히트 $0.1
        self.assertEqual(stub._p_in.text(), "2")
        self.assertEqual(stub._p_out.text(), "10")
        self.assertEqual(stub._p_cw.text(), "2.5")
        self.assertEqual(stub._p_ch.text(), "0.1")
        # 미리보기: 입력 1M이 전부 쓰기 요금으로 계산된다(1M × $2.5).
        self.assertEqual(stub._p_cost.text(), "$2.50")

    def test_compare_table_ranks_apis_by_cost(self):
        stub = self._open_with_totals({
            "prompt": 1000000, "reused": 0, "written": 1000000})
        table = stub._p_cmp
        self.assertEqual(table.rowCount(), len(pricing_dialog.PRICE_PRESETS))
        costs = [float(table.item(r, 5).text().lstrip("$").replace(",", ""))
                 for r in range(table.rowCount())]
        self.assertEqual(costs, sorted(costs))
        # 가장 싼 것은 기본값 Qwen4(입력 $0.06 + 출력 $0.36 = $0.42)다.
        self.assertIn("Qwen4", table.item(0, 0).text())
        self.assertEqual(table.item(0, 5).text(), "$0.420")
        # 캐시 쓰기 요금이 없는 제공사는 '-'로 표시한다.
        qwen_row = next(r for r in range(table.rowCount())
                        if "Qwen4" in table.item(r, 0).text())
        self.assertEqual(table.item(qwen_row, 2).text(), "-")


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class RecommendButtonParentTest(unittest.TestCase):
    """추천 버튼이 부모 없이 화면에 뜨는(작은 창 깜빡임) 회귀를 막는다."""

    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_group_buttons_are_parented_before_visibility_is_set(self):
        from PySide6.QtWidgets import QLineEdit

        class _Stub(QWidget, settings_form.SettingsFormMixin):
            def __init__(self):
                QWidget.__init__(self)
                self.rec_btns = []
                self.inputs = {}
                self._field_labels = {}

            def _recommended_value(self, f):
                return 1 if f.path == ("server", "port") else None

            def _is_reference_machine(self):
                return False

            def _apply_recommend(self, f):
                pass

            def _make_input(self, f):
                return QLineEdit()

            def _watch_field_changes(self, w, path):
                pass

            def _make_model_browse_button(self):
                return QPushButton()

            def _make_profile_browse_button(self):
                return QPushButton()

        stub = _Stub()
        box = stub._make_settings_group(
            "제목", "설명", [("server", "port"), ("server", "host")])
        self.assertEqual(len(stub.rec_btns), 2)
        for btn, field in stub.rec_btns:
            # 부모 없는 최상위 창이면 시작 시 화면에 깜빡인다.
            self.assertIsNotNone(btn.parent())
            self.assertFalse(btn.isWindow())
            if field.path == ("server", "port"):
                self.assertFalse(btn.isHidden())
            else:
                self.assertTrue(btn.isHidden())
        self.assertIsNotNone(box)


if __name__ == "__main__":
    unittest.main()
