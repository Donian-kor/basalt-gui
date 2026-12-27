"""bench.py(벤치마크 로직 레이어) 단위 테스트.

Qt 없이 순수 함수만 검증한다. 이력/로그는 APPDATA를 임시 폴더로 돌려 쓴다.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from basalt_gui import bench


# -- 표 붙여넣기용 출력 예시(엔진 출력과 같은 형태) ---------------------------
SAMPLE_OUTPUT = """\
basalt-bench: starting C:\\basalt\\bin\\basalt.exe (log: ...)
basalt-bench: loading 19.6 GiB
basalt-bench: engine ready in 13 s
  run 1 conv    90.2 tok/s, 948 tokens
  run 1 struct  236.0 tok/s, 7230 tokens
  run 1 prose   77.3 tok/s, 1200 tokens
basalt-bench  build fc721dec25  power limit 145 W

| test      |  t/s | accept % | draft len |
| --------- | ---: | -------: | --------: |
| pp16384   | 7260 |        - |         - |
| pp65536   | 7330 |        - |         - |
| tg conv   |   90 |     68.0 |      2.29 |
| tg struct |  236 |     94.1 |      6.76 |
| tg prose  |   77 |     62.8 |      1.46 |

hardware (measured before the engine starts)
  CPU   AMD Ryzen 5 9600, 6 cores
community-1: prefill 16K 6957.0 t/s (2.4 s), prefill 64K 7330.2 t/s (9.1 s),
decode 165.5 t/s (9378 tokens in 56.7 s), each measured cold
"""

SAMPLE_COMMUNITY = SAMPLE_OUTPUT + """
COMMUNITY ROW:
{
  "submitter": "Donian-kor",
  "decode_tps": 165.5,
  "prefill_16k_tps": 6957.0
}
basalt-bench: review the file
"""


@pytest.fixture
def tmp_appdata(tmp_path, monkeypatch):
    """이력/로그가 임시 폴더에 쌓이도록 APPDATA를 돌려준다."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def _entry(model: str, tps: float, ts: str) -> dict:
    return {"ts": ts, "model": model, "rows": [{"label": "decode conv", "tps": tps}],
            "community": False, "submitter": "", "summary": "", "log_path": ""}


# -- build_command -----------------------------------------------------------
def test_build_command_basic(tmp_path):
    pack = tmp_path / "m.basalt"
    pack.write_bytes(b"x")
    cmd = bench.build_command(str(pack), False, "")
    assert cmd[0].endswith("basalt-bench") or cmd[0].endswith("basalt-bench.exe")
    assert "--model" in cmd
    assert str(pack) in cmd
    assert "--community" not in cmd


def test_build_command_relative_model_resolves_from_basalt_root(tmp_path, monkeypatch):
    # 설정의 모델 경로는 BASALT_ROOT 기준 상대경로라, 현재 작업 폴더와 무관하게 찾아야 한다.
    monkeypatch.setattr(bench.config_io, "BASALT_ROOT", tmp_path)
    pack = tmp_path / "models" / "m.basalt"
    pack.parent.mkdir()
    pack.write_bytes(b"x")
    cmd = bench.build_command("models/m.basalt", False, "")
    assert "--model" in cmd
    assert str(pack) in cmd


def test_build_command_community_needs_submitter():
    with pytest.raises(ValueError):
        bench.build_command("C:/m.basalt", True, "   ")
    with pytest.raises(ValueError):  # 공백 불가
        bench.build_command("C:/m.basalt", True, "Don ian")
    with pytest.raises(ValueError):  # 40자 초과
        bench.build_command("C:/m.basalt", True, "x" * 41)


def test_build_command_missing_model():
    with pytest.raises(ValueError):
        bench.build_command("", False, "")
    with pytest.raises(ValueError):
        bench.build_command("C:/없는파일.basalt", False, "")


def test_build_command_community(tmp_path):
    pack = tmp_path / "a.basalt"
    pack.write_bytes(b"x")
    cmd = bench.build_command(str(pack), True, "Donian-kor", "C:/docs/community")
    assert "--community" in cmd
    assert "--submitter" in cmd and "Donian-kor" in cmd
    assert "--community-dir" in cmd and "C:/docs/community" in cmd


