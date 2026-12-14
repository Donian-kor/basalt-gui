"""sparkline.py(미니 그래프) 단위 테스트.

Series(순수 파이썬)는 데이터 동작을, Sparkline은 오프스크린에서
깨지지 않고 그려지는지만 확인한다.
"""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from basalt_gui.sparkline import Series, Sparkline  # noqa: E402

_app = None


def _app_instance():
    """위젯 테스트용 QApplication. 없으면 만들고, 만들 수 없으면 None.

    QApplication.instance()는 QCoreApplication만 있어도 그 객체를 돌려주므로
    isinstance로 진짜 QApplication인지 확인한다. QCoreApplication만 있으면
    QApplication을 새로 만들지 않고 위젯 테스트를 건너뛴다.
    """
    global _app
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    if QCoreApplication.instance() is None:
        _app = QApplication([])
        return _app
    return None


class SeriesTest(unittest.TestCase):
    def test_push_keeps_capacity(self):
        s = Series(capacity=5)
        for i in range(12):
            s.push(float(i))
        self.assertEqual(s.values(), [7.0, 8.0, 9.0, 10.0, 11.0])
        self.assertEqual(s.last(), 11.0)
        self.assertEqual(len(s), 5)

    def test_push_ignores_non_numeric(self):
        s = Series()
        s.push(None)
        s.push("50")
        s.push(True)
        s.push(3)
        self.assertEqual(s.values(), [3])

    def test_clear(self):
        s = Series()
        s.push(1)
        s.clear()
        self.assertEqual(s.values(), [])
        self.assertIsNone(s.last())

    def test_minimum_capacity(self):
        s = Series(capacity=1)
        self.assertEqual(s.capacity, 2)


class SparklineTest(unittest.TestCase):
    def setUp(self):
        self.app = _app_instance()
        if self.app is None:
            self.skipTest("QCoreApplication만 있는 환경 — 위젯 테스트 건너뜀")

    def test_paint_with_data_and_empty(self):
        """실제 그리기 경로를 확인한다(환경 변수로 켜는 무거운 검증).

        다른 테스트가 QCoreApplication을 먼저 만드는 환경에서는 grab()이
        프로세스를 죽일 수 있어, 평소에는 건너뛰고BASALT_GUI_PAINT_TEST=1
        일 때만 그린다.
        """
        if not os.environ.get("BASALT_GUI_PAINT_TEST"):
            self.skipTest("paint smoke: BASALT_GUI_PAINT_TEST=1 일 때 실행")
        g = Sparkline(capacity=10, fixed_max=100.0)
        for v in (0, 20, 40, 100, 60):
            g.push(v)
        g.resize(120, 40)
        g.grab()  # 실제 그리기(오프스크린) — 예외가 없으면 통과
        g.clear()
        g.grab()  # 데이터 없을 때의 placeholder 경로

    def test_push_none_is_ignored(self):
        g = Sparkline()
        g.push(None)
        self.assertEqual(g.series.values(), [])
        g.push(7)
        self.assertEqual(g.series.values(), [7])

    def test_color_setter(self):
        g = Sparkline(color="#2563eb")
        g.color = "#dc2626"
        self.assertEqual(g.color.name(), "#dc2626")


if __name__ == "__main__":
    unittest.main()