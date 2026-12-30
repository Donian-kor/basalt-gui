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

    def _slot(self, sid, state, used, n_ctx, tok_s=None,
              generated=0, hit=None):
        return {"id": sid, "state": state, "ctx_used": used, "n_ctx": n_ctx,
                "tok_s": tok_s, "generated": generated, "hit": hit,
                "is_processing": state == "processing"}

    def test_empty_slots_hide_tiles(self):
        tiles = dw.SlotTiles()
        tiles.update_slots([], {"idle": "대기"})
        self.assertFalse(tiles.isVisible())
        self.assertEqual(tiles._layout.count(), 0)

    def test_tiles_show_state_and_context_percent(self):
        tiles = dw.SlotTiles()
        state_ko = {"idle": "대기", "processing": "생성 중"}
        tiles.update_slots([
            self._slot(0, "processing", 2048, 8192, 42.5,
                       generated=128, hit={"vram": 0.88}),
            self._slot(1, "idle", 0, 8192),
        ], state_ko)
        self.assertEqual(tiles._layout.count(), 2)
        first = tiles._layout.itemAt(0).widget()
        self.assertEqual(first.property("slotTile"), "true")
        labels = first.findChildren(dw.QLabel)
        texts = [label.text() for label in labels]
        self.assertIn("슬롯 0", texts)
        self.assertIn("생성 중", texts)
        self.assertIn("출력 128 토큰", texts)
        self.assertIn("VRAM 적중 88%", texts)
        # 상단 KPI(속도·컨텍스트)와 겹치는 값은 타일에 다시 표시하지 않는다.
        self.assertNotIn("42.5 tok/s", texts)
        self.assertFalse(any("컨텍스트" in t for t in texts))
        # 세부 값은 툴팁에 남겨 둔다.
        self.assertIn("2,048 / 8,192 토큰", first.toolTip())
        self.assertIn("42.5 tok/s", first.toolTip())
        badge = next(label for label in labels if label.text() == "생성 중")
        self.assertEqual(badge.property("tone"), "green")
        # 단일 GPU 환경에서 의미없던 진행바는 슬롯 타일에서 뺀다.
        self.assertEqual(first.findChildren(dw.QProgressBar), [])


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class HardwareBoardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_single_gpu_is_big_card_and_side_has_cpu_ram_disk(self):
        board = dw.HardwareBoard()
        board.update_hardware(
            {"gpus": [{"index": 0, "util": 77, "temp": 68, "power": 180,
                       "power_limit": 250, "mem_used": 9 * 1024**3,
                       "mem_total": 16 * 1024**3, "sm_clock": 2100,
                       "pcie_rx_mb": 120, "pcie_tx_mb": 8}],
             "cpu": 22, "ram_used": 12 * 1024**3, "ram_total": 32 * 1024**3,
             "disk_read_mb": 3.5},
            {"gpus": [{"index": 0, "name": "RTX 4090"}],
             "cpu_name": "Ryzen 9", "cores": 16, "threads": 32})
        self.assertTrue(board.isVisible())
        self.assertEqual(board._layout.count(), 2)
        gpu_card = board._layout.itemAt(0).widget()
        texts = [l.text() for l in gpu_card.findChildren(dw.QLabel)]
        self.assertIn("GPU 0 · RTX 4090", texts)
        self.assertIn("77%", texts)
        self.assertIn("68°C", texts)
        side = board._layout.itemAt(1).widget()
        side_texts = [l.text() for l in side.findChildren(dw.QLabel)]
        self.assertIn("CPU", side_texts)
        self.assertIn("RAM", side_texts)
        self.assertIn("디스크", side_texts)

    def test_no_gpu_still_shows_empty_card(self):
        board = dw.HardwareBoard()
        board.update_hardware({"cpu": 5}, {})
        self.assertEqual(board._layout.count(), 2)
        gpu_card = board._layout.itemAt(0).widget()
        texts = [l.text() for l in gpu_card.findChildren(dw.QLabel)]
        self.assertIn("GPU 정보 없음", texts)


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class RequestListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_requests_render_as_summary_rows(self):
        req_list = dw.RequestList()
        req_list.update_requests([
            {"id": 101, "path": "/v1/chat/completions", "duration_s": 3.2,
             "decode_tok_s": 42.5, "prompt_tokens": 1200,
             "output_tokens": 128, "ttft_s": 0.42, "reused": 400},
            {"id": 100, "path": "/v1/completions", "duration_s": 1.1,
             "prompt_tokens": 200, "output_tokens": 30},
        ])
        self.assertTrue(req_list.isVisible())
        self.assertEqual(req_list._layout.count(), 2)
        row = req_list._layout.itemAt(0).widget()
        texts = [l.text() for l in row.findChildren(dw.QLabel)]
        self.assertIn("요청 #101", texts)
        self.assertIn("/v1/chat/completions", texts)
        self.assertIn("3.2초 · 42.5 tok/s", texts)

    def test_empty_requests_show_hint(self):
        req_list = dw.RequestList()
        req_list.update_requests([])
        self.assertTrue(req_list.isVisible())
        self.assertEqual(req_list._layout.count(), 1)
        row = req_list._layout.itemAt(0).widget()
        self.assertEqual(row.text(), "아직 요청 기록이 없습니다.")


if __name__ == "__main__":
    unittest.main()
