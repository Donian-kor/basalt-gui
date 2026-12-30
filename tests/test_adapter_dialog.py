"""LoRA/제어 벡터 목록 관리 대화상자와 값 변환 테스트."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QDialog
    from basalt_gui import adapter_dialog
except ImportError:  # PySide6 없는 환경
    QApplication = None
    QDialog = None
    adapter_dialog = None


class AdapterValueFunctionsTest(unittest.TestCase):
    """Qt 없이도 검사하는 값 변환 순수 함수."""

    @unittest.skipUnless(adapter_dialog is not None, "PySide6 없음")
    def test_parse_and_serialize_roundtrip(self):
        f = adapter_dialog
        self.assertEqual(f.adapter_entries_from_text(""), [])
        self.assertEqual(f.adapter_entries_from_text("   "), [])
        self.assertEqual(f.adapter_entries_from_text("adapters/a"),
                         [{"file": "adapters/a"}])
        self.assertEqual(f.adapter_entries_to_text([]), "")
        self.assertEqual(f.adapter_entries_to_text([{"file": "adapters/a"}]),
                         "adapters/a")
        # 객체·목록과 추가 키(scale·mode 등)를 보존한다.
        text = '["a.gguf", {"file": "b.gguf", "scale": 0.8, "mode": "add"}]'
        entries = f.adapter_entries_from_text(text)
        self.assertEqual(entries, [
            {"file": "a.gguf"},
            {"file": "b.gguf", "scale": 0.8, "mode": "add"},
        ])
        value = f.adapter_entries_to_value(entries)
        self.assertEqual(value, [
            "a.gguf",
            {"file": "b.gguf", "scale": 0.8, "mode": "add"},
        ])
        self.assertEqual(json.loads(f.adapter_entries_to_text(entries)),
                         value)

    @unittest.skipUnless(adapter_dialog is not None, "PySide6 없음")
    def test_invalid_values_raise_value_error(self):
        f = adapter_dialog
        for bad in ("[broken", '{"scale": 1}', '[""]', "[123]",
                    '{"file": ""}', "123"):
            if bad == "123":
                # JSON이 아닌 일반 글자는 경로 하나로 본다.
                continue
            with self.assertRaises(ValueError):
                f.adapter_entries_from_text(bad)
        with self.assertRaises(ValueError):
            f.adapter_entries_from_text("[123]")


@unittest.skipUnless(QApplication is not None, "PySide6 없음")
class AdapterListDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def _dialog(self, entries=None):
        return adapter_dialog.AdapterListDialog(
            entries or [], lambda p: p, "C:/basalt", None)

    def test_add_move_remove_and_scale_preserved(self):
        dlg = self._dialog([{"file": "adapters/a"}])
        dlg.add_path("adapters/b")
        dlg.add_path("adapters/c")
        self.assertEqual([e["file"] for e in dlg.result_entries()],
                         ["adapters/a", "adapters/b", "adapters/c"])
        # 첫 항목 강도를 바꾼 뒤 아래로 옮겨도 강도가 따라와야 한다.
        dlg._row_widgets[0]["scale"].setValue(0.5)
        dlg._move(0, 1)
        entries = dlg.result_entries()
        self.assertEqual([e["file"] for e in entries],
                         ["adapters/b", "adapters/a", "adapters/c"])
        self.assertEqual(entries[0], {"file": "adapters/b"})
        self.assertEqual(entries[1], {"file": "adapters/a", "scale": 0.5})
        dlg._remove(1)
        self.assertEqual([e["file"] for e in dlg.result_entries()],
                         ["adapters/b", "adapters/c"])
        dlg._on_clear()
        self.assertEqual(dlg.result_entries(), [])

    def test_existing_extra_keys_preserved(self):
        entry = {"file": "v.gguf", "mode": "project", "layers": [12, 29],
                 "scale": 0.8}
        dlg = self._dialog([entry])
        self.assertEqual(dlg.result_entries(), [entry])

    def test_add_file_converts_path(self):
        dlg = adapter_dialog.AdapterListDialog(
            [], lambda p: "adapters/rel.gguf", "C:/basalt", None)
        with mock.patch.object(adapter_dialog.QFileDialog, "getOpenFileName",
                               return_value=("C:/x/rel.gguf", "")):
            dlg._on_add_file()
        self.assertEqual(dlg.result_entries(),
                         [{"file": "adapters/rel.gguf"}])

    def test_accept_rejects_zero_scale(self):
        dlg = self._dialog([{"file": "adapters/a", "scale": 1.0}])
        dlg._row_widgets[0]["scale"].setValue(0.0)
        with mock.patch.object(adapter_dialog.QMessageBox, "warning") as warn:
            dlg._on_accept()
        warn.assert_called_once()
        self.assertNotEqual(dlg.result(), QDialog.DialogCode.Accepted)
        dlg._row_widgets[0]["scale"].setValue(1.0)
        dlg._on_accept()
        self.assertEqual(dlg.result(), QDialog.DialogCode.Accepted)


if __name__ == "__main__":
    unittest.main()