def test_build_command_config(tmp_path):
    cfg = tmp_path / "basalt_config.json"
    cfg.write_text("{}", encoding="utf-8")
    cmd = bench.build_command("", False, "", use_config=str(cfg))
    assert "--config" in cmd and str(cfg) in cmd
    assert "--model" not in cmd
    # 0.9.0: --config는 커뮤니티 모드와 함께 쓸 수 없다.
    with pytest.raises(ValueError):
        bench.build_command("", True, "Donian-kor", use_config=str(cfg))
    with pytest.raises(ValueError):
        bench.build_command("", False, "", use_config=str(tmp_path / "nope.json"))


def test_build_command_decode_timing(tmp_path):
    pack = tmp_path / "m.basalt"
    pack.write_bytes(b"x")
    cmd = bench.build_command(str(pack), False, "", decode_timing=True)
    assert "--decode-timing" in cmd
    assert "--decode-timing" not in bench.build_command(str(pack), False, "")


def test_build_command_quality(tmp_path):
    pack = tmp_path / "m.basalt"
    pack.write_bytes(b"x")
    ref = tmp_path / "ref_qwen4_35b_assistant.safetensors"
    ref.write_bytes(b"x")
    cmd = bench.build_command(str(pack), False, "", quality_ref=str(ref))
    assert "--quality" in cmd and str(ref) in cmd
    assert "--smoke" not in cmd
    # smoke는 품질 테스트의 빠른 확인 구간을 붙인다.
    cmd = bench.build_command(str(pack), False, "", quality_ref=str(ref),
                              quality_smoke=True)
    assert "--smoke" in cmd
    # reference 파일이 없으면 실행 전에 거부한다.
    with pytest.raises(ValueError):
        bench.build_command(str(pack), False, "",
                            quality_ref=str(tmp_path / "nope.safetensors"))
    # smoke만 켜는 것은 의미가 없다.
    with pytest.raises(ValueError):
        bench.build_command(str(pack), False, "", quality_smoke=True)
    # 커뮤니티 제출 모드에서는 --quality를 함께 쓸 수 없다.
    with pytest.raises(ValueError):
        bench.build_command(str(pack), True, "Donian-kor", quality_ref=str(ref))


def test_parse_quality_output():
    text = """\
basalt-bench: starting ...
KLD mean 0.012345 +/- 0.000678  (naive +/- 0.000123)
same top-1 95.00 +/- 0.12%   mean dp 1.23 +/- 0.04%   RMS dp 2.34 +/- 0.05%
PPL 3.1234 +/- 0.0100   base PPL 3.1000 +/- 0.0100   ln(PPL/base) 0.007530 +/- 0.003200   ratio 1.007558 +/- 0.003200
"""
    parsed = bench.parse_output(text)
    q = parsed["quality"]
    assert q["kld"] == pytest.approx(0.012345)
    assert q["kld_err"] == pytest.approx(0.000678)
    assert q["top1"] == pytest.approx(95.0)
    assert q["ppl"] == pytest.approx(3.1234)
    assert q["ppl_base"] == pytest.approx(3.1)
    assert q["ppl_ratio"] == pytest.approx(1.007558)
    summary = bench.quality_summary(q)
    assert "KLD 0.0123" in summary
    assert "top-1 95.00%" in summary
    assert "PPL 비율 1.0076" in summary
    # 품질 결과가 없는 출력은 빈 dict다.
    assert bench.parse_output(SAMPLE_OUTPUT)["quality"] == {}


def test_quality_rows_for_result_table():
    text = """\
KLD mean 0.134503 +/- 0.027771  (naive +/- 0.004468)
same top-1 91.30 +/- 1.33%   mean dp -3.97 +/- 0.71%   RMS dp 15.86 +/- 1.44%
PPL 1.3114 +/- 0.0561   base PPL 1.1614 +/- 0.0265   ln(PPL/base) 0.121458 +/- 0.024703   ratio 1.129142 +/- 0.027930
"""
    quality = bench.parse_output(text)["quality"]
    rows = bench.quality_rows(quality)
    assert [r["label"] for r in rows] == [
        "품질 · KLD (평균)", "품질 · top-1 일치율", "품질 · PPL 비율"]
    assert rows[0]["value"] == "0.1345 ± 0.0278"
    assert rows[1]["value"] == "91.30% ± 1.33%"
    assert rows[2]["value"] == "1.1291"
    assert all(r["help"] for r in rows)
    assert bench.quality_rows({}) == []


