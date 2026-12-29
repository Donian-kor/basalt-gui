"""controller 순수 함수(SSE/헤더)와 health 중복 방지 테스트.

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
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 헤드리스 환경에서도 위젯 앱(QApplication)을 만들 수 있게 오프스크린으로 고정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
    from basalt_gui import config_io
    from basalt_gui import controller
    from basalt_gui import view as view_module
except ImportError:  # PySide6 없는 환경에서는 이 파일 전체를 건너뜀
    controller = None
    config_io = None
    view_module = None

    class _Skip(unittest.TestCase):
        def test_skip(self):
            self.skipTest("PySide6 없음")

    # 아래 테스트 클래스들이 controller를 참조하므로 빈 이름으로 대체한다.
    QApplication = None


class _TimeoutSock:
    def recv(self, n):
        raise socket.timeout("timed out")


class _ChunkSock:
    def __init__(self, chunks):
        self._chunks = list(chunks)

    def recv(self, n):
        return self._chunks.pop(0) if self._chunks else b""


@unittest.skipUnless(controller is not None, "PySide6 없음")
class ReceiveHeaderTest(unittest.TestCase):
    def test_no_header_within_timeout_returns_empty(self):
        head, raw = controller._receive_http_header(
            _TimeoutSock(), threading.Event(), timeout=0.3)
        self.assertEqual(head, b"")
        self.assertEqual(raw, bytearray())

    def test_header_and_leftover_body(self):
        sock = _ChunkSock([
            b"HTTP/1.0 200 OK\r\n",
            b"Content-Type: text/event-stream\r\n\r\nfirst-frame",
        ])
        head, raw = controller._receive_http_header(
            sock, threading.Event(), timeout=2.0)
        self.assertTrue(head.startswith(b"HTTP/1.0 200 OK"))
        self.assertEqual(raw, bytearray(b"first-frame"))


@unittest.skipUnless(controller is not None, "PySide6 없음")
class ParseSseFrameTest(unittest.TestCase):
    def test_data_line(self):
        self.assertEqual(controller._parse_sse_frame('data: {"a": 1}'), ("", '{"a": 1}'))
        self.assertEqual(controller._parse_sse_frame("data:빈값"), ("", "빈값"))
        self.assertEqual(controller._parse_sse_frame("data:"), ("", ""))

    def test_non_data_lines_return_none(self):
        self.assertEqual(controller._parse_sse_frame(": keep-alive"), ("", None))
        self.assertEqual(controller._parse_sse_frame("event: state"), ("state", None))
        self.assertEqual(controller._parse_sse_frame("retry: 1000"), ("", None))


@unittest.skipUnless(controller is not None, "PySide6 없음")
class JsonFromOutputTest(unittest.TestCase):
    def test_plain_and_wrapped(self):
        self.assertEqual(controller._json_from_output('{"a": 1}'), {"a": 1})
        self.assertEqual(controller._json_from_output('log line\n{"a": 1}'), {"a": 1})
        self.assertIsNone(controller._json_from_output("no json here"))
        self.assertIsNone(controller._json_from_output(""))


@unittest.skipUnless(controller is not None, "PySide6 없음")
class ProcessSseFramesTest(unittest.TestCase):
    def _collect(self, payload: bytes):
        sock = _ChunkSock([payload])
        return list(controller._process_sse_frames(
            sock, threading.Event(), chunked=False, raw=bytearray()))

    def test_single_frame(self):
        frames = self._collect(b'event: state\ndata: {"x": 1}\n\n')
        self.assertEqual(frames, [("state", {"x": 1})])

    def test_multi_line_data_joined_with_newline(self):
        frames = self._collect(b'event: state\ndata: {"x":\ndata: 42}\n\n')
        self.assertEqual(frames, [("state", {"x": 42})])

    def test_empty_data_line_keeps_frame_shape(self):
        frames = self._collect(b'data: {"x":\ndata:\ndata: 7}\n\n')
        self.assertEqual(frames, [("message", {"x": 7})])

    def test_broken_json_yields_none_and_stream_continues(self):
        frames = self._collect(b'data: {broken\n\ndata: {"x": 2}\n\n')
        self.assertEqual(frames, [("message", None), ("message", {"x": 2})])


class _FakeHttpResponse:
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@unittest.skipUnless(controller is not None, "PySide6 없음")
class PostJsonPayloadTest(unittest.TestCase):
    def test_pricing_sends_body_and_auth(self):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["req"] = req
            return _FakeHttpResponse()

        with mock.patch.object(controller, "urlopen", fake_urlopen):
            result = controller._pricing_payload(
                "127.0.0.1", 8080, {"cost_input_per_million": 2}, "key123")
        self.assertEqual(result, {"status": "ok", "code": 201})
        req = captured["req"]
        self.assertEqual(req.full_url, "http://127.0.0.1:8080/api/pricing")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(json.loads(req.data), {"cost_input_per_million": 2})
        self.assertEqual(req.get_header("Authorization"), "Bearer key123")

    def test_totals_reset_sends_empty_object_without_auth(self):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["req"] = req
            return _FakeHttpResponse()

        with mock.patch.object(controller, "urlopen", fake_urlopen):
            controller._totals_reset_payload("127.0.0.1", 8080)
        req = captured["req"]
        self.assertEqual(req.full_url, "http://127.0.0.1:8080/api/totals-reset")
        self.assertEqual(json.loads(req.data), {})
        self.assertIsNone(req.get_header("Authorization"))

    def test_http_error_message_extracted(self):
        body = json.dumps({"error": {"message": "가격 오류"}}).encode("utf-8")

        err = HTTPError("http://127.0.0.1:8080/api/pricing", 400,
                        "Bad Request", {}, io.BytesIO(body))

        def fake_urlopen(req, timeout=None):
            raise err

        with mock.patch.object(controller, "urlopen", fake_urlopen):
            result = controller._pricing_payload("127.0.0.1", 8080, {})
        err.close()
        self.assertEqual(result, {"status": "error", "code": 400, "message": "가격 오류"})


@unittest.skipUnless(controller is not None, "PySide6 없음")
class StartCommandTest(unittest.TestCase):
    """서버 시작 명령: 콘솔 창을 숨기지 않고 보이게 띄우는지 확인한다."""

    def test_command_uses_visible_new_console(self):
        cmd, cwd, flags = controller._start_command()
        self.assertIn("cmd.exe /c \"title", cmd)
        self.assertIn(controller._console_title(), cmd)
        self.assertIn("serve --config basalt_config.json", cmd)
        self.assertEqual(cwd, str(config_io.BASALT_ROOT))
        self.assertTrue(flags & controller.subprocess.CREATE_NEW_CONSOLE)
        # 숨김 전용 플래그는 쓰지 않는다.
        self.assertFalse(flags & getattr(controller.subprocess, "CREATE_NO_WINDOW", 0))

    def test_start_payload_launches_without_stdio_redirect(self):
        captured = {}

        def fake_popen(cmd, cwd=None, creationflags=0, **kwargs):
            captured["cmd"] = cmd
            captured["cwd"] = cwd
            captured["flags"] = creationflags
            captured["kwargs"] = kwargs
            return mock.MagicMock()

        with mock.patch.object(controller.subprocess, "Popen", fake_popen):
            result = controller._start_payload()
        self.assertEqual(result["mode"], "new-console")
        self.assertEqual(captured["cmd"], result["cmd"])
        # stdout/stderr를 막으면 콘솔 창이 텅 비므로 리다이렉트하지 않아야 한다.
        self.assertNotIn("stdout", captured["kwargs"])
        self.assertNotIn("stderr", captured["kwargs"])
        self.assertNotIn("stdin", captured["kwargs"])

    def test_start_payload_returns_proc_handle(self):
        # 콘솔(cmd) 핸들을 돌려줘야 뷰가 조기 종료를 감지할 수 있다.
        fake = mock.MagicMock()
        with mock.patch.object(controller.subprocess, "Popen", return_value=fake):
            result = controller._start_payload()
        self.assertIs(result["_proc"], fake)


@unittest.skipUnless(controller is not None, "PySide6 없음")
class StartConsoleDeadTest(unittest.TestCase):
    """서버 콘솔(cmd) 조기 종료 감지: 핸들 보관과 start_console_dead 상태."""

    def test_dead_detection_states(self):
        ctrl = controller.Controller("dummy.json")
        # 추적 중인 프로세스가 없으면 죽은 것으로 보지 않는다.
        self.assertEqual(ctrl.start_console_dead(), (False, None))
        # 실행 중(poll=None)이면 살아 있음.
        running = mock.MagicMock()
        running.poll.return_value = None
        ctrl._last_start_proc = running
        self.assertEqual(ctrl.start_console_dead(), (False, None))
        # 종료됨(poll=종료 코드)이면 감지 + 코드를 그대로 전달한다.
        dead = mock.MagicMock()
        dead.poll.return_value = 3
        ctrl._last_start_proc = dead
        self.assertEqual(ctrl.start_console_dead(), (True, 3))

    def test_handle_done_start_stores_proc_and_submit_clears_it(self):
        ctrl = controller.Controller(str(config_io.DEFAULT_CONFIG))
        submits = []
        ctrl._submit = lambda kind, fn, sig, *args: submits.append(kind)
        fake = mock.MagicMock()
        ctrl._handle_done("start", {"status": "launched", "_proc": fake},
                          ctrl.server_started)
        self.assertIs(ctrl._last_start_proc, fake)
        # 새 시작 제출 전에는 이전 핸들을 비워야 한다(이전 죽은 콘솔의 오검출 방지).
        stale = mock.MagicMock()
        stale.poll.return_value = 1
        ctrl._last_start_proc = stale
        ctrl._submit_start()
        self.assertIsNone(ctrl._last_start_proc)
        self.assertEqual(submits, ["start"])


@unittest.skipUnless(controller is not None and view_module is not None,
                     "PySide6 없음")
class PollTickConsoleDeadTest(unittest.TestCase):
    """뷰 폴링 틱: 콘솔 조기 종료 시 90초 대기 없이 즉시 실패 복원."""

    @staticmethod
    def _make_stub(dead, rc, health_state="down"):
        stub = mock.MagicMock()
        stub.ctrl.start_console_dead.return_value = (dead, rc)
        stub._health_state = health_state
        stub._server_op = "starting"
        stub._poll_left = 45
        return stub

    def test_dead_console_restores_immediately(self):
        stub = self._make_stub(True, 3)
        with mock.patch.object(view_module.QMessageBox, "critical") as crit:
            view_module.MainWindow._poll_tick(stub)
        stub._poll_timer.stop.assert_called_once()
        self.assertIsNone(stub._server_op)          # 시작 잠금 해제 → 버튼 복구
        stub._update_button_states.assert_called_once()
        stub._on_check.assert_called_once()        # 배지·버튼을 실제 상태로 갱신
        crit.assert_called_once()
        self.assertIn("종료 코드 3", crit.call_args.args[2])

    def test_alive_console_keeps_polling(self):
        stub = self._make_stub(False, None)
        with mock.patch.object(view_module.QMessageBox, "critical") as crit:
            view_module.MainWindow._poll_tick(stub)
        crit.assert_not_called()
        self.assertEqual(stub._server_op, "starting")  # 아직 시작 대기 유지
        stub._on_check.assert_called_once()             # 다음 틱까지 폴링 지속
        stub._poll_timer.stop.assert_not_called()

    def test_ok_health_stops_polling_before_dead_check(self):
        stub = self._make_stub(True, 1, health_state="ok")
        with mock.patch.object(view_module.QMessageBox, "critical") as crit:
            view_module.MainWindow._poll_tick(stub)
        # 서버가 이미 살아 있으면 콘솔 종료 감지보다 헬스 우선.
        crit.assert_not_called()
        stub._poll_timer.stop.assert_called_once()


@unittest.skipUnless(controller is not None and view_module is not None,
                     "PySide6 없음")
class ServerStoppedViewTest(unittest.TestCase):
    """서버 끄기 완료 시 배지·버튼을 헬스 재확인 없이 즉시 '꺼짐'으로 반영."""

    def _stub(self):
        stub = mock.MagicMock()
        stub._server_op = "stopping"
        return stub

    def test_stopped_applies_down_immediately(self):
        stub = self._stub()
        view_module.MainWindow._on_server_stopped(stub, {"status": "stopped"})
        self.assertIsNone(stub._server_op)
        stub._on_health.assert_called_once_with("down")
        stub._set_connection_status.assert_called_once_with("연결: 서버 꺼짐", "down")
        # 배지를 '확인 중'으로 되돌리지 않도록 reset_badge=False로 백그라운드 확인만 한다.
        stub._on_check.assert_called_once_with(reset_badge=False)

    def test_already_applies_down_immediately(self):
        stub = self._stub()
        view_module.MainWindow._on_server_stopped(stub, {"status": "already"})
        stub._on_health.assert_called_once_with("down")
        stub._on_check.assert_called_once_with(reset_badge=False)

    def test_busy_keeps_checking_badge_until_health_result(self):
        stub = self._stub()
        with mock.patch.object(view_module.QMessageBox, "warning"):
            view_module.MainWindow._on_server_stopped(stub, {"status": "busy"})
        stub._on_health.assert_not_called()
        stub._on_check.assert_called_once_with()


@unittest.skipUnless(controller is not None, "PySide6 없음")
class HealthGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # test_sparkline의 위젯 테스트가 같은 프로세스에서 QApplication을 필요로 한다.
        # QCoreApplication을 먼저 만들면 QApplication을 새로 만들 수 없어 전부 skip되므로
        # 여기서도 QApplication(오프스크린)으로 통일한다.
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_check_skips_while_previous_in_flight(self):
        ctrl = controller.Controller("dummy.json")
        submits = []
        ctrl._submit = lambda kind, fn, sig, *args: submits.append(kind)

        ctrl.check("127.0.0.1", 8080)
        ctrl.check("127.0.0.1", 8080)  # 진행 중이라 건너뜀
        self.assertEqual(submits, ["health"])

        ctrl._handle_done("health", "ok", ctrl.health)
        ctrl.check("127.0.0.1", 8080)
        self.assertEqual(submits, ["health", "health"])

        ctrl._handle_failed("health", "boom")
        ctrl.check("127.0.0.1", 8080)
        self.assertEqual(submits, ["health", "health", "health"])


@unittest.skipUnless(controller is not None, "PySide6 없음")
class WaitPortClosedTest(unittest.TestCase):
    """_wait_port_closed: 닫힘 즉시 감지, 타임아웃, 취소 분기."""

    HOST, PORT = "127.0.0.1", 8080

    def test_returns_closed_immediately_without_sleep(self):
        with mock.patch.object(controller, "_port_open", return_value=False) as po, \
                mock.patch.object(controller.time, "sleep") as sleep:
            res = controller._wait_port_closed(self.HOST, self.PORT, 6.0)
        self.assertEqual(res, "closed")
        po.assert_called_once()
        sleep.assert_not_called()

    def test_returns_closed_as_soon_as_port_closes(self):
        now = [0.0]
        with mock.patch.object(controller, "_port_open",
                               side_effect=[True, False]), \
                mock.patch.object(controller.time, "monotonic",
                                  side_effect=lambda: now[0]), \
                mock.patch.object(controller.time, "sleep",
                                  side_effect=lambda s: now.__setitem__(0, now[0] + s)) as sleep:
            res = controller._wait_port_closed(self.HOST, self.PORT, 6.0)
        self.assertEqual(res, "closed")
        sleep.assert_called_once_with(0.2)  # 6초를 기다리지 않고 한 번만 폴링

    def test_returns_open_after_timeout(self):
        now = [0.0]
        with mock.patch.object(controller, "_port_open", return_value=True), \
                mock.patch.object(controller.time, "monotonic",
                                  side_effect=lambda: now[0]), \
                mock.patch.object(controller.time, "sleep",
                                  side_effect=lambda s: now.__setitem__(0, now[0] + s)):
            res = controller._wait_port_closed(self.HOST, self.PORT, 0.5, interval=0.2)
        self.assertEqual(res, "open")
        self.assertAlmostEqual(now[0], 0.5)

    def test_returns_cancelled_during_wait(self):
        ev = threading.Event()
        now = [0.0]

        def _sleep(sec):
            now[0] += sec
            ev.set()

        with mock.patch.object(controller, "_port_open", return_value=True), \
                mock.patch.object(controller.time, "monotonic",
                                  side_effect=lambda: now[0]), \
                mock.patch.object(controller.time, "sleep", side_effect=_sleep):
            res = controller._wait_port_closed(self.HOST, self.PORT, 6.0, ev)
        self.assertEqual(res, "cancelled")


@unittest.skipUnless(controller is not None, "PySide6 없음")
class StopPayloadTest(unittest.TestCase):
    """_stop_payload: 5상태 + bat→serve 점진 종료 + force 분기."""

    HOST, PORT = "127.0.0.1", 8080

    def setUp(self):
        def patch(obj, name, **kwargs):
            p = mock.patch.object(obj, name, **kwargs)
            self.addCleanup(p.stop)
            return p.start()

        # 실제 프로세스·포트·대기를 건드리지 않는다.
        self.health = patch(controller.config_io, "health", return_value="ok")
        self.port_open = patch(controller, "_port_open", return_value=False)
        self.procs = patch(controller, "_find_server_procs",
                           return_value={"bat": [], "serve": []})
        self.taskkill = patch(controller, "_taskkill", return_value=(True, "ok"))
        # 폴링 대기는 가짜 시계로 즉시 흐르게 해 실제 시간을 쓰지 않는다.
        self._now = [0.0]
        self.monotonic = patch(controller.time, "monotonic",
                               side_effect=lambda: self._now[0])

        def _fake_sleep(seconds):
            self._now[0] += seconds

        self.sleep = patch(controller.time, "sleep", side_effect=_fake_sleep)
        # 기본값은 창 없음(기존 단계 흐름 유지). 창 닫기 케이스는 개별 테스트에서 설정.
        self.close_console = patch(controller, "_close_server_console",
                                   return_value=False)

    def test_already_when_port_closed(self):
        self.health.return_value = "down"
        res = controller._stop_payload(self.HOST, self.PORT)
        self.assertEqual(res["status"], "already")
        self.taskkill.assert_not_called()

    def test_cancelled_before_start(self):
        ev = threading.Event()
        ev.set()
        res = controller._stop_payload(self.HOST, self.PORT, cancel_event=ev)
        self.assertEqual(res["status"], "cancelled")
        self.taskkill.assert_not_called()

    def test_bat_normal_exit_stops(self):
        self.procs.return_value = {"bat": [11], "serve": []}
        res = controller._stop_payload(self.HOST, self.PORT)
        self.assertEqual(res["status"], "stopped")
        self.taskkill.assert_called_once_with(11, force=False)

    def test_serve_normal_exit_failure_needs_force(self):
        self.procs.return_value = {"bat": [], "serve": [22]}
        self.port_open.return_value = True  # 정상 종료 시도 후에도 포트 점유
        res = controller._stop_payload(self.HOST, self.PORT)
        self.assertEqual(res["status"], "needs_force")
        self.assertEqual(res["pids"], {"bat": [], "serve": [22]})
        self.assertTrue(res["notes"])

    def test_force_success(self):
        self.procs.return_value = {"bat": [], "serve": [33]}
        res = controller._stop_payload(self.HOST, self.PORT, force=True,
                                       pids={"serve": [33]})
        self.assertEqual(res["status"], "stopped")
        self.assertTrue(res["forced"])
        self.taskkill.assert_called_once_with(33, force=True, tree=True)

    def test_force_busy_when_port_still_open(self):
        self.procs.return_value = {"bat": [], "serve": [33]}
        self.port_open.return_value = True
        res = controller._stop_payload(self.HOST, self.PORT, force=True,
                                       pids={"serve": [33]})
        self.assertEqual(res["status"], "busy")

    def test_force_skips_non_numeric_pids(self):
        self.procs.return_value = {"bat": [], "serve": [34]}
        controller._stop_payload(self.HOST, self.PORT, force=True,
                                 pids={"serve": ["abc", 34]})
        self.taskkill.assert_called_once_with(34, force=True, tree=True)

    def test_force_skips_reused_pid(self):
        # 확인창을 열어 둔 사이 사라진 PID(재사용 가능)는 강제 종료하지 않는다.
        self.procs.return_value = {"bat": [], "serve": []}
        self.port_open.return_value = True
        res = controller._stop_payload(self.HOST, self.PORT, force=True,
                                       pids={"serve": [33]})
        self.assertEqual(res["status"], "busy")
        self.taskkill.assert_not_called()

    def test_health_down_but_process_alive_not_already(self):
        self.health.return_value = "down"
        self.procs.return_value = {"bat": [], "serve": [44]}
        res = controller._stop_payload(self.HOST, self.PORT)
        self.assertEqual(res["status"], "stopped")
        self.taskkill.assert_called_once_with(44, force=False)

    def test_cancel_during_force(self):
        ev = threading.Event()
        self.procs.return_value = {"bat": [], "serve": [35]}
        self.port_open.return_value = True  # 대기 중인 상태에서 취소가 들어오게
        self.sleep.side_effect = lambda *_: ev.set()
        res = controller._stop_payload(self.HOST, self.PORT, force=True,
                                       pids={"serve": [35]}, cancel_event=ev)
        self.assertEqual(res["status"], "cancelled")

    def test_console_window_close_stops(self):
        # 창 닫기(CTRL_CLOSE_EVENT)로 서버가 꺼지면 정상 종료로 본다.
        self.close_console.return_value = True
        res = controller._stop_payload(self.HOST, self.PORT)
        self.assertEqual(res["status"], "stopped")
        self.assertIn("콘솔", res["detail"])
        self.taskkill.assert_not_called()

    def test_console_window_close_cancelled(self):
        # 창을 닫고 대기하는 동안 취소 신호가 오면 중단한다.
        ev = threading.Event()
        self.close_console.return_value = True
        self.port_open.return_value = True  # 대기 중인 상태에서 취소가 들어오게
        self.sleep.side_effect = lambda *_: ev.set()
        res = controller._stop_payload(self.HOST, self.PORT, cancel_event=ev)
        self.assertEqual(res["status"], "cancelled")

    def test_console_window_close_returns_before_grace_when_closed(self):
        # 서버가 유예 시간(6초)보다 일찍 꺼지면 남은 시간을 기다리지 않고 바로 반환한다.
        self.close_console.return_value = True
        self.port_open.side_effect = [True, False]
        res = controller._stop_payload(self.HOST, self.PORT)
        self.assertEqual(res["status"], "stopped")
        self.assertLess(self._now[0], 6.0)

    def test_console_window_close_timeout_falls_back(self):
        # 창을 닫았는데 포트가 살아 있으면 기존 1~2단계로 넘어간다.
        self.close_console.return_value = True
        self.port_open.return_value = True
        self.procs.return_value = {"bat": [], "serve": [44]}
        res = controller._stop_payload(self.HOST, self.PORT)
        self.assertEqual(res["status"], "needs_force")
        self.taskkill.assert_called_once_with(44, force=False)


@unittest.skipUnless(controller is not None, "PySide6 없음")
class CloseConsoleWindowTest(unittest.TestCase):
    """_close_server_console: 창 탐색 결과와 닫기 전송 분기."""

    def test_no_window_returns_false(self):
        with mock.patch.object(controller, "_find_console_window", return_value=0), \
                mock.patch.object(controller, "_close_window") as cw:
            self.assertFalse(controller._close_server_console())
        cw.assert_not_called()

    def test_window_close_sent_with_server_title(self):
        with mock.patch.object(controller, "_find_console_window",
                               return_value=1234) as find, \
                mock.patch.object(controller, "_close_window",
                                  return_value=True) as cw:
            self.assertTrue(controller._close_server_console())
        find.assert_called_once_with(controller._console_title())
        cw.assert_called_once_with(1234)

    def test_close_send_failure_returns_false(self):
        with mock.patch.object(controller, "_find_console_window",
                               return_value=1234), \
                mock.patch.object(controller, "_close_window", return_value=False):
            self.assertFalse(controller._close_server_console())


@unittest.skipUnless(controller is not None, "PySide6 없음")
class RestartChainTest(unittest.TestCase):
    """재시작 체인: 끄기 성공→시작 제출, 취소→미제출, shutdown 후 차단."""

    def setUp(self):
        self.ctrl = controller.Controller(str(config_io.DEFAULT_CONFIG))
        self.submits = []
        self.ctrl._submit = lambda kind, fn, sig, *args: self.submits.append(kind)
        self.busy = []
        self.ctrl.busy_changed.connect(self.busy.append)
        self.stopped = []
        self.ctrl.server_stopped.connect(self.stopped.append)

    def test_restart_requires_default_config(self):
        ctrl = controller.Controller("dummy.json")
        ctrl._submit = lambda *a, **k: self.fail("제출되면 안 된다")
        self.assertFalse(ctrl.restart_server())

    def test_restart_submits_stop_then_start_on_success(self):
        self.assertTrue(self.ctrl.restart_server())
        self.assertEqual(self.submits, ["stop"])
        self.assertTrue(self.ctrl._restart_pending)
        self.ctrl._handle_done("stop", {"status": "stopped"},
                               self.ctrl.server_stopped)
        self.assertEqual(self.submits, ["stop", "start"])
        self.assertFalse(self.ctrl._restart_pending)
        # 시작 워커가 끝나면 busy가 풀린다.
        self.ctrl._handle_done("start", {"status": "launched"},
                               self.ctrl.server_started)
        self.assertFalse(self.ctrl._server_busy)
        self.assertEqual(self.busy[-1], False)

    def test_restart_cancelled_does_not_start(self):
        self.ctrl.restart_server()
        self.ctrl._handle_done("stop", {"status": "cancelled"},
                               self.ctrl.server_stopped)
        self.assertEqual(self.submits, ["stop"])
        self.assertFalse(self.ctrl._server_busy)
        self.assertEqual(self.stopped[-1]["status"], "cancelled")

    def test_shutdown_blocks_restart_chain(self):
        self.ctrl.restart_server()
        self.ctrl.shutdown()
        self.ctrl._handle_done("stop", {"status": "stopped"},
                               self.ctrl.server_stopped)
        self.assertEqual(self.submits, ["stop"])

    def test_cancel_server_op_releases_busy(self):
        self.ctrl._server_acquire()
        self.ctrl._restart_pending = True
        self.ctrl.cancel_server_op()
        self.assertFalse(self.ctrl._server_busy)
        self.assertFalse(self.ctrl._restart_pending)
        self.assertEqual(self.stopped[-1]["status"], "cancelled")
        self.assertEqual(self.busy[-1], False)


@unittest.skipUnless(controller is not None, "PySide6 없음")
class SseChunkedTest(unittest.TestCase):
    """_process_sse_frames의 chunked 분기·trailer·비정상 크기 + LF-only 헤더."""

    @staticmethod
    def _drain(sock, chunked, raw=None):
        stop = threading.Event()
        return list(controller._process_sse_frames(
            sock, stop, chunked, raw if raw is not None else bytearray()))

    @staticmethod
    def _chunk(body: bytes, trailer: bytes = b"") -> bytes:
        return f"{len(body):x}\r\n".encode() + body + b"\r\n0\r\n" + trailer + b"\r\n"

    def test_chunked_split_across_recv(self):
        body = b'event: state\ndata: {"a": 1}\n\n'
        payload = self._chunk(body)
        # recv 경계를 잘게 쪼개 크기 줄/데이터/CRLF 스킵이 이어지는지 확인한다.
        pieces = [payload[i:i + 7] for i in range(0, len(payload), 7)] + [b""]
        self.assertEqual(self._drain(_ChunkSock(pieces), chunked=True),
                         [("state", {"a": 1})])

    def test_chunked_trailer_consumed(self):
        body = b'data: {"b": 2}\n\n'
        payload = self._chunk(body, trailer=b"X-Note: done\r\n")
        self.assertEqual(self._drain(_ChunkSock([payload, b""]), chunked=True),
                         [("message", {"b": 2})])

    def test_chunked_invalid_size_line_finishes(self):
        self.assertEqual(self._drain(_ChunkSock([b"zz\r\n", b""]), chunked=True), [])

    def test_raw_leftover_from_header_is_parsed(self):
        # 헤더와 같은 recv에 도착해 raw에 남아 있던 첫 프레임도 처리한다.
        raw = bytearray(b'data: {"c": 3}\n\n')
        self.assertEqual(self._drain(_ChunkSock([b""]), chunked=False, raw=raw),
                         [("message", {"c": 3})])

    def test_lf_only_header_separator(self):
        sock = _ChunkSock([b"HTTP/1.0 200 OK\nContent-Type: text/event-stream\n\nbody"])
        head, rest = controller._receive_http_header(
            sock, threading.Event(), timeout=1)
        self.assertIn(b"HTTP/1.0 200 OK", head)
        self.assertEqual(bytes(rest), b"body")


@unittest.skipUnless(controller is not None, "PySide6 없음")
class VersionLogHelpersTest(unittest.TestCase):
    """_clean_basalt_version·_format_log_line 순수 함수."""

    def test_clean_version_variants(self):
        self.assertEqual(controller._clean_basalt_version("basalt 0.7.3"), "0.7.3")
        self.assertEqual(controller._clean_basalt_version("v0.11.0"), "0.11.0")
        self.assertEqual(controller._clean_basalt_version("V1.2.3\nbuild 5"), "1.2.3")
        self.assertEqual(controller._clean_basalt_version(None), "")
        self.assertEqual(controller._clean_basalt_version("  0.8.0  "), "0.8.0")

    def test_format_log_line(self):
        line = controller._format_log_line(
            {"t": 0, "lvl": "warn", "src": "engine", "msg": "hot"})
        self.assertRegex(line, r"^\d{2}:\d{2}:\d{2} \[warn\] engine: hot$")
        # 소스가 없으면 시간·등급 뒤에 내용만 붙는다.
        self.assertEqual(controller._format_log_line({"msg": "x"}),
                         "--:--:-- [info] x")
        # dict가 아니면 빈 줄(스트림 파서가 None/이상 값을 섞어 보내도 안전).
        self.assertEqual(controller._format_log_line("not a dict"), "")
        # bool은 시각이 아니다(True가 1초로 해석되지 않게).
        self.assertTrue(controller._format_log_line({"t": True, "msg": "x"})
                        .startswith("--:--:--"))


@unittest.skipUnless(controller is not None, "PySide6 없음")
class SseRetryTest(unittest.TestCase):
    """_sse_frames: 미연결은 횟수 제한 중단, 한 번 연결됐으면 상한 없이 재시도."""

    def test_gives_up_when_never_connected(self):
        stop = threading.Event()
        statuses = []
        with mock.patch.object(controller.socket, "create_connection",
                               side_effect=OSError("refused")), \
                mock.patch.object(controller.time, "sleep", return_value=None):
            list(controller._sse_frames(
                "127.0.0.1", 1, "/x", "", stop, statuses.append))
        self.assertEqual(
            sum("연결 실패" in s for s in statuses),
            controller.SSE_MAX_RETRIES)
        self.assertTrue(any("중단" in s for s in statuses))

    def test_keeps_retrying_after_connection_drops(self):
        stop = threading.Event()
        statuses = []
        created = {"n": 0}

        def _connect(addr, timeout=None):
            created["n"] += 1
            if created["n"] == 1:
                return mock.MagicMock()
            if created["n"] > controller.SSE_MAX_RETRIES + 3:
                stop.set()
            raise OSError("refused")

        def _frames(sock, stop_event, chunked, raw):
            yield "state", {"a": 1}

        with mock.patch.object(controller.socket, "create_connection",
                               side_effect=_connect), \
                mock.patch.object(controller, "_send_sse_request"), \
                mock.patch.object(controller, "_receive_http_header",
                                  return_value=(b"HTTP/1.0 200 OK\r\n\r\n",
                                                bytearray())), \
                mock.patch.object(controller, "_process_sse_frames",
                                  side_effect=_frames), \
                mock.patch.object(controller.time, "sleep", return_value=None):
            frames = list(controller._sse_frames(
                "127.0.0.1", 1, "/x", "", stop, statuses.append))
        self.assertEqual(frames, [("state", {"a": 1})])
        self.assertGreater(created["n"], controller.SSE_MAX_RETRIES)
        self.assertFalse(any("중단" in s for s in statuses))
        self.assertTrue(any("재시도" in s for s in statuses))


@unittest.skipUnless(controller is not None, "PySide6 없음")
class SseWorkerStopTest(unittest.TestCase):
    """SseWorker.stop: 사용 중인 소켓을 닫아 블록 중인 읽기를 즉시 깨운다."""

    def test_stop_shuts_down_active_socket(self):
        w = controller.SseWorker("/x", "127.0.0.1", 8080)
        sock = mock.MagicMock()
        w._register_sock(sock)
        w.stop()
        sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        sock.close.assert_called_once()

    def test_register_after_stop_closes_immediately(self):
        w = controller.SseWorker("/x", "127.0.0.1", 8080)
        w.stop()
        sock = mock.MagicMock()
        w._register_sock(sock)
        sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        sock.close.assert_called_once()


@unittest.skipUnless(controller is not None and view_module is not None,
                     "PySide6 없음")
class BigBadgeStateTest(unittest.TestCase):
    """헤더 큰 배지가 http-*/stalled 상태를 '확인 중' 대신 이상 상태로 표시한다."""

    def test_http_error_state(self):
        stub = mock.MagicMock()
        view_module.MainWindow._set_server_big_state(stub, "http-500")
        stub.server_big_label.setText.assert_called_once_with(
            "● 서버 응답 이상 (http-500)")
        stub.server_big_label.setProperty.assert_called_once_with("state", "down")

    def test_stalled_state(self):
        stub = mock.MagicMock()
        view_module.MainWindow._set_server_big_state(stub, "stalled")
        stub.server_big_label.setText.assert_called_once_with("● 서버 응답 지연")
        stub.server_big_label.setProperty.assert_called_once_with("state", "down")

    def test_unknown_state_is_checking(self):
        stub = mock.MagicMock()
        view_module.MainWindow._set_server_big_state(stub, "")
        stub.server_big_label.setText.assert_called_once_with("● 서버 확인 중…")
        stub.server_big_label.setProperty.assert_called_once_with("state", "checking")


@unittest.skipUnless(controller is not None and view_module is not None,
                     "PySide6 없음")
class SaveGuardViewTest(unittest.TestCase):
    """작업 중에는 Ctrl+S로도 저장 확인창을 다시 띄우지 않는다."""

    def test_busy_save_is_blocked(self):
        stub = mock.MagicMock()
        stub._busy_ui = True
        stub._close_after_save = False
        stub._pending_after_save = None
        view_module.MainWindow._on_save(stub)
        stub._gather.assert_not_called()
        stub.ctrl.save.assert_not_called()
        stub.statusBar.return_value.showMessage.assert_called_once()


@unittest.skipUnless(controller is not None, "PySide6 없음")
class RunProcessCancelTest(unittest.TestCase):
    """긴 서브프로세스 작업도 종료 시 취소되어 GUI 종료를 막지 않는다."""

    def test_normal_completion(self):
        r = controller._run_process(
            [sys.executable, "-c", "print('hi')"], os.getcwd(), 10)
        self.assertEqual(r.returncode, 0)
        self.assertIn("hi", r.stdout)

    def test_cancel_kills_process(self):
        ev = threading.Event()
        ev.set()
        t0 = time.monotonic()
        with self.assertRaises(RuntimeError):
            controller._run_process(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                os.getcwd(), 30, ev)
        self.assertLess(time.monotonic() - t0, 3.0)

    def test_shutdown_cancels_running_worker(self):
        ctrl = controller.Controller(str(config_io.DEFAULT_CONFIG))
        ctrl._submit(
            "config_check", controller._run_process, ctrl.config_check,
            [sys.executable, "-c", "import time; time.sleep(30)"],
            os.getcwd(), 30, ctrl._op_cancel)
        t0 = time.monotonic()
        ctrl.shutdown()
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertFalse(ctrl._workers)


@unittest.skipUnless(controller is not None, "PySide6 없음")
class LoadPayloadModelsTest(unittest.TestCase):
    """모델/프로필 목록은 설정 파일 폴더가 아니라 BASALT_ROOT 기준이어야 한다."""

    def test_models_listed_from_basalt_root_not_config_folder(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "basalt"
            (root / "models").mkdir(parents=True)
            (root / "models" / "m.basalt").write_bytes(b"x")
            cfg_dir = Path(td) / "elsewhere"
            cfg_dir.mkdir()
            cfg_path = cfg_dir / "c.json"
            cfg_path.write_text(
                json.dumps({"models": [{"model": "models/m.basalt"}]}),
                encoding="utf-8")
            with mock.patch.object(controller.config_io, "BASALT_ROOT", root):
                payload = controller._load_payload(str(cfg_path))
        self.assertEqual(payload["models"], ["models/m.basalt"])

    def test_restore_payload_models_listed_from_basalt_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "basalt"
            (root / "models").mkdir(parents=True)
            (root / "models" / "m.basalt").write_bytes(b"x")
            cfg_dir = Path(td) / "elsewhere"
            cfg_dir.mkdir()
            cfg_path = cfg_dir / "c.json"
            cfg_path.write_text(
                json.dumps({"models": [{"model": "models/m.basalt"}]}),
                encoding="utf-8")
            with mock.patch.object(controller.config_io, "BASALT_ROOT", root), \
                    mock.patch.object(controller.config_io, "backups",
                                      return_value=[]), \
                    mock.patch.object(controller.config_io, "restore",
                                      return_value={"models": [{}]}):
                payload = controller._restore_payload(str(cfg_path), "b.json")
        self.assertEqual(payload["models"], ["models/m.basalt"])


@unittest.skipUnless(controller is not None, "PySide6 없음")
class BenchWorkerCleanupTest(unittest.TestCase):
    """BenchWorker도 다른 워커처럼 finished → deleteLater로 정리돼야 한다."""

    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            cls._app = QApplication([])

    def test_worker_deleteLater_is_connected(self):
        from basalt_gui import bench_worker as bw

        class _Proc:
            stdout = iter(())
            pid = 4321

            def poll(self):
                return 0

            def wait(self, *args):
                return 0

        created = []
        deleted = []
        real_worker = controller.BenchWorker

        def factory(*args, **kwargs):
            w = real_worker(*args, **kwargs)
            # 실제 객체 삭제는 오프스크린 테스트에서 abort를 낼 수 있어 기록만 한다.
            w.deleteLater = lambda: deleted.append(True)
            created.append(w)
            return w

        ctrl = controller.Controller("dummy.json")
        with tempfile.TemporaryDirectory() as td:
            pack = Path(td) / "models" / "m.basalt"
            pack.parent.mkdir()
            pack.write_bytes(b"x")
            with mock.patch.object(controller, "BenchWorker", factory), \
                    mock.patch.object(controller.config_io, "BASALT_ROOT",
                                      Path(td)), \
                    mock.patch.object(bw.subprocess, "Popen",
                                      lambda *a, **k: _Proc()), \
                    mock.patch.object(controller.bench, "server_busy_reason",
                                      lambda *a, **k: None), \
                    mock.patch.dict(os.environ, {"APPDATA": td}):
                self.assertTrue(ctrl.run_bench("models/m.basalt"))
        self.assertTrue(created)
        created[0].wait(3000)
        QApplication.processEvents()
        self.assertEqual(deleted, [True])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(controller is not None, "PySide6 ??")
class TestReleaseCheck(unittest.TestCase):
    def test_parse_version_nums(self):
        self.assertEqual(controller._parse_version_nums("v0.11.0"), (0, 11, 0))
        self.assertEqual(controller._parse_version_nums("0.11.0"), (0, 11, 0))
        self.assertEqual(controller._parse_version_nums("basalt 0.7.3"), (0, 7, 3))
        self.assertEqual(controller._parse_version_nums(""), ())
        self.assertEqual(controller._parse_version_nums("junk"), ())

    def test_is_newer_version(self):
        self.assertTrue(controller._is_newer_version("v0.12.0", "0.11.0"))
        self.assertTrue(controller._is_newer_version("0.11.1", "0.11.0"))
        self.assertFalse(controller._is_newer_version("0.11.0", "0.11.0"))
        self.assertFalse(controller._is_newer_version("0.10.9", "0.11.0"))
        self.assertFalse(controller._is_newer_version("", "0.11.0"))
        self.assertFalse(controller._is_newer_version("v0.11.0", ""))

    def test_latest_release_payload_reads_tag_and_url(self):
        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({
                    "tag_name": "v0.12.0",
                    "html_url": "https://github.com/jesdga95/basalt/releases/tag/v0.12.0",
                    "published_at": "2026-03-01T10:20:30Z",
                }).encode("utf-8")

        with mock.patch.object(controller, "urlopen", return_value=_Resp()) as m:
            payload = controller._latest_basalt_release_payload()
        self.assertEqual(payload["version"], "0.12.0")
        self.assertEqual(payload["tag"], "v0.12.0")
        self.assertIn("github.com/jesdga95/basalt/releases/tag/v0.12.0", payload["url"])
        self.assertEqual(payload["published_date"], "2026-03-01")
        req = m.call_args.args[0]
        self.assertIn("/repos/jesdga95/basalt/releases/latest", req.full_url)

    def test_latest_release_payload_empty_on_invalid(self):
        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"tag_name": ""}).encode("utf-8")

        with mock.patch.object(controller, "urlopen", return_value=_Resp()):
            payload = controller._latest_basalt_release_payload()
        self.assertEqual(payload, {})
