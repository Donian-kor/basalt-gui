"""controller 순수 함수(SSE/헤더)와 health 중복 방지 테스트.

실행 방법(프로젝트 루트에서):
    python -m pytest tests/ -q
    python -m unittest discover -s tests -v   (둘 중 아무거나)
"""
import io
import json
import socket
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtCore import QCoreApplication
    from basalt_gui import config_io
    from basalt_gui import controller
except ImportError:  # PySide6 없는 환경에서는 이 파일 전체를 건너뜀
    controller = None
    config_io = None

    class _Skip(unittest.TestCase):
        def test_skip(self):
            self.skipTest("PySide6 없음")

    # 아래 테스트 클래스들이 controller를 참조하므로 빈 이름으로 대체한다.
    QCoreApplication = None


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


@unittest.skipUnless(controller is not None, "PySide6 없음")
class HealthGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QCoreApplication.instance() is None:
            cls._app = QCoreApplication(sys.argv)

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


if __name__ == "__main__":
    unittest.main()
