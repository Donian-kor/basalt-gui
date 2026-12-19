"""상태 패널 회귀 검증(위젯 없이 가능한 범위)."""

from __future__ import annotations

import unittest

from basalt_gui import fields, status_panel


class DummyPanel:
    """_web_ui_url만 돌려보는 최소 객체(위젯 없음)."""

    inputs: dict = {}


class WebUiUrlTest(unittest.TestCase):
    def test_helpers_are_imported(self):
        # 웹 UI 버튼 클릭에서 NameError가 나면 조용히 아무 일도 일어나지 않는다.
        self.assertTrue(hasattr(status_panel, "QLineEdit"))
        self.assertTrue(hasattr(status_panel, "QSpinBox"))

    def test_default_url(self):
        self.assertEqual(status_panel.StatusPanelMixin._web_ui_url(DummyPanel()),
                         "http://127.0.0.1:8080/")


class Fields08Test(unittest.TestCase):
    def test_new_0_8_fields_exist(self):
        paths = {f.path for f in fields.FIELDS}
        for path in (("models", 0, "kv-pool"), ("server", "web-host"),
                     ("server", "web-port"), ("server", "max-loaded-models"),
                     ("server", "max-queue"), ("server", "queue-timeout")):
            self.assertIn(path, paths)

    def test_q4_0_removed_from_kv_options(self):
        kv_field = next(f for f in fields.FIELDS if f.path == ("models", 0, "kv"))
        self.assertNotIn("q4_0", kv_field.opts)
        self.assertIn("nvfp4", kv_field.opts)


class Fields09Test(unittest.TestCase):
    def test_new_0_9_fields_exist(self):
        paths = {f.path for f in fields.FIELDS}
        for path in (("engine", "conversation-idle-seconds"), ("engine", "no-prompt-split"),
                     ("engine", "peer-reserve-mib"), ("engine", "draft-vocab"),
                     ("engine", "expert-profile-save-every"), ("server", "pool-spread")):
            self.assertIn(path, paths)

    def test_drafter_has_dmtp(self):
        drafter = next(f for f in fields.FIELDS if f.path == ("models", 0, "drafter"))
        self.assertIn("dmtp", drafter.opts)

    def test_peer_reserve_value(self):
        from basalt_gui.view import _peer_reserve_value
        self.assertEqual(_peer_reserve_value("1024"), 1024)
        self.assertEqual(_peer_reserve_value("1024, 2048"), [1024, 2048])
        self.assertEqual(_peer_reserve_value(""), "")
        self.assertEqual(_peer_reserve_value("abc"), "abc")

    def test_seed_is_clearable_line(self):
        # 0이 아니라 빈 값이 랜덤이므로 스핀박스가 아닌 비울 수 있는 입력이어야 한다.
        f = next(f for f in fields.FIELDS if f.path == ("models", 0, "seed"))
        self.assertEqual(f.kind, "line")

    def test_optional_int_value(self):
        from basalt_gui.view import _optional_int_value
        self.assertEqual(_optional_int_value("42"), 42)
        self.assertEqual(_optional_int_value(""), "")
        self.assertEqual(_optional_int_value("abc"), "abc")


class AdvancedFieldsTest(unittest.TestCase):
    def test_advanced_fields_exist(self):
        paths = {f.path for f in fields.FIELDS}
        for path in (("models", 0, "gpu-mode"), ("models", 0, "gpu-share"),
                     ("models", 0, "top-p"), ("models", 0, "top-k"),
                     ("models", 0, "min-p"), ("models", 0, "seed"),
                     ("models", 0, "reasoning-effort"), ("models", 0, "idle-unload"),
                     ("models", 0, "idle-sleep"), ("models", 0, "grammar"),
                     ("server", "health-loading"), ("server", "totals-file")):
            self.assertIn(path, paths)

    def test_gpu_mode_options(self):
        f = next(f for f in fields.FIELDS if f.path == ("models", 0, "gpu-mode"))
        for opt in ("peer", "split", "pool"):
            self.assertIn(opt, f.opts)


class SlotState09Test(unittest.TestCase):
    def test_preempted_is_translated(self):
        # 0.9.0 배치 스케줄러의 선점 상태가 영문 원문 대신 한글로 나와야 한다.
        self.assertEqual(status_panel.StatusPanelMixin._SLOT_STATE_KO.get("preempted"), "선점됨")


if __name__ == "__main__":
    unittest.main()