# -- 출력 파싱 ---------------------------------------------------------------
def test_parse_rows_and_meta():
    parsed = bench.parse_output(SAMPLE_OUTPUT)
    labels = [r["label"] for r in parsed["rows"]]
    assert labels == ["프롬프트 읽기 · 16K", "프롬프트 읽기 · 64K", "생성 · 대화",
                      "생성 · 구조화 출력", "생성 · 일반 서술"]
    conv = parsed["rows"][2]
    assert conv["tps"] == 90.0
    assert conv["accept"] == 68.0
    assert conv["draft"] == 2.29
    assert conv["help"]  # 행 툴팁 설명도 함께 파싱된다
    # 수락율/드래프트가 없는 prefill 행은 None으로 남는다.
    assert parsed["rows"][0]["accept"] is None
    assert parsed["version"] == "fc721dec25"
    assert parsed["power"] == "145W"
    assert parsed["summary"].startswith("community-1:")
    assert parsed["row_file"] == ""


def test_legacy_labels_shown_in_korean():
    # 예전 이력에는 영문 라벨만 저장돼 있다 - 표시할 때 한글로 바뀌어야 한다.
    legacy = {"label": "decode conv", "tps": 90.0}
    assert bench.row_display_name(legacy) == "생성 · 대화"
    assert bench.row_help(legacy)  # 설명도 원본 이름으로 찾는다
    assert bench.row_display_name({"name": "pp16384", "label": "프롬프트 읽기 · 16K"}) == "프롬프트 읽기 · 16K"


def test_parse_rows_skips_bad_number_only():
    text = """\
| tg conv   |   90 |     68.0 |      2.29 |
| tg bad    |  100 |    1.2.3 |       2.0 |
| tg struct |  236 |     94.1 |      6.76 |
"""
    rows = bench.parse_rows(text)
    assert [r["name"] for r in rows] == ["tg conv", "tg struct"]


def test_parse_output_empty():
    parsed = bench.parse_output("")
    assert parsed["rows"] == []
    assert parsed["version"] == ""


def test_parse_community_row():
    row = bench.parse_community_row(SAMPLE_COMMUNITY)
    assert row is not None
    assert row["submitter"] == "Donian-kor"
    assert row["decode_tps"] == 165.5


def test_parse_community_row_absent():
    assert bench.parse_community_row(SAMPLE_OUTPUT) is None


def test_parse_community_row_broken():
    text = "COMMUNITY ROW:\n{\n  \"a\": \n}\n"
    assert bench.parse_community_row(text) is None


# -- 이력/로그 ---------------------------------------------------------------
def test_history_limit_and_order(tmp_appdata):
    for i in range(25):
        bench.append_history(_entry("m.basalt", float(100 + i), f"2026-12-13T10:{i:02d}:00"))
    history = bench.load_history()
    assert len(history) == bench.HISTORY_LIMIT
    # 최신이 먼저(0번).
    assert history[0]["ts"] == "2026-12-13T10:24:00"


def test_history_survives_reload(tmp_appdata):
    bench.append_history(_entry("m.basalt", 165.5, "2026-12-13T10:00:00"))
    data = json.loads(bench.history_path().read_text(encoding="utf-8"))
    assert data[0]["model"] == "m.basalt"


def test_load_history_empty_when_missing(tmp_appdata):
    assert bench.load_history() == []


def test_load_history_normalizes_corrupt_entries(tmp_appdata):
    # 손상 항목(rows 문자열, quality 리스트)이 있어도 포맷터가 깨지지 않게 보정한다.
    bench.history_path().write_text(json.dumps([
        {"ts": "t1", "rows": "broken", "quality": [1]},
        {"ts": "t2", "rows": ["x", {"tps": 1}], "quality": {"kld": 1}},
        "not a dict",
    ]), encoding="utf-8")
    history = bench.load_history()
    assert [h["ts"] for h in history] == ["t1", "t2"]
    assert history[0]["rows"] == [] and history[0]["quality"] == {}
    assert history[1]["rows"] == [{"tps": 1}]
    assert history[1]["quality"] == {"kld": 1}


def test_append_history_aborts_when_unreadable(tmp_appdata, monkeypatch):
    # 읽기 실패를 '이력 없음'으로 오해해 기존 이력을 덮어쓰지 않는다.
    old = _entry("old.basalt", 100.0, "2026-12-13T10:00:00")
    bench.append_history(old)
    real_read = bench.Path.read_text

    def locked(self, *args, **kwargs):
        if self == bench.history_path():
            raise PermissionError("locked")
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(bench.Path, "read_text", locked)
    with pytest.raises(OSError):
        bench.append_history(
            _entry("new.basalt", 101.0, "2026-12-13T11:00:00"))
    monkeypatch.setattr(bench.Path, "read_text", real_read)
    assert [e["model"] for e in bench.load_history()] == ["old.basalt"]


