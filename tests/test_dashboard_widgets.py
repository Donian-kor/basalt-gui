"""대시보드 시각 위젯(톤 기준·게이지·슬롯 타일) 단위 테스트."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
    from basalt_gui import dashboard_widgets as dw
except ImportError:  # PySide6 없는 환경
    QApplication = None
    dw = None


class ToneRulesTest(unittest.TestCase):
    def test_usage_tone_thresholds(self):
        self.assertEqual(dw.usage_tone(None), "primary")
        self.assertEqual(dw.usage_tone(True), "primary")
        self.assertEqual(dw.usage_tone(79.9), "primary")
        self.assertEqual(dw.usage_tone(80), "amber")
        self.assertEqual(dw.usage_tone(90), "red")
        self.assertEqual(dw.usage_tone("95"), "red")

    def test_queue_tone_thresholds(self):
        self.assertEqual(dw.queue_tone(None), "neutral")
        self.assertEqual(dw.queue_tone(0), "neutral")
        self.assertEqual(dw.queue_tone(1), "amber")
        self.assertEqual(dw.queue_tone(5), "red")


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class MeterAndCardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_section_card_keeps_title_and_hint(self):
        card, layout, hint = dw.make_section_card("슬롯", "총 2개")
        self.assertEqual(card.property("dashCard"), "true")
        self.assertEqual(card.accessibleName(), "슬롯")
        self.assertEqual(hint.text(), "총 2개")
        self.assertIsNotNone(layout)

    def test_set_meter_clamps_and_sets_tone(self):
        bar = dw.make_meter()
        dw.set_meter(bar, 150)
        self.assertEqual(bar.value(), 100)
        self.assertEqual(bar.property("tone"), "red")
        dw.set_meter(bar, 40)
        self.assertEqual(bar.value(), 40)
        self.assertEqual(bar.property("tone"), "primary")
        dw.set_meter(bar, None)
        self.assertEqual(bar.value(), 0)


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class SlotTilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def _slot(self, sid, state, used, n_ctx, tok_s=None):
        return {"id": sid, "state": state, "ctx_used": used, "n_ctx": n_ctx,
                "tok_s": tok_s, "is_processing": state == "processing"}

    def test_empty_slots_hide_tiles(self):
        tiles = dw.SlotTiles()
        tiles.update_slots([], {"idle": "대기"})
        self.assertFalse(tiles.isVisible())
        self.assertEqual(tiles._layout.count(), 0)

    def test_tiles_show_state_and_context_percent(self):
        tiles = dw.SlotTiles()
        state_ko = {"idle": "대기", "processing": "생성 중"}
        tiles.update_slots([
            self._slot(0, "processing", 2048, 8192, 42.5),
            self._slot(1, "idle", 0, 8192),
        ], state_ko)
        self.assertEqual(tiles._layout.count(), 2)
        first = tiles._layout.itemAt(0).widget()
        self.assertEqual(first.property("slotTile"), "true")
        labels = first.findChildren(dw.QLabel)
        texts = [label.text() for label in labels]
        self.assertIn("슬롯 0", texts)
        self.assertIn("생성 중", texts)
        self.assertIn("컨텍스트 25% · 2.0k/8.2k", texts)
        self.assertIn("42.5 tok/s", texts)
        badge = next(label for label in labels if label.text() == "생성 중")
        self.assertEqual(badge.property("tone"), "green")


if __name__ == "__main__":
    unittest.main()
