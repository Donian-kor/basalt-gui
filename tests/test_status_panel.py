"""상태 패널 회귀 검증(위젯 없이 가능한 범위)."""

from __future__ import annotations

import unittest

from basalt_gui import status_panel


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


if __name__ == "__main__":
    unittest.main()