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


if __name__ == "__main__":
    unittest.main()