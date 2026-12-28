"""gpu_plan_dialog.py(--gpu-plan 초보자용 결과 해석) 단위 테스트.

해석 순수 함수는 Qt 없이, 대화상자는 offscreen으로 검사한다.
JSON 예시는 basalt 문서(docs/configuration/gpus.md)의 --gpu-plan 응답 예를 따랐다.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from basalt_gui.gpu_plan_dialog import (
    _card_names,
    _card_rows,
    _condition_items,
    _fmt_bytes,
    _fmt_ctx,
    _host_rows,
    _mode_label,
    _role_label,
    _verdict_info,
    format_gpu_plan_text,
)

SAMPLE = {
    "arch": "museglimmer", "model": "Muse Glimmer 1.5", "community_kv": "int8",
    "quality_flags": "", "quality_window": "4096", "lossy": "",
    "kv": ["fp16", "int8"], "spec": 0, "max_context": 262144,
    "devices": "0",
    "cards": [{"visible": 0, "token": "0", "smi": 0, "name": "RTX 5060"}],
    "mode": "one", "shares": [1.0], "notes": ["gpu 0: RTX 5060 선택"],
    "warning": "카드 0의 여유가 적습니다", "error": "", "visible_count": 1,
    "memory": {
        "kv": "int8", "context": 262144, "verdict": "ram", "why": "",
        "experts": {"total": 10240, "bytes": 18119557120},
        "cards": [{
            "device": 0, "visible": 0, "role": "main", "free": 16516710400,
            "total": 16660430848, "reclaimed": 0, "reserve": 570425344,
            "weights": 2732589056,
            "kv": {"bytes": 123153408, "per_token": 12100, "full": 3245534208},
            "workspace": 235979936, "runtime": 494385984, "vision": 0,
            "experts": {"count": 6984, "full": 5219, "bytes": 12359780352, "share": 0.682},
            "used": 15945888736,
        }],
        "host": {"experts": 5021, "expert_bytes": 18119557120, "ple_mode": "direct",
                 "ple": 0, "pinned": 1264386048, "pageable": 0,
                 "total": 19383943168, "available": 122246189056},
        "largest_context": {"fp16": {"starts": 537600, "fits": 0},
                            "int8": {"starts": 977920, "fits": 0}},
    },
    "exit_code": 0,
}


class FormatTest(unittest.TestCase):
    def test_fmt_bytes(self):
        self.assertEqual(_fmt_bytes(0), "0 GB")
        self.assertEqual(_fmt_bytes(None), "0 GB")
        self.assertEqual(_fmt_bytes(True), "0 GB")  # bool은 숫자로 치지 않는다
        self.assertEqual(_fmt_bytes(512 * 1024), "512 KB")
        self.assertEqual(_fmt_bytes(235979936), "225 MB")
        self.assertEqual(_fmt_bytes(2732589056), "2.5 GB")
        self.assertEqual(_fmt_bytes("bad"), "0 GB")

    def test_fmt_ctx(self):
        self.assertEqual(_fmt_ctx(262144), "262,144 토큰")
        self.assertEqual(_fmt_ctx(0), "-")
        self.assertEqual(_fmt_ctx(None), "-")
        self.assertEqual(_fmt_ctx("abc"), "-")

    def test_mode_and_role_labels(self):
        self.assertEqual(_mode_label("one"), "GPU 1장 사용")
        self.assertEqual(_mode_label("peer"), "GPU 협업 — 전문가 분담(peer)")
        self.assertEqual(_mode_label(""), "GPU 미지정")
        self.assertEqual(_role_label("main"), "주 카드 — 모델 본체 실행")
        self.assertEqual(_role_label("weird"), "weird")


class VerdictTest(unittest.TestCase):
    def test_verdict_ram(self):
        info = _verdict_info(SAMPLE)
        self.assertEqual(info["key"], "ram")
        self.assertEqual(info["state"], "checking")

    def test_verdict_fits_and_no(self):
        fits = dict(SAMPLE, memory=dict(SAMPLE["memory"], verdict="fits"))
        self.assertEqual(_verdict_info(fits)["label"], "시작 가능")
        no = dict(SAMPLE, memory=dict(SAMPLE["memory"], verdict="no", why="vram 부족"))
        info = _verdict_info(no)
        self.assertEqual(info["label"], "시작 불가")
        self.assertEqual(info["state"], "down")

    def test_gpu_choice_error_comes_first(self):
        r = dict(SAMPLE, error="no CUDA card", memory=None)
        self.assertEqual(_verdict_info(r)["key"], "gpu-error")

    def test_no_dryrun_model(self):
        r = {"memory": None, "memory_reason": "qwen4: allocates as it goes"}
        self.assertEqual(_verdict_info(r)["key"], "no-dryrun")

    def test_unparseable_result(self):
        self.assertEqual(_verdict_info({"raw": "..."})["key"], "unknown")
        self.assertEqual(_verdict_info({})["key"], "unknown")
        self.assertEqual(_verdict_info(None)["key"], "unknown")  # None이어도 안전


class InterpretTest(unittest.TestCase):
    def test_card_names_by_visible(self):
        self.assertEqual(_card_names(SAMPLE), {0: "RTX 5060"})
        self.assertEqual(_card_names({}), {})

    def test_card_rows_skip_zero_and_describe(self):
        rows = _card_rows(SAMPLE["memory"]["cards"][0])
        names = [r[0] for r in rows]
        self.assertIn("가중치(모델 본체)", names)
        self.assertIn("KV 캐시(대화 기억)", names)   # "→ 최대" 표기가 붙는다
        self.assertIn("전문가(Expert)", names)
        self.assertNotIn("이미지 인코더", names)       # vision 0은 생략
        kv_row = rows[names.index("KV 캐시(대화 기억)")]
        self.assertIn("→ 최대 3.0 GB", kv_row[1])

    def test_host_rows_ram_verdict(self):
        rows = _host_rows(SAMPLE["memory"]["host"])
        names = [r[0] for r in rows]
        self.assertIn("RAM에서 처리하는 전문가", names)  # verdict ram: 5,021개
        self.assertIn("시작 전 가용 RAM", names)

    def test_condition_items(self):
        items = dict(_condition_items(SAMPLE, SAMPLE["memory"]))
        self.assertEqual(items["모델"], "Muse Glimmer 1.5")
        self.assertEqual(items["계획된 컨텍스트"], "262,144 토큰")
        self.assertEqual(items["GPU 모드"], "GPU 1장 사용")
        self.assertEqual(items["사용 GPU"], "0 RTX 5060")
        # shares가 1개뿐이면 비율 항목을 만들지 않는다
        self.assertNotIn("GPU 비율", items)

    def test_summary_text_contains_key_facts(self):
        text = format_gpu_plan_text(SAMPLE)
        self.assertIn("일부 전문가를 RAM이 처리", text)
        self.assertIn("RTX 5060", text)
        self.assertIn("시작 최대 977,920 토큰", text)
        self.assertIn("전부 적재 최대 불가", text)
        self.assertIn("⚠", text)

    def test_summary_text_of_unparseable_is_empty(self):
        self.assertEqual(format_gpu_plan_text({"raw": "x"}), "")


try:
    from PySide6.QtWidgets import QApplication, QLabel, QProgressBar
    from basalt_gui.gpu_plan_dialog import GpuPlanDialog
except ImportError:  # PySide6 없는 환경
    QApplication = None
    GpuPlanDialog = None
    QProgressBar = None
    QLabel = None


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class DialogSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_dialog_renders_sample(self):
        dlg = GpuPlanDialog(SAMPLE)
        try:
            labels = [w.text() for w in dlg.findChildren(QLabel)]
            self.assertTrue(any("일부 전문가를 RAM이 처리" in t for t in labels))
            self.assertTrue(any("RTX 5060" in t for t in labels))
            bars = dlg.findChildren(QProgressBar)
            # GPU 1장 + RAM 1개 = 게이지 2개
            self.assertEqual(len(bars), 2)
            self.assertEqual(bars[0].value(), 96)  # GPU: 15945888736 / 16660430848
            self.assertEqual(bars[1].value(), 16)  # RAM: 19383943168 / 122246189056
        finally:
            dlg.deleteLater()

    def test_dialog_with_empty_and_error_results(self):
        for r in ({}, None, {"raw": "not json", "exit_code": 1, "stderr": "boom"},
                  dict(SAMPLE, error="no CUDA card", memory=None)):
            dlg = GpuPlanDialog(r)
            try:
                self.assertTrue(dlg.windowTitle().startswith("메모리 계획"))
            finally:
                dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