def test_load_history_normalizes_non_numeric_row_values(tmp_appdata):
    bench.history_path().write_text(json.dumps([
        {"ts": "t1", "rows": [
            {"tps": "abc", "accept": "x", "draft": 2.5},
            {"tps": True, "accept": 1, "draft": None},
        ]},
    ]), encoding="utf-8")
    rows = bench.load_history()[0]["rows"]
    assert rows[0] == {"tps": None, "accept": None, "draft": 2.5}
    assert rows[1] == {"tps": None, "accept": 1, "draft": None}


def test_worker_read_error_kills_child(tmp_appdata, monkeypatch):
    pytest.importorskip("PySide6")
    from basalt_gui import bench_worker

    class _Stdout:
        def __iter__(self):
            yield "| pp16384 | 7260 | - | - |\n"
            raise RuntimeError("boom")

    class _Proc:
        pid = 4321  # taskkill /PID에서 쓰는 실제 Popen 속성

        def __init__(self):
            self.stdout = _Stdout()
            self.killed = False
            self.waited = False

        def poll(self):
            return None

        def kill(self):
            self.killed = True

        def wait(self, *args):
            self.waited = True
            return -1

    proc = _Proc()
    taskkill_calls = []
    monkeypatch.setattr(bench_worker.subprocess, "Popen",
                        lambda *a, **k: proc)
    # taskkill 실행은 가짜로 기록만 한다(가짜 PID로 실제 taskkill을 치지 않게).
    monkeypatch.setattr(bench_worker.subprocess, "run",
                        lambda cmd, **k: taskkill_calls.append(cmd))
    monkeypatch.setattr(bench_worker.bench, "server_busy_reason",
                        lambda *a, **k: None)
    worker = bench_worker.BenchWorker(
        ["basalt-bench"], "m.basalt", False, "", "127.0.0.1", 8080)
    failed = []
    worker.failed.connect(failed.append)
    worker.run()
    # 엔진 자식까지 남기지 않게 트리 종료(taskkill /T /F)를 시도한다.
    assert taskkill_calls and "/T" in taskkill_calls[0] and "/F" in taskkill_calls[0]
    assert proc.killed and proc.waited
    assert failed and "boom" in failed[0]
    # 오류 직전까지의 출력도 로그 파일로 남는다.
    assert list(bench.logs_dir().glob("bench-*.log"))


def test_kill_process_tree_prefers_taskkill(monkeypatch):
    """취소 시 basalt-bench뿐 아니라 엔진 자식까지 taskkill /T /F로 종료한다."""
    pytest.importorskip("PySide6")
    from basalt_gui import bench_worker

    calls = []

    class _Proc:
        pid = 4321
        killed = False

        def poll(self):
            # taskkill이 끝난 뒤에는 종료된 것으로 본다 → 폴백 kill 미호출.
            return 0 if calls else None

        def kill(self):
            self.killed = True

    proc = _Proc()

    class _FakeResult:
        returncode = 0

    monkeypatch.setattr(bench_worker.os, "name", "nt")
    monkeypatch.setattr(bench_worker.subprocess, "run",
                        lambda cmd, **k: calls.append(cmd) or _FakeResult())
    bench_worker._kill_process_tree(proc)
    assert calls, "taskkill이 호출돼야 한다"
    assert calls[0][:3] == ["taskkill", "/PID", "4321"]
    assert "/T" in calls[0] and "/F" in calls[0]
    assert not proc.killed


def test_kill_process_tree_falls_back_to_kill(monkeypatch):
    """taskkill을 못 쓰면(오류·타임아웃) proc.kill()로 직접 종료한다."""
    pytest.importorskip("PySide6")
    from basalt_gui import bench_worker

    class _Proc:
        pid = 1
        killed = False

        def poll(self):
            return None  # 항상 살아 있음

        def kill(self):
            self.killed = True

    proc = _Proc()

    def boom(cmd, **kwargs):
        raise OSError("taskkill unavailable")

    monkeypatch.setattr(bench_worker.os, "name", "nt")
    monkeypatch.setattr(bench_worker.subprocess, "run", boom)
    bench_worker._kill_process_tree(proc)
    assert proc.killed


def test_kill_process_tree_skips_dead_process():
    pytest.importorskip("PySide6")
    from basalt_gui import bench_worker

    class _Proc:
        killed = False

        def poll(self):
            return 0  # 이미 종료됨

        def kill(self):
            self.killed = True

    proc = _Proc()
    bench_worker._kill_process_tree(proc)
    assert not proc.killed


