"""config_io 단위 테스트 (Qt 무의존).

실행 방법(프로젝트 루트에서):
    python -m pytest tests/ -q
    python -m unittest discover -s tests -v   (둘 중 아무거나)
"""
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from basalt_gui import config_io


def _healthy_cfg(model="models/test.basalt"):
    return {
        "models": [{
            "model": model,
            "kv": "f16",
            "spec": 8,
            "vision": "dynamic",
            "max-context": 16384,
        }],
        "engine": {"resident-budget-gib": 1},
        "server": {"host": "127.0.0.1", "port": 8080},
    }


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write_json(self, name, obj, encoding="utf-8"):
        p = self.dir / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding=encoding)
        return p


class LoadTest(TempDirCase):
    def test_bom_file_loads_and_reports_bom(self):
        p = self.write_json("c.json", _healthy_cfg(), encoding="utf-8-sig")
        cfg, had_bom = config_io.load(p)
        self.assertTrue(had_bom)
        self.assertEqual(cfg["server"]["port"], 8080)

    def test_no_bom(self):
        _cfg, had_bom = config_io.load(self.write_json("c.json", _healthy_cfg()))
        self.assertFalse(had_bom)

    def test_missing_file_raises(self):
        with self.assertRaises(config_io.ConfigError):
            config_io.load(self.dir / "없음.json")

    def test_invalid_json_raises(self):
        p = self.dir / "c.json"
        p.write_text("{ 깨진 json", encoding="utf-8")
        with self.assertRaises(config_io.ConfigError):
            config_io.load(p)

    def test_top_level_not_object_raises(self):
        with self.assertRaises(config_io.ConfigError):
            config_io.load(self.write_json("c.json", [1, 2]))

    def test_empty_models_raises(self):
        bad = _healthy_cfg()
        bad["models"] = []
        with self.assertRaises(config_io.ConfigError):
            config_io.load(self.write_json("c.json", bad))

    def test_missing_engine_server_become_empty_dicts(self):
        cfg = _healthy_cfg()
        del cfg["engine"], cfg["server"]
        loaded, _ = config_io.load(self.write_json("c.json", cfg))
        self.assertEqual(loaded["engine"], {})
        self.assertEqual(loaded["server"], {})

    def test_numeric_strings_coerced(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["max-context"] = "122880"
        cfg["models"][0]["temperature"] = "0.7"
        cfg["engine"]["prefill-cpu-share"] = 1
        loaded, _ = config_io.load(self.write_json("c.json", cfg))
        self.assertEqual(loaded["models"][0]["max-context"], 122880)
        self.assertIsInstance(loaded["models"][0]["max-context"], int)
        self.assertEqual(loaded["models"][0]["temperature"], 0.7)
        self.assertEqual(loaded["engine"]["prefill-cpu-share"], 1.0)
        self.assertIsInstance(loaded["engine"]["prefill-cpu-share"], float)

    def test_non_numeric_string_raises(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["max-context"] = "12k"
        with self.assertRaises(config_io.ConfigError):
            config_io.load(self.write_json("c.json", cfg))

    def test_bool_for_int_raises(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["max-context"] = True
        with self.assertRaises(config_io.ConfigError):
            config_io.load(self.write_json("c.json", cfg))


class SaveRestoreTest(TempDirCase):
    def test_save_backs_up_previous_and_writes_without_bom(self):
        p = self.write_json("c.json", _healthy_cfg())
        new = _healthy_cfg()
        new["server"]["port"] = 9090
        backup = config_io.save(p, new)
        self.assertTrue(Path(backup).is_file())
        old, _ = config_io.load(backup)
        self.assertEqual(old["server"]["port"], 8080)
        raw = p.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        loaded, had_bom = config_io.load(p)
        self.assertEqual(loaded["server"]["port"], 9090)
        self.assertFalse(had_bom)

    def test_backups_newest_first(self):
        p = self.dir / "c.json"
        p.write_text("{}", encoding="utf-8")
        old = p.with_name("c.json.bak-20260101-000000-000")
        new = p.with_name("c.json.bak-20260102-000000-000")
        old.write_text("{}", encoding="utf-8")
        new.write_text("{}", encoding="utf-8")
        os.utime(old, (1_000_000, 1_000_000))
        os.utime(new, (2_000_000, 2_000_000))
        # 폴더가 아닌 것은 제외된다
        (self.dir / "c.json.bak-dir").mkdir()
        result = config_io.backups(p)
        self.assertEqual(result, [new, old])

    def test_save_new_file_returns_empty_backup(self):
        p = self.dir / "새파일.json"
        backup = config_io.save(p, _healthy_cfg())
        self.assertEqual(backup, "")
        self.assertTrue(p.is_file())
        self.assertEqual(config_io.backups(p), [])

    def test_save_prunes_old_backups(self):
        p = self.write_json("c.json", _healthy_cfg())
        created = []
        for i in range(config_io.BACKUP_KEEP_LIMIT + 5):
            b = p.with_name(f"c.json.bak-old{i:02d}")
            b.write_text("{}", encoding="utf-8")
            os.utime(b, (1_000_000 + i, 1_000_000 + i))
            created.append(b)
        new_backup = config_io.save(p, _healthy_cfg())
        remaining = config_io.backups(p)
        # 최근 BACKUP_KEEP_LIMIT개까지만 남고 가장 오래된 백업은 지워진다(최신이 0번).
        self.assertEqual(len(remaining), config_io.BACKUP_KEEP_LIMIT)
        self.assertEqual(remaining[0], Path(new_backup))
        self.assertNotIn(created[0], remaining)
        # 파일명에 날짜(YYYYMMDD)가 들어 있다
        self.assertTrue(Path(new_backup).name.split(".bak-")[1][:8].isdigit())

    def test_restore_overwrites_and_backs_up_current(self):
        p = self.write_json("c.json", _healthy_cfg())
        backup_cfg = _healthy_cfg()
        backup_cfg["server"]["port"] = 7070
        backup_path = self.write_json("c.json.bak-x", backup_cfg)
        restored = config_io.restore(p, backup_path)
        self.assertEqual(restored["server"]["port"], 7070)
        loaded, _ = config_io.load(p)
        self.assertEqual(loaded["server"]["port"], 7070)
        # 덮어쓰기 전 현재 내용(8080)이 자동 백업으로 남아야 한다
        ports = []
        for b in config_io.backups(p):
            cfg_b, _ = config_io.load(b)
            ports.append(cfg_b["server"]["port"])
        self.assertIn(8080, ports)

    def test_restore_keeps_existing_backups(self):
        p = self.write_json("c.json", _healthy_cfg())
        old_backups = []
        for i in range(3):
            b = self.write_json(f"c.json.bak-2026010{i + 1}-000000-000",
                                _healthy_cfg())
            old_backups.append(b)
        before = set(config_io.backups(p))
        config_io.restore(p, old_backups[0])
        after = set(config_io.backups(p))
        # 복원에 쓴 백업을 포함해 기존 백업이 모두 남는다(여러 번 되돌리기 가능).
        self.assertTrue(before <= after)
        self.assertEqual(len(after), len(before) + 1)  # 현재 내용 자동 백업 1개 추가


class FindBasaltRootTest(TempDirCase):
    def _marked_root(self, name="root"):
        root = self.dir / name
        (root / "bin").mkdir(parents=True)
        (root / "bin" / "basalt.exe").write_bytes(b"x")
        return root

    def test_marker_bin_basalt_exe(self):
        self.assertTrue(config_io._is_basalt_root(self._marked_root()))
        self.assertFalse(config_io._is_basalt_root(self.dir / "empty"))

    def test_env_var_wins(self):
        custom = self.dir / "어디든"
        with mock.patch.dict(os.environ, {"BASALT_ROOT": str(custom)}):
            found = config_io._find_basalt_root(candidates=[])
        self.assertEqual(found, custom)

    def test_find_by_marker_among_candidates(self):
        marked = self._marked_root()
        with mock.patch.dict(os.environ):
            os.environ.pop("BASALT_ROOT", None)
            found = config_io._find_basalt_root(
                candidates=[self.dir / "empty", marked])
        self.assertEqual(found, marked)

    def test_which_fallback(self):
        marked = self._marked_root()
        with mock.patch.dict(os.environ):
            os.environ.pop("BASALT_ROOT", None)
            with mock.patch("shutil.which", return_value=str(marked / "bin" / "basalt.exe")):
                found = config_io._find_basalt_root(candidates=[self.dir / "empty"])
        self.assertEqual(found, marked)

    def test_fallback_when_not_found(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("BASALT_ROOT", None)
            with mock.patch("shutil.which", return_value=None):
                found = config_io._find_basalt_root(candidates=[self.dir / "empty"])
        self.assertEqual(found, Path("C:/basalt"))


class ValidateTest(TempDirCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(config_io, "BASALT_ROOT", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        (self.dir / "models").mkdir()
        (self.dir / "models" / "test.basalt").write_bytes(b"x")

    def test_healthy_cfg_has_no_warnings(self):
        self.assertEqual(config_io.validate(_healthy_cfg()), [])

    def test_missing_models_prefixed_file_warns(self):
        warnings = config_io.validate(_healthy_cfg("models/missing.basalt"))
        self.assertTrue(any("모델 파일을 찾을 수 없습니다" in w for w in warnings), warnings)

    def test_missing_plain_relative_file_warns(self):
        warnings = config_io.validate(_healthy_cfg("missing.basalt"))
        self.assertTrue(any("모델 파일을 찾을 수 없습니다" in w for w in warnings), warnings)

    def test_absolute_existing_file_ok_missing_warns(self):
        ok_path = self.dir / "elsewhere.basalt"
        ok_path.write_bytes(b"x")
        self.assertEqual(config_io.validate(_healthy_cfg(str(ok_path))), [])
        warnings = config_io.validate(_healthy_cfg(str(self.dir / "nope.basalt")))
        self.assertTrue(any("모델 파일을 찾을 수 없습니다" in w for w in warnings), warnings)

    def test_external_host_warns(self):
        cfg = _healthy_cfg()
        cfg["server"]["host"] = "0.0.0.0"
        warnings = config_io.validate(cfg)
        self.assertTrue(any("외부에서 접근될 수 있어" in w for w in warnings), warnings)

    def test_spec_zero_vision_off_small_ctx_zero_budget_warn(self):
        cfg = _healthy_cfg()
        cfg["models"][0].update({"spec": 0, "vision": "off", "max-context": 4096})
        cfg["engine"]["resident-budget-gib"] = 0
        warnings = config_io.validate(cfg)
        joined = "\n".join(warnings)
        self.assertIn("spec=0", joined)
        self.assertIn("vision=off", joined)
        self.assertIn("8192", joined)
        self.assertIn("resident-budget-gib가 0", joined)

    def test_non_dict_and_broken_structure_do_not_raise(self):
        self.assertEqual(len(config_io.validate("문자열")), 1)
        warnings = config_io.validate({"models": [], "engine": "x", "server": 3})
        self.assertTrue(warnings)

    def test_q4_0_kv_warns_removed_in_0_8(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["kv"] = "q4_0"
        warnings = config_io.validate(cfg)
        self.assertTrue(any("q4_0" in w and "nvfp4" in w for w in warnings), warnings)

    def test_kv_pool_values_warn(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["kv-pool"] = False
        self.assertTrue(any("kv-pool=false" in w for w in config_io.validate(cfg)))
        cfg["models"][0]["kv-pool"] = "full"
        self.assertTrue(any("kv-pool=full" in w for w in config_io.validate(cfg)))
        cfg["models"][0]["kv-pool"] = "32k"
        self.assertTrue(any("토큰 수" in w for w in config_io.validate(cfg)))
        cfg["models"][0]["kv-pool"] = "아무거나"
        self.assertTrue(any("kv-pool 값이 잘못" in w for w in config_io.validate(cfg)))
        cfg["models"][0]["kv-pool"] = True
        self.assertFalse(any("kv-pool" in w for w in config_io.validate(cfg)))

    def test_kv_disk_requires_int8_and_resident(self):
        # 0.11.0: kv-disk는 kv=int8 + kv-resident 20480 이상이 조건이다.
        cfg = _healthy_cfg()
        cfg["models"][0]["kv-disk"] = "data/kv-disk"
        warnings = config_io.validate(cfg)
        self.assertTrue(any("kv=int8" in w for w in warnings), warnings)
        self.assertTrue(any("20480" in w for w in warnings), warnings)
        cfg["models"][0]["kv"] = "int8"
        cfg["models"][0]["kv-resident"] = 20480
        warnings = config_io.validate(cfg)
        self.assertFalse(any("kv-disk" in w for w in warnings), warnings)

    def test_kv_resident_minimum_warns(self):
        # 0.11.0: kv-resident는 최소 20480(엔진 도움말 기준)이다.
        cfg = _healthy_cfg()
        cfg["models"][0]["kv-resident"] = 1024
        warnings = config_io.validate(cfg)
        self.assertTrue(any("최소 20480" in w for w in warnings), warnings)
        cfg["models"][0]["kv-resident"] = 20480
        self.assertFalse(any("kv-resident" in w for w in config_io.validate(cfg)))

    def test_kv_resident_accepts_host_and_auto(self):
        # 0.12.0: host/auto는 정상 값이라 최소 셀 수 경고를 내지 않고 로드도 막지 않는다.
        for value in ("host", "auto"):
            cfg = _healthy_cfg()
            cfg["models"][0]["kv-resident"] = value
            cfg["models"][0]["kv"] = "int8"
            warnings = config_io.validate(cfg)
            self.assertFalse(any("kv-resident" in w for w in warnings), warnings)
            loaded, _had_bom = config_io.load(self.write_json(f"kv-{value}.json", cfg))
            self.assertEqual(loaded["models"][0]["kv-resident"], value)
        cfg = _healthy_cfg()
        cfg["models"][0]["kv-resident"] = "아무거나"
        self.assertTrue(any("kv-resident 값이 잘못" in w
                            for w in config_io.validate(cfg)))

    def test_kv_disk_accepts_fp16(self):
        # 0.12.0: kv-disk는 int8과 fp16을 모두 지원한다.
        cfg = _healthy_cfg()
        cfg["models"][0].update({"kv": "fp16", "kv-disk": "data/kv", "kv-resident": 20480})
        self.assertFalse(any("kv-disk" in w for w in config_io.validate(cfg)))
        cfg["models"][0]["kv"] = "nvfp4"
        self.assertTrue(any("kv=int8 또는 fp16" in w
                            for w in config_io.validate(cfg)))

    def test_adapter_value_validation(self):
        # 0.12.0: adapter는 경로·객체·목록을 받고 잘못된 형식을 안내한다.
        cfg = _healthy_cfg()
        for good in ("adapters/lora.safetensors",
                     {"file": "v.gguf", "scale": 0.8, "layers": [12, 29],
                      "mode": "project", "decode-only": True},
                     ["a.gguf", {"file": "b.gguf"}]):
            cfg["models"][0]["adapter"] = good
            self.assertFalse(any("adapter" in w for w in config_io.validate(cfg)), good)
        for bad in ("", {"scale": 1}, {"file": "a", "scale": 0},
                    {"file": "a", "mode": "other"}, {"file": "a", "layers": [1]},
                    [], 5):
            cfg["models"][0]["adapter"] = bad
            self.assertTrue(any("adapter" in w for w in config_io.validate(cfg)), bad)

    def test_tensor_mode_needs_two_cards_and_supported_models(self):
        # 0.11.0: tensor는 두 카드 + Qwen4-35B-A3B·Mistral 5 Nano 한정이다.
        cfg = _healthy_cfg()
        cfg["models"][0]["gpu"] = "0"
        cfg["models"][0]["gpu-mode"] = "tensor"
        warnings = config_io.validate(cfg)
        self.assertTrue(any("카드 두 장이 필요합니다" in w for w in warnings), warnings)
        self.assertTrue(any("Qwen4-35B-A3B·Mistral 5 Nano만 지원" in w for w in warnings), warnings)

    def test_listen_fd_windows_warns(self):
        # 0.11.0: listen-fd는 Linux 전용이다.
        cfg = _healthy_cfg()
        cfg["server"]["listen-fd"] = 3
        with mock.patch.object(config_io.platform, "system", return_value="Windows"):
            warnings = config_io.validate(cfg)
        self.assertTrue(any("listen-fd는 Linux 전용" in w for w in warnings), warnings)
        with mock.patch.object(config_io.platform, "system", return_value="Linux"):
            warnings = config_io.validate(cfg)
        self.assertFalse(any("listen-fd" in w for w in warnings), warnings)

    def test_later_pack_part_warns(self):
        (self.dir / "models" / "pack-02.basalt").write_bytes(b"x")
        warnings = config_io.validate(_healthy_cfg("models/pack-02.basalt"))
        self.assertTrue(any("1번 파트" in w for w in warnings), warnings)
        (self.dir / "models" / "pack-01.basalt").write_bytes(b"x")
        warnings = config_io.validate(_healthy_cfg("models/pack-01.basalt"))
        self.assertFalse(any("1번 파트" in w for w in warnings), warnings)

    def test_web_split_and_queue_warnings(self):
        cfg = _healthy_cfg()
        cfg["server"]["web-host"] = "127.0.0.1"
        self.assertTrue(any("web-host만 있고" in w for w in config_io.validate(cfg)))
        cfg["server"].pop("web-host")
        cfg["server"]["web-port"] = 8080
        self.assertTrue(any("port와 같습니다" in w for w in config_io.validate(cfg)))
        cfg["server"]["web-port"] = 8090
        cfg["server"]["max-loaded-models"] = 2
        self.assertTrue(any("모델이 1개뿐" in w for w in config_io.validate(cfg)))
        cfg["server"]["max-loaded-models"] = 0
        self.assertTrue(any("1 이상" in w for w in config_io.validate(cfg)))
        cfg["server"]["max-queue"] = -1
        self.assertTrue(any("max-queue는 0 이상" in w for w in config_io.validate(cfg)))

    def test_four_bit_kv_warns_about_kv_resident(self):
        # 4-bit KV는 kv-resident와 병행할 수 없다는 경고가 나와야 한다.
        cfg = _healthy_cfg()
        cfg["models"][0]["kv"] = "nvfp4"
        warnings = config_io.validate(cfg)
        self.assertTrue(any("KV 상주 셀" in w for w in warnings), warnings)

    def test_gpu_cards_without_mode_and_split_warn(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["gpu"] = "0,1"
        self.assertTrue(any("gpu-mode가 없습니다" in w for w in config_io.validate(cfg)))
        cfg["models"][0]["gpu-mode"] = "split"
        self.assertTrue(any("gpu-mode=split" in w for w in config_io.validate(cfg)))

    def test_vision_nonstandard_value_warns(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["vision"] = "cpu"
        self.assertTrue(any("vision=cpu" in w for w in config_io.validate(cfg)))
        cfg["models"][0]["vision"] = "dynamic"
        self.assertFalse(any("vision=" in w for w in config_io.validate(cfg)))

    def test_idle_sleep_is_linux_only(self):
        cfg = _healthy_cfg()
        cfg["models"][0]["idle-sleep"] = 30
        with mock.patch.object(config_io.platform, "system", return_value="Windows"):
            self.assertTrue(any("idle-sleep은 Linux 전용" in w
                                for w in config_io.validate(cfg)))
        with mock.patch.object(config_io.platform, "system", return_value="Linux"):
            self.assertFalse(any("idle-sleep" in w for w in config_io.validate(cfg)))

    def test_engine_number_warnings(self):
        cfg = _healthy_cfg()
        cfg["engine"]["conversation-idle-seconds"] = -5
        cfg["engine"]["peer-reserve-mib"] = [0, "x"]
        warnings = config_io.validate(cfg)
        self.assertTrue(any("conversation-idle-seconds는 0 이상" in w
                            for w in warnings), warnings)
        self.assertTrue(any("peer-reserve-mib 값이 잘못" in w for w in warnings), warnings)
        cfg["engine"]["peer-reserve-mib"] = [0, 1024]
        self.assertFalse(any("peer-reserve-mib" in w for w in config_io.validate(cfg)))

    def test_web_port_range_and_queue_timeout_parse(self):
        cfg = _healthy_cfg()
        cfg["server"]["web-port"] = 70000
        self.assertTrue(any("1~65535" in w for w in config_io.validate(cfg)))
        cfg["server"].pop("web-port")
        cfg["server"]["queue-timeout"] = "abc"
        self.assertTrue(any("queue-timeout 값이 잘못" in w
                            for w in config_io.validate(cfg)))

    def test_missing_host_and_zero_web_port_do_not_warn(self):
        # host 미지정은 엔진 기본(127.0.0.1), web-port 0은 '분리 안 함'이라 경고하지 않는다.
        cfg = _healthy_cfg()
        cfg["server"].pop("host", None)
        cfg["server"]["web-port"] = 0
        warnings = config_io.validate(cfg)
        self.assertFalse(any("서버 주소" in w for w in warnings), warnings)
        self.assertFalse(any("web-port" in w for w in warnings), warnings)
        cfg["server"]["host"] = ""
        self.assertFalse(any("서버 주소" in w for w in config_io.validate(cfg)))
        # 실제 외부 노출 주소는 여전히 경고한다.
        cfg["server"]["host"] = "0.0.0.0"
        self.assertTrue(any("서버 주소" in w for w in config_io.validate(cfg)))

    def test_new_server_numbers_coerced_on_load(self):
        cfg = _healthy_cfg()
        cfg["server"].update({
            "web-port": "8090", "max-loaded-models": "1",
            "max-queue": "10", "queue-timeout": "30",
        })
        loaded, _had_bom = config_io.load(self.write_json("c.json", cfg))
        self.assertEqual(loaded["server"]["web-port"], 8090)
        self.assertEqual(loaded["server"]["queue-timeout"], 30.0)
        self.assertIsInstance(loaded["server"]["queue-timeout"], float)


class PathHelpersTest(unittest.TestCase):
    def test_get_path_nested_and_missing(self):
        cfg = {"models": [{"model": "m.basalt"}], "server": {"port": 8080}}
        self.assertEqual(config_io.get_path(cfg, ("models", 0, "model")), "m.basalt")
        self.assertIsNone(config_io.get_path(cfg, ("models", 1, "model")))
        self.assertIsNone(config_io.get_path(cfg, ("server", "host")))

    def test_has_path(self):
        cfg = {"models": [{"model": None}]}
        self.assertTrue(config_io.has_path(cfg, ("models", 0, "model")))
        self.assertFalse(config_io.has_path(cfg, ("models", 0, "kv")))
        self.assertFalse(config_io.has_path(cfg, ("models", 5, "model")))

    def test_set_path_creates_structure(self):
        cfg = {}
        config_io.set_path(cfg, ("models", 0, "model"), "m.basalt")
        self.assertEqual(cfg, {"models": [{"model": "m.basalt"}]})
        config_io.set_path(cfg, ("server", "port"), 9090)
        self.assertEqual(cfg["server"]["port"], 9090)

    def test_diff_only_changed_watched(self):
        before = _healthy_cfg()
        after = _healthy_cfg()
        after["server"]["port"] = 9090
        lines = config_io.diff(before, after, [("server", "port"), ("models", 0, "model")])
        self.assertEqual(lines, ["server.port: 8080 → 9090"])


class ListFilesTest(TempDirCase):
    def test_list_models(self):
        models = self.dir / "models"
        models.mkdir()
        (models / "b.basalt").write_bytes(b"x")
        (models / "a.basalt").write_bytes(b"x")
        (models / "ignore.txt").write_bytes(b"x")
        (models / "dir.basalt").mkdir()
        self.assertEqual(config_io.list_models(self.dir),
                         ["models/a.basalt", "models/b.basalt"])

    def test_list_models_excludes_later_pack_parts(self):
        models = self.dir / "models"
        models.mkdir()
        for name in ("pack-01.basalt", "pack-02.basalt", "pack-03.basalt", "plain.basalt"):
            (models / name).write_bytes(b"x")
        self.assertEqual(config_io.list_models(self.dir),
                         ["models/pack-01.basalt", "models/plain.basalt"])

    def test_list_models_missing_dir(self):
        self.assertEqual(config_io.list_models(self.dir), [])

    def test_list_profiles(self):
        profiles = self.dir / "data" / "profiles"
        profiles.mkdir(parents=True)
        (profiles / "p1.prof").write_bytes(b"x")
        (profiles / "ignore.txt").write_bytes(b"x")
        self.assertEqual(config_io.list_profiles(self.dir), ["data/profiles/p1.prof"])


class _FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class HealthTest(unittest.TestCase):
    def _check(self, side_effect=None, response=None):
        def fake_urlopen(url, timeout=None):
            if side_effect is not None:
                raise side_effect
            return response
        with mock.patch.object(config_io, "urlopen", fake_urlopen):
            return config_io.health("127.0.0.1", 8080, timeout=0.1)

    def test_ok_and_non_200_status(self):
        self.assertEqual(self._check(response=_FakeResponse(200)), "ok")
        self.assertEqual(self._check(response=_FakeResponse(503)), "http-503")

    def test_http_error_code(self):
        err = HTTPError("http://x/health", 500, "err", {}, io.BytesIO(b""))
        self.assertEqual(self._check(side_effect=err), "http-500")

    def test_timeout_is_stalled(self):
        self.assertEqual(self._check(side_effect=socket.timeout("t")), "stalled")
        self.assertEqual(
            self._check(side_effect=URLError(socket.timeout("t"))), "stalled")

    def test_connection_refused_is_down(self):
        self.assertEqual(
            self._check(side_effect=URLError(ConnectionRefusedError("no"))), "down")


class HardwareDetectionTest(unittest.TestCase):
    def test_parse_gpu_query(self):
        self.assertEqual(
            config_io._parse_gpu_query("NVIDIA GeForce RTX 5060, 8188\n"),
            ("NVIDIA GeForce RTX 5060", 8188))
        self.assertEqual(config_io._parse_gpu_query(""), ("", None))

    def test_reference_hardware_requires_matching_parts(self):
        self.assertTrue(config_io._is_reference_hardware(
            "AMD Ryzen 5 9600X 6-Core Processor", 31.9,
            "NVIDIA GeForce RTX 5060", 8188))
        # 실제 레지스트리 이름처럼 X가 빠져도 기준 PC로 본다.
        self.assertTrue(config_io._is_reference_hardware(
            "AMD Ryzen 5 9600 6-Core Processor", 31.2,
            "NVIDIA GeForce RTX 5060", 8151))
        self.assertFalse(config_io._is_reference_hardware(
            "AMD Ryzen 5 9600 6-Core Processor", 31.2,
            "NVIDIA GeForce RTX 5060 Ti", 16303))
        self.assertFalse(config_io._is_reference_hardware(
            "AMD Ryzen 5 9600X 6-Core Processor", 15.9,
            "NVIDIA GeForce RTX 5060", 8188))
        self.assertFalse(config_io._is_reference_hardware(
            "Intel Core i7", 31.9, "NVIDIA GeForce RTX 4070", 12288))
        # 숫자만 비슷한 다른 벤더 CPU는 기준 PC로 보지 않는다.
        self.assertFalse(config_io._is_reference_hardware(
            "Intel Core i5-9600K Processor", 31.9,
            "NVIDIA GeForce RTX 5060", 8188))
        self.assertFalse(config_io._is_reference_hardware(
            "AMD Ryzen 5 8600G", 31.9, "NVIDIA GeForce RTX 5060", 8188))

    def test_detect_hardware_never_raises(self):
        # 감지는 실패해도 예외 없이 한 덩이 dict로 돌아와야 한다(추천만 보수적으로 제한).
        with mock.patch.object(config_io, "_detect_cpu_name",
                               side_effect=OSError("no cpu")):
            with mock.patch.object(config_io, "_detect_ram_gib",
                                   side_effect=OSError("no ram")):
                with mock.patch.object(config_io, "_detect_gpu",
                                       side_effect=OSError("no gpu")):
                    info = config_io.detect_hardware()
        self.assertIsInstance(info, dict)
        self.assertFalse(info["is_reference"])
        for key in ("cpu_name", "cpu_count", "ram_gib", "gpu_name", "vram_mib"):
            self.assertIn(key, info)

    def test_universal_recommendations_are_portable_subset(self):
        # 크기처럼 컴퓨터마다 달라지는 항목은 보편 추천에 넣지 않는다.
        self.assertNotIn(("engine", "resident-budget-gib"),
                         config_io.UNIVERSAL_RECOMMENDATIONS)
        self.assertNotIn(("engine", "pool-workers"),
                         config_io.UNIVERSAL_RECOMMENDATIONS)
        self.assertEqual(
            config_io.UNIVERSAL_RECOMMENDATIONS[("engine", "ram-reserve-mib")], 2048)


if __name__ == "__main__":
    unittest.main()
