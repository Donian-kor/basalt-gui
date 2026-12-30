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


class Fields011Test(unittest.TestCase):
    def test_new_0_11_fields_exist(self):
        paths = {f.path for f in fields.FIELDS}
        for path in (("models", 0, "kv-disk"), ("models", 0, "kv-resident"),
                     ("models", 0, "vision-cache-mib"),
                     ("engine", "conversation-cache-page-lock"),
                     ("engine", "conversation-cache-park-mode"),
                     ("server", "listen-fd")):
            self.assertIn(path, paths)

    def test_gpu_mode_has_tensor(self):
        # 0.11.0: tensor 모드가 Qwen4-35B-A3B·Mistral 5 Nano에서 허용됐다.
        f = next(f for f in fields.FIELDS if f.path == ("models", 0, "gpu-mode"))
        self.assertIn("tensor", f.opts)

    def test_spec_upper_bound_raised(self):
        # 0.11.0: Qwen4 반복 시리즈 32행, Muse Glimmer 64행까지 검증 가능.
        f = next(f for f in fields.FIELDS if f.path == ("models", 0, "spec"))
        self.assertGreaterEqual(f.hi, 32)


class Fields012Test(unittest.TestCase):
    def test_new_0_12_fields_exist(self):
        paths = {f.path for f in fields.FIELDS}
        for path in (("models", 0, "adapter"), ("models", 0, "terse"),
                     ("engine", "mmap-experts"),
                     ("engine", "pool-affinity"),
                     ("engine", "late-edit-checkpoint"),
                     ("server", "log-colors")):
            self.assertIn(path, paths)

    def test_adapter_is_right_after_model_file(self):
        # LoRA/제어 벡터는 모델 파일 바로 아래에 둔다.
        paths = [f.path for f in fields.FIELDS]
        self.assertEqual(paths.index(("models", 0, "adapter")),
                         paths.index(("models", 0, "model")) + 1)

    def test_kv_resident_accepts_text_values(self):
        # 0.12.0: kv-resident는 숫자 외에 host/auto 문자열도 받는다.
        f = next(f for f in fields.FIELDS if f.path == ("models", 0, "kv-resident"))
        self.assertEqual(f.kind, "line")

    def test_pool_affinity_options(self):
        f = next(f for f in fields.FIELDS if f.path == ("engine", "pool-affinity"))
        for opt in ("auto", "p-cores", "all"):
            self.assertIn(opt, f.opts)

    def test_log_colors_options(self):
        f = next(f for f in fields.FIELDS if f.path == ("server", "log-colors"))
        for opt in ("auto", "on", "off"):
            self.assertIn(opt, f.opts)


class SettingsTabsTest(unittest.TestCase):
    """설정 화면 재분류: 모든 항목이 목적별 탭에 한 번씩만 들어가야 한다."""

    def test_every_field_is_classified_once(self):
        mapped = [p for _, _, groups in fields.SETTINGS_TABS
                  for _, _, paths in groups for p in paths]
        all_fields = [f.path for f in fields.FIELDS]
        self.assertEqual(sorted(mapped), sorted(all_fields))
        self.assertEqual(len(mapped), len(set(mapped)))

    def test_basic_tab_is_first_and_has_core_fields(self):
        title, _hint, groups = fields.SETTINGS_TABS[0]
        self.assertEqual(title, "기본")
        paths = [p for _, _, ps in groups for p in ps]
        self.assertIn(("models", 0, "model"), paths)
        self.assertIn(("models", 0, "adapter"), paths)
        self.assertIn(("models", 0, "max-context"), paths)

    def test_every_tab_and_card_has_title_and_hint(self):
        titles = [tab[0] for tab in fields.SETTINGS_TABS]
        self.assertEqual(titles, ["기본", "메모리·속도", "답변 품질", "서버·고급"])
        for title, hint, groups in fields.SETTINGS_TABS:
            self.assertTrue(title.strip())
            self.assertTrue(hint.strip())
            for group_title, group_hint, paths in groups:
                self.assertTrue(group_title.strip())
                self.assertTrue(group_hint.strip())
                self.assertTrue(paths)


class SlotState09Test(unittest.TestCase):
    def test_preempted_is_translated(self):
        # 0.9.0 배치 스케줄러의 선점 상태가 영문 원문 대신 한글로 나와야 한다.
        self.assertEqual(status_panel.StatusPanelMixin._SLOT_STATE_KO.get("preempted"), "선점됨")


class ConnectionStatusTest(unittest.TestCase):
    """스트림 상태 라벨이 실제 수신 여부와 맞게 유지되는지 확인한다."""

    def _panel(self):
        from unittest import mock

        panel = mock.MagicMock()
        panel._status_host_port.return_value = ("127.0.0.1", 8080)
        panel.api_key_edit.text.return_value = ""
        return panel

    def test_start_streams_does_not_force_live_status(self):
        # 워커가 이미 살아 있어도(재연결 대기 중) '수신 중'으로 덮어쓰지 않는다.
        panel = self._panel()
        panel.ctrl.state_stream.return_value = False
        status_panel.StatusPanelMixin.start_streams(panel)
        panel._set_connection_status.assert_not_called()
        panel.ctrl.state_stream.assert_called_once_with("127.0.0.1", 8080, "")
        panel.ctrl.log_stream.assert_called_once_with("127.0.0.1", 8080, "")

    def test_unloaded_does_not_force_live_status(self):
        panel = self._panel()
        status_panel.StatusPanelMixin._on_unloaded(
            panel, {"code": 200, "body": "ok"})
        panel._set_connection_status.assert_not_called()

    def test_stream_ended_is_down(self):
        panel = self._panel()
        panel.conn_label = None
        status_panel.StatusPanelMixin._on_stream_status(panel, "연결 종료")
        panel._set_connection_status.assert_called_once_with(
            "연결: 연결 종료", "down")

    def test_stream_live_is_ok(self):
        panel = self._panel()
        panel.conn_label = None
        status_panel.StatusPanelMixin._on_stream_status(panel, "연결됨")
        panel._set_connection_status.assert_called_once_with(
            "연결: 연결됨", "ok")


if __name__ == "__main__":
    unittest.main()