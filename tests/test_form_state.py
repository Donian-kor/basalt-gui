"""설정 폼의 변경 감지·저장(_gather) 상태 테스트.

설정 파일에 없는 항목은 엔진 기본값을 쓴다는 뜻이므로, 화면에 표시된
기본값을 변경으로 오인하거나 저장 시 새로 써 넣지 않아야 한다.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
    from basalt_gui import config_io
    from basalt_gui import view
    from basalt_gui.fields import FIELDS
except ImportError:  # PySide6 없는 환경
    QApplication = None
    config_io = None
    view = None
    FIELDS = []


class _Form(view.SettingsFormMixin if view is not None else object):
    """MainWindow 없이 폼 입력 위젯과 변경 감지만 검사하는 최소 객체."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._orig_paths = {f.path for f in FIELDS
                            if config_io.has_path(cfg, f.path)}
        self.clamped = {}
        self._unknown_combo = {}
        self._touched_paths = set()
        self._loading_form = False
        self.inputs = {}
        self._model_combo = None
        self._profile_combo = None
        self._hardware = {}
        self._loading_form = True
        try:
            for f in FIELDS:
                w = self._make_input(f)
                self._watch_field_changes(w, f.path)
                self.inputs[f.path] = w
                self._set_widget(w, f, config_io.get_path(cfg, f.path))
        finally:
            self._loading_form = False
        self._touched_paths = set()

    # 실제 빌드에서 연결하는 시그널 핸들러(테스트에선 필요 없음).
    def _refresh_field_marks(self, *args):
        pass

    def statusBar(self):
        return mock.MagicMock()

    def _on_model_combo_activated(self, *args):
        pass

    def _on_profile_combo_activated(self, *args):
        pass

    def _value(self, path):
        return view.MainWindow._value(self, path)

    def _field_is_changed(self, f):
        return view.MainWindow._field_is_changed(self, f)

    def _check_dirty(self):
        return view.MainWindow._check_dirty(self)


