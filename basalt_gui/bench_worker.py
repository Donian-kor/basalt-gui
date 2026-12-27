"""Basalt 설정 도우미 - 벤치마크 실행 워커(기능 4).

basalt-bench를 서브프로세스로 돌려 출력을 한 줄씩 Signal로 보낸다.
측정은 수 초~수 분 걸리므로 UI 스레드에서 직접 돌리지 않는다.
"""

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import QThread, Signal

from . import bench, config_io


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """프로세스와 그 자식 프로세스를 함께 종료한다(예외를 던지지 않는다).

    Windows의 proc.kill()은 basalt-bench 본체만 죽이고 엔진 자식을 고아로 남길 수
    있어 GPU/VRAM을 계속 점유한다. 서버 끄기(controller._taskkill)와 같은 기준으로
    taskkill /T /F를 먼저 쓰고, 실패 시에만 proc.kill()로 직접 종료한다.
    """
    if proc.poll() is not None:
        return
    if os.name == "nt":
        cmd = ["taskkill", "/PID", str(proc.pid), "/T", "/F"]
        try:
            subprocess.run(cmd, capture_output=True, timeout=10,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            pass  # taskkill 실패 시 아래 proc.kill()로 직접 종료한다
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


class BenchWorker(QThread):
    """벤치마크 한 번을 돌리는 워커. 진행 줄 → 결과 → 완료 순서로 신호를 보낸다."""

    line = Signal(str)      # 출력 한 줄(진행 표시용)
    result = Signal(dict)   # 벤치마크 한 건({...rows, log_path, elapsed...})
    failed = Signal(str)    # 실행 실패/거부 사유

    def __init__(self, cmd: list[str], model: str, community: bool,
                 submitter: str, host: str, port: int,
                 quality_ref: str = "", quality_smoke: bool = False,
                 parent=None):
        super().__init__(parent)
        self._cmd = list(cmd)
        self._model = str(model or "")
        self._community = bool(community)
        self._submitter = str(submitter or "")
        self._host = str(host)
        self._port = int(port)
        self._quality_ref = str(quality_ref or "")
        self._quality_smoke = bool(quality_smoke)
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def cancel(self):
        """실행 중인 벤치를 중단시킨다(프로세스 트리째 죽인다)."""
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            _kill_process_tree(proc)

    def run(self):
        # 0) 서버가 떠 있으면 GPU를 혼자 쓸 수 없으므로 실행 전에 막는다.
        try:
            busy = bench.server_busy_reason(self._host, self._port)
        except Exception as e:  # noqa: BLE001 - 확인 실패는 실행을 막지 않는다
            busy = None
            self.line.emit(f"[안내] 서버 상태 확인 실패: {e}")
        if busy:
            self.failed.emit(busy)
            return
        started = bench.stamp()
        lines: list[str] = []
        try:
            self._proc = subprocess.Popen(
                self._cmd, cwd=str(config_io.BASALT_ROOT),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                errors="replace", creationflags=subprocess.CREATE_NO_WINDOW
                if hasattr(subprocess, "CREATE_NO_WINDOW") else 0)
        except OSError as e:
            self.failed.emit(f"벤치마크 실행 실패: {e}")
            return
        if self._proc.stdout is None:
            self.failed.emit("벤치마크 프로세스의 출력을 읽을 수 없습니다.")
            return
        if self._cancelled:
            # 헬스 확인/Popen 사이에 취소를 받았으면 바로 죽인다(자연 종료까지 기다리지 않는다).
            try:
                _kill_process_tree(self._proc)
                self._proc.wait()
            except OSError as e:
                self.line.emit(f"[안내] 취소 프로세스 정리 실패: {e}")
            self.failed.emit("벤치마크를 취소했습니다.")
            return
        try:
            for raw in self._proc.stdout:
                line = raw.rstrip("\n")
                lines.append(line)
                self.line.emit(line)
                if self._cancelled:
                    break
            code = self._proc.wait()
        except Exception as e:  # noqa: BLE001 - 워커 예외로 UI가 죽지 않게
            # 읽기 루프 예외로 워커가 빠져도 자식이 GPU를 계속 물고 있지 않게 정리한다.
            try:
                if self._proc.poll() is None:
                    _kill_process_tree(self._proc)
                    self._proc.wait()
            except OSError as kill_err:
                self.line.emit(f"[안내] 오류 프로세스 정리 실패: {kill_err}")
            try:
                bench.save_log("\n".join(lines))
            except OSError as log_err:
                self.line.emit(f"[안내] 오류 로그 저장 실패: {log_err}")
            self.failed.emit(f"벤치마크 도중 오류: {e}")
            return
        elapsed = bench.stamp() - started
        if self._cancelled:
            # 취소돼도 진행 줄은 로그 파일로 남긴다(어디까지 돌았는지 확인용).
            try:
                bench.save_log("\n".join(lines))
            except OSError as e:
                self.line.emit(f"[안내] 취소 로그 저장 실패: {e}")
            self.failed.emit("벤치마크를 취소했습니다.")
            return
        # 1) 전체 출력 보관 + 파싱. 실패해도 버튼 고정을 막지 않게 예외를 failed 시그널로 알린다.
        try:
            log_path = bench.save_log("\n".join(lines))
            parsed = bench.parse_output("\n".join(lines))
            entry = bench.make_entry(self._model, self._community, self._submitter,
                                     parsed, int(code), log_path,
                                     quality_ref=self._quality_ref,
                                     quality_smoke=self._quality_smoke)
            entry["elapsed"] = round(elapsed, 1)
            entry["elapsed_text"] = bench.elapsed_text(elapsed)
            # 2) 커뮤니티 모드에서는 JSON 행도 함께 건네준다(제출 파일 확인용).
            entry["community_row"] = bench.parse_community_row("\n".join(lines))
        except Exception as e:  # noqa: BLE001 - 결과 처리 실패가 뷰의 버튼 복구를 막지 않게
            self.failed.emit(f"벤치 결과 처리 실패: {e}")
            return
        self.result.emit(entry)