def test_delete_history_entry_removes_log_file(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    log = bench.logs_dir() / "bench-x.log"
    log.write_text("hi", encoding="utf-8")
    entry = _entry("m.basalt", 100.0, "2026-12-19T10:00:00")
    entry["log_path"] = str(log)
    bench.append_history(entry)
    bench.append_history(_entry("m.basalt", 101.0, "2026-12-19T11:00:00"))
    assert bench.delete_history_entry(entry) is True
    assert not log.exists()  # 로그 파일도 실제로 지워진다
    assert [e["ts"] for e in bench.load_history()] == ["2026-12-19T11:00:00"]
    assert bench.delete_history_entry(entry) is False  # 이미 삭제됨


def test_history_with_logs_hides_missing_files(tmp_path):
    existing = tmp_path / "ok.log"
    existing.write_text("x", encoding="utf-8")
    history = [
        {"ts": "1", "log_path": str(existing)},
        {"ts": "2", "log_path": str(tmp_path / "gone.log")},
        {"ts": "3", "log_path": ""},
    ]
    kept = bench.history_with_logs(history)
    assert [e["ts"] for e in kept] == ["1", "3"]


def test_save_log_rotates(tmp_appdata):
    last = None
    for _ in range(bench.LOG_LIMIT + 3):
        last = bench.save_log("line1\nline2")
    logs = list(bench.logs_dir().glob("bench-*.log"))
    assert len(logs) == bench.LOG_LIMIT
    # 오래된 파일은 지워지고, 방금 쓴 파일은 남아 있다.
    assert os.path.exists(last)


def test_save_log_truncates_to_exact_limit(tmp_appdata):
    # 생략 마커를 포함해도 총 줄 수가 LOG_MAX_LINES를 넘지 않아야 한다(N10).
    total = bench.LOG_MAX_LINES + 500
    path = bench.save_log("\n".join(f"line{i}" for i in range(total)))
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    assert len(lines) == bench.LOG_MAX_LINES
    assert lines[0] == "line0"                    # 앞부분 보존
    assert lines[-1] == f"line{total - 1}"        # 결과 표가 있는 끝부분 보존
    assert any("생략" in ln for ln in lines)


def test_save_log_is_atomic(tmp_appdata, monkeypatch):
    # 로그 저장도 이력처럼 임시 파일 + os.replace로 쓴다(N7).
    real_replace = bench.os.replace
    calls = []

    def fake_replace(src, dst):
        calls.append((str(src), str(dst)))
        return real_replace(src, dst)

    monkeypatch.setattr(bench.os, "replace", fake_replace)
    path = bench.save_log("line1\nline2")
    assert Path(path).read_text(encoding="utf-8") == "line1\nline2"
    assert len(calls) == 1
    src, dst = calls[0]
    assert Path(src).parent == Path(dst).parent      # 같은 폴더 임시 파일
    assert Path(src).name.endswith(".tmp")           # 임시 파일 경유
    assert not Path(src).exists()                    # 교체 후 임시 파일 없음


def test_save_log_cleans_tmp_on_replace_error(tmp_appdata, monkeypatch):
    # 교체(os.replace)가 실패해도 OSError를 올리고 임시 파일을 치운다.
    def broken_replace(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(bench.os, "replace", broken_replace)
    with pytest.raises(OSError):
        bench.save_log("line1")
    leftovers = [p for p in bench.logs_dir().iterdir()
                 if p.name.endswith(".tmp")]
    assert leftovers == []


def test_format_entry_label():
    entry = _entry("Qwen4-35B-A3B-NVFP4.basalt", 167.9, "2026-12-13T17:41:49")
    label = bench.format_entry_label(entry)
    assert "12-13" in label
    assert "Qwen4-35B-A3B-NVFP4.basalt" in label
    assert "decode 168 t/s" in label


def test_elapsed_text():
    assert bench.elapsed_text(59) == "59초"
    assert bench.elapsed_text(125) == "2분 5초"
    assert bench.elapsed_text(-1) == "0초"


def test_make_entry_and_community_row():
    parsed = bench.parse_output(SAMPLE_COMMUNITY)
    entry = bench.make_entry("m.basalt", True, "Donian-kor", parsed, 0, "x.log")
    assert entry["version"] == "fc721dec25"
    assert entry["power"] == "145W"
    assert entry["exit_code"] == 0
    assert entry["rows"][0]["label"] == "프롬프트 읽기 · 16K"