@unittest.skipUnless(view is not None, "PySide6 없음")
class MissingFieldStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def _min_cfg(self):
        return {"models": [{"model": "models/test.basalt"}],
                "engine": {}, "server": {}}

    def test_missing_fields_not_dirty_on_load(self):
        form = _Form(self._min_cfg())
        # checkpoint-pool-mib(최소 128), pool-workers(최소 1), stall-seconds(최소 30),
        # port(최소 1), max-context(최소 1024), frequency-penalty(최소 음수) 등
        self.assertEqual(form._check_dirty(), [])

    def test_gather_does_not_write_untouched_missing_fields(self):
        form = _Form(self._min_cfg())
        gathered = form._gather()
        self.assertEqual(gathered["engine"], {})
        self.assertEqual(gathered["server"], {})
        self.assertEqual(gathered["models"][0],
                         {"model": "models/test.basalt"})

    def test_changed_missing_field_is_dirty_and_saved(self):
        form = _Form(self._min_cfg())
        form.inputs[("engine", "pool-workers")].setValue(4)
        dirty = form._check_dirty()
        self.assertEqual(len(dirty), 1)
        self.assertIn("pool-workers", dirty[0])
        self.assertEqual(form._gather()["engine"].get("pool-workers"), 4)

    def test_present_field_change_still_detected(self):
        cfg = self._min_cfg()
        cfg["engine"]["pool-workers"] = 4
        form = _Form(cfg)
        self.assertEqual(form._check_dirty(), [])
        form.inputs[("engine", "pool-workers")].setValue(1)
        self.assertEqual(len(form._check_dirty()), 1)
        self.assertEqual(form._gather()["engine"]["pool-workers"], 1)

    def test_user_setting_neutral_value_is_saved(self):
        # 파일에 없던 항목이라도 사용자가 직접 중립값(최소값)으로 바꿨으면 저장해야 한다.
        form = _Form(self._min_cfg())
        w = form.inputs[("models", 0, "max-running")]
        w.setValue(5)
        w.setValue(1)  # 최솟값(=미편집 표시값)과 같지만 사용자가 만진 값
        dirty = form._check_dirty()
        self.assertTrue(any("max-running" in d for d in dirty), dirty)
        self.assertEqual(form._gather()["models"][0]["max-running"], 1)

    def test_legacy_kv_pool_false_roundtrips(self):
        # 예전 kv-pool:false가 'false' 문자열로 바뀌거나 거짓 변경으로 보이면 안 된다.
        cfg = self._min_cfg()
        cfg["models"][0]["kv-pool"] = False
        form = _Form(cfg)
        self.assertEqual(form._check_dirty(), [])
        self.assertIs(form._gather()["models"][0]["kv-pool"], False)

    def test_adapter_roundtrips_path_and_json(self):
        # 0.12.0: adapter 경로와 JSON 객체/목록이 손실 없이 오가야 한다.
        cfg = self._min_cfg()
        cfg["models"][0]["adapter"] = {"file": "v.gguf", "scale": 0.8}
        form = _Form(cfg)
        self.assertEqual(form._check_dirty(), [])
        self.assertEqual(form._gather()["models"][0]["adapter"],
                         {"file": "v.gguf", "scale": 0.8})
        w = form.inputs[("models", 0, "adapter")]
        w.setText('["a.gguf", {"file": "b.gguf", "mode": "add"}]')
        self.assertEqual(form._gather()["models"][0]["adapter"],
                         ["a.gguf", {"file": "b.gguf", "mode": "add"}])
        w.setText("adapters/lora.safetensors")
        self.assertEqual(form._gather()["models"][0]["adapter"],
                         "adapters/lora.safetensors")
        w.setText("")
        self.assertNotIn("adapter", form._gather()["models"][0])

    def test_manage_adapters_dialog_updates_field_and_gathers(self):
        from basalt_gui import settings_form
        form = _Form(self._min_cfg())

        class _FakeDialog:
            def __init__(self, entries, path_to_text, start_dir, parent):
                pass

            def exec(self):
                return settings_form.QDialog.DialogCode.Accepted

            def result_entries(self):
                return [{"file": "adapters/a"},
                        {"file": "adapters/b", "scale": 0.5}]

        with mock.patch.object(settings_form, "AdapterListDialog", _FakeDialog):
            form._on_manage_adapters()
        w = form.inputs[("models", 0, "adapter")]
        self.assertEqual(
            form._gather()["models"][0]["adapter"],
            ["adapters/a", {"file": "adapters/b", "scale": 0.5}])
        self.assertTrue(w.property("changed") in ("true", True)
                        or form._check_dirty())

    def test_manage_adapters_rejects_broken_json_without_opening(self):
        from basalt_gui import settings_form
        form = _Form(self._min_cfg())
        form.inputs[("models", 0, "adapter")].setText("[broken")
        with mock.patch.object(settings_form.QMessageBox, "warning") as warn, \
                mock.patch.object(settings_form, "AdapterListDialog") as dlg:
            form._on_manage_adapters()
        warn.assert_called_once()
        dlg.assert_not_called()

    def test_adapter_path_to_text_relative_to_config_dir(self):
        # 파일·폴더 선택 버튼은 설정 파일 폴더 기준 상대경로로 넣는다.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            form = _Form(self._min_cfg())
            form.path = str(base / "basalt_config.json")
            target = base / "adapters" / "my-lora"
            target.mkdir(parents=True)
            self.assertEqual(form._adapter_path_to_text(str(target)),
                             "adapters/my-lora")
            outside = Path(tmp).parent / "other-lora"
            self.assertEqual(form._adapter_path_to_text(str(outside)),
                             str(outside))

    def test_kv_resident_roundtrips_host_auto_and_clears(self):
        # 0.12.0: host/auto 문자열과 숫자 셀 수를 모두 저장하고, 비우면 항목을 지운다.
        cfg = self._min_cfg()
        form = _Form(cfg)
        w = form.inputs[("models", 0, "kv-resident")]
        w.setText("host")
        self.assertEqual(form._gather()["models"][0]["kv-resident"], "host")
        w.setText("20480")
        self.assertEqual(form._gather()["models"][0]["kv-resident"], 20480)
        w.setText("")
        self.assertNotIn("kv-resident", form._gather()["models"][0])

    def test_recommend_button_change_is_saved(self):
        # 추천/프리셋 버튼으로 넣은 값은 위젯 신호가 없어도 사용자 변경으로 본다.
        form = _Form(self._min_cfg())
        f = next(f for f in FIELDS if f.path == ("models", 0, "max-running"))
        form._set_widget(form.inputs[f.path], f, 1)
        self.assertTrue(any("max-running" in d for d in form._check_dirty()))
        self.assertEqual(form._gather()["models"][0]["max-running"], 1)

    def test_engine_default_preset_restores_values_and_removes_auto_keys(self):
        cfg = {
            "models": [{
                "model": "models/test.basalt",
                "adapter": {"file": "adapters/a.gguf", "scale": 0.8},
                "kv": "nvfp4",
                "max-context": 212992,
                "kv-pool": "full",
                "temperature": 0.7,
                "vision": "dynamic",
                "grammar": False,
            }],
            "engine": {
                "ram-reserve-mib": 4096,
                "stall-seconds": 300,
                "pool-workers": 8,
                "prefill-cpu-share": 0.5,
                "ple-io": "ram",
                "mmap-experts": True,
                "vram-reserve-mib": 700,
            },
            "server": {"host": "0.0.0.0", "port": 9000, "queue-timeout": 30.0},
        }
        form = _Form(cfg)
        form._apply_preset("engine")
        gathered = form._gather()
        model = gathered["models"][0]
        self.assertEqual(model["model"], "models/test.basalt")
        # 엔진이 직접 고르는 항목은 키를 지운다.
        for key in ("adapter", "kv-pool", "temperature"):
            self.assertNotIn(key, model)
        self.assertNotIn("vram-reserve-mib", gathered["engine"])
        # 명시적 기본값으로 되돌린다.
        self.assertEqual(model["kv"], "fp16")
        self.assertEqual(model["max-context"], 8192)
        self.assertEqual(model["vision"], "off")
        self.assertIs(model["grammar"], True)
        self.assertEqual(gathered["engine"]["ram-reserve-mib"], 2048)
        self.assertEqual(gathered["engine"]["stall-seconds"], 60)
        self.assertEqual(gathered["engine"]["prefill-cpu-share"], 0.6)
        self.assertEqual(gathered["engine"]["ple-io"], "direct")
        self.assertIs(gathered["engine"]["mmap-experts"], False)
        self.assertEqual(gathered["server"]["host"], "127.0.0.1")
        self.assertEqual(gathered["server"]["port"], 8080)
        self.assertEqual(gathered["server"]["queue-timeout"], 0.0)
        # 원래 파일에 없던 키는 기본값이어도 새로 넣지 않는다.
        for key in ("pool-affinity", "no-prompt-split", "checkpoint-pool-mib"):
            self.assertNotIn(key, gathered["engine"])
        for key in ("max-queue", "log-colors", "open"):
            self.assertNotIn(key, gathered["server"])
        dirty = form._check_dirty()
        self.assertTrue(any("adapter" in d and "지움" in d for d in dirty), dirty)

    def test_engine_default_preset_then_user_edit_is_saved(self):
        cfg = self._min_cfg()
        cfg["models"][0]["adapter"] = "adapters/a.gguf"
        cfg["engine"]["pool-workers"] = 4
        form = _Form(cfg)
        form._apply_preset("engine")
        self.assertNotIn("pool-workers", form._gather()["engine"])
        # 프리셋 뒤 사용자가 다시 고치면 그 항목은 기본값으로 지우지 않고 저장한다.
        form.inputs[("models", 0, "adapter")].setText("adapters/b.gguf")
        form.inputs[("engine", "pool-workers")].setValue(2)
        gathered = form._gather()
        self.assertEqual(gathered["models"][0]["adapter"], "adapters/b.gguf")
        self.assertEqual(gathered["engine"]["pool-workers"], 2)
        # 손대지 않은 다른 항목은 여전히 파일에 없던 키를 새로 넣지 않는다.
        self.assertNotIn("mmap-experts", gathered["engine"])


