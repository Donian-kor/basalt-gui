"""formatters.py(표시용 숫자·로그 포맷터) 단위 테스트."""

from __future__ import annotations

import unittest

from basalt_gui.formatters import (
    _big, _dur_ms, _fmt_gib, _fmt_int, _fmt_num, _fmt_pct, _is_warn, _kt,
    _log_color, _log_level, _price_str, _short, _usd,
)


class NumFormatTest(unittest.TestCase):
    def test_fmt_num(self):
        self.assertEqual(_fmt_num(1.234, 2), "1.23")
        self.assertEqual(_fmt_num("2.5"), "2.5")
        self.assertEqual(_fmt_num(None), "-")
        self.assertEqual(_fmt_num(True), "-")  # bool은 숫자가 아니다
        self.assertEqual(_fmt_num("abc"), "abc")

    def test_fmt_int(self):
        self.assertEqual(_fmt_int(1234567), "1,234,567")
        self.assertEqual(_fmt_int("42.9"), "42")
        self.assertEqual(_fmt_int(None), "-")
        self.assertEqual(_fmt_int(False), "-")

    def test_compact_units(self):
        self.assertEqual(_kt(41200), "41.2k")
        self.assertEqual(_kt(262000), "262k")
        self.assertEqual(_kt(999), "999")
        self.assertEqual(_kt("bad"), "0")

    def test_big(self):
        self.assertEqual(_big(2_000_000), "2M")
        self.assertEqual(_big(1_500_000), "1.5M")
        self.assertEqual(_big(1500), "1.5k")
        self.assertEqual(_big("x"), "-")

    def test_short(self):
        self.assertEqual(_short(1_500), "1.5K")
        self.assertEqual(_short(2_300_000), "2.3M")
        self.assertEqual(_short(1_280_000_000), "1.28B")
        self.assertEqual(_short(None), "0")

    def test_usd(self):
        self.assertEqual(_usd(0), "$0")
        self.assertEqual(_usd(None), "$0")
        self.assertEqual(_usd(0.0012), "$0.0012")
        self.assertEqual(_usd(0.123), "$0.123")
        self.assertEqual(_usd(12.5), "$12.50")
        self.assertEqual(_usd(1234.5), "$1,234.50")
        self.assertEqual(_usd("bad"), "$0")

    def test_dur_ms(self):
        self.assertEqual(_dur_ms(1500), "2 s")
        self.assertEqual(_dur_ms(90_000), "2 min")
        self.assertEqual(_dur_ms(3_600_000), "1.0 h")
        self.assertEqual(_dur_ms(0), "-")
        self.assertEqual(_dur_ms(None), "-")

    def test_price_str(self):
        self.assertEqual(_price_str(2.0), "2")
        self.assertEqual(_price_str(2.5), "2.5")
        self.assertEqual(_price_str("bad"), "")

    def test_fmt_gib_pct(self):
        self.assertEqual(_fmt_gib(2 * 1024 ** 3), "2.0")
        self.assertEqual(_fmt_gib(None), "-")
        self.assertEqual(_fmt_pct(0.5), "50%")
        self.assertEqual(_fmt_pct(75), "75%")
        self.assertEqual(_fmt_pct(None), "-")


class LogFormatTest(unittest.TestCase):
    def test_log_level(self):
        self.assertEqual(_log_level("[warn] hot"), "warn")
        self.assertEqual(_log_level("no tag"), "")

    def test_is_warn_and_color(self):
        self.assertTrue(_is_warn("[error] boom"))
        self.assertTrue(_is_warn("[warning] hmm"))
        self.assertFalse(_is_warn("[info] ok"))
        self.assertEqual(_log_color("[warn] x").name(), "#d97706")
        self.assertIsNone(_log_color("[info] x"))


if __name__ == "__main__":
    unittest.main()
