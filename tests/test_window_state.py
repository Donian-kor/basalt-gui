"""window_state.py(창 상태 기억) 단위 테스트 - LOCALAPPDATA를 임시 폴더로 돌린다."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from basalt_gui import window_state


class WindowStateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def _write_raw(self, obj):
        path = window_state._window_state_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)

    def test_splitter_roundtrip_and_validation(self):
        self.assertIsNone(window_state._load_splitter_sizes())
        window_state._save_splitter_sizes([300, 200])
        self.assertEqual(window_state._load_splitter_sizes(), [300, 200])
        self._write_raw({"status_log_splitter": [0, -1]})
        self.assertIsNone(window_state._load_splitter_sizes())

    def test_table_widths_roundtrip_and_validation(self):
        self.assertEqual(window_state._load_table_widths(), {})
        # 기본값과 길이가 다르면 무시된다.
        window_state._save_table_widths({"slots": [1, 2]})
        self.assertEqual(window_state._load_table_widths(), {})
        widths = {"slots": window_state._TABLE_DEFAULT_WIDTHS["slots"]}
        window_state._save_table_widths(widths)
        self.assertEqual(window_state._load_table_widths(), widths)

    def test_geometry_roundtrip_and_other_keys_preserved(self):
        window_state._save_window_geometry(b"\x01\x02")
        self.assertEqual(window_state._load_window_geometry(), b"\x01\x02")
        window_state._save_table_widths(
            {"hw": window_state._TABLE_DEFAULT_WIDTHS["hw"]})
        self.assertEqual(window_state._load_window_geometry(), b"\x01\x02")
        self._write_raw({"geometry": "zz"})  # 잘못된 hex는 무시
        self.assertIsNone(window_state._load_window_geometry())

    def test_broken_json_is_ignored(self):
        path = window_state._window_state_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(window_state._read_window_json(), {})
        self.assertIsNone(window_state._load_splitter_sizes())
        # 깨진 파일 위에 저장해도 예외 없이 새 값이 읽힌다.
        window_state._save_splitter_sizes([10, 20])
        self.assertEqual(window_state._load_splitter_sizes(), [10, 20])


if __name__ == "__main__":
    unittest.main()