@unittest.skipUnless(view is not None, "PySide6 없음")
class SavedStateTest(unittest.TestCase):
    def test_saved_clears_clamped_marks(self):
        # 범위 밖이라 자동 조정된 항목은 저장 후 다음 저장 때 다시 변경으로 뜨면 안 된다.
        stub = mock.MagicMock()
        stub._close_after_save = False
        stub._pending_after_save = None
        stub.clamped = {("server", "queue-timeout"): 999999}
        view.MainWindow._on_saved(stub, ("", {"models": [{}]}, []))
        self.assertEqual(stub.clamped, {})

    def test_non_numeric_seed_is_blocked_before_save(self):
        # 정수가 아닌 seed를 저장하면 다음 로드에서 GUI가 파일을 못 연다.
        stub = mock.MagicMock()
        stub._busy_ui = False
        stub.load_ok = True
        stub._pending_after_save = "start"
        stub._gather.return_value = {
            "models": [{"model": "m.basalt", "seed": "random"}],
            "engine": {}, "server": {}}
        with mock.patch.object(view.QMessageBox, "warning") as warning:
            view.MainWindow._on_save(stub)
        warning.assert_called_once()
        stub.ctrl.save.assert_not_called()
        self.assertIsNone(stub._pending_after_save)

    def test_signed_seed_parses_as_int(self):
        from basalt_gui.view import _optional_int_value
        self.assertEqual(_optional_int_value("-5"), -5)
        self.assertEqual(_optional_int_value("+7"), 7)
        self.assertEqual(_optional_int_value("random"), "random")


if __name__ == "__main__":
    unittest.main()
