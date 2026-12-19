#!/usr/bin/env python3
"""Basalt 설정 도우미 실행 스크립트 (.pyw: 콘솔 없는 실행)

이 파일을 더블클릭하면 PySide6가 설치돼 있는 파이썬에서 실행한다.
모듈이 없으면 후보 파이썬 인터프리터를 찾아 자식 프로세스로 재실행한다.
"""

from __future__ import annotations

import os
import subprocess
import sys

# 후보 인터프리터 명령들(Basalt venv → 이 기계 사용자 경로 → py launcher → PATH).
# 각 항목은 그대로 실행할 명령 리스트다(-c 검증과 재실행에 같은 리스트를 사용한다).
_CANDIDATES: list[list[str]] = [
    [r"C:\basalt\.venv\Scripts\python.exe"],
    [r"C:\Users\donian\AppData\Local\Python\bin\python.exe"],
    ["py", "-3"],   # Windows Python Launcher
    ["python"],     # PATH에서 찾기
]


def _find_executable() -> list[str] | None:
    """PySide6를 임포트할 수 있는 인터프리터 명령을 찾아 반환한다. 없으면 None."""
    for cmd in _CANDIDATES:
        try:
            result = subprocess.run([*cmd, "-c", "import PySide6"],
                                    capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            continue  # 파일 없음/실행 불가/타임아웃은 다음 후보로 넘어간다
        if result.returncode == 0:
            return cmd
    return None


def _is_same_interpreter(cmd: list[str]) -> bool:
    """찾은 인터프리터가 현재 프로세스와 같은 파일인지 확인한다.

    py launcher·PATH 명령처럼 절대 경로가 아닌 후보는 비교할 수 없어 False로 둔다
    (재실행 루프는 각 후보의 -c 검증이 이미 막는다).
    samefile이 OSError를 낼 수 있어(.pyw는 콘솔이 없어 조용히 죽는다)
    실패하면 정규화된 경로 문자열 비교로 대체한다.
    """
    exe = cmd[0]
    if not os.path.isabs(exe):
        return False
    try:
        return os.path.samefile(exe, sys.executable)
    except OSError:
        return (os.path.normcase(os.path.abspath(exe))
                == os.path.normcase(os.path.abspath(sys.executable)))


def _bootstrap():
    """모듈 확인 후 필요하면 재실행한다. PySide6 없으면 MessageBox로 안내."""
    try:
        import PySide6
    except ModuleNotFoundError:
        exe = _find_executable()
        if exe is None or _is_same_interpreter(exe):
            # 이미 후보 인터프리터가 없거나 동일하면 MessageBox로 안내
            _show_missing_dialog()
            return 1
        # 여기까지 오면 exe는 항상 유효하다 → 자식 프로세스로 스크립트를 다시 실행.
        args = [*exe, os.path.abspath(__file__)] + sys.argv[1:]
        try:
            result = subprocess.run(args)
            return result.returncode
        except OSError as e:
            _show_missing_dialog(str(e))
            return 1
    # 정상: basalt_gui.view.main() 호출 (script 디렉터리를 파이썬 경로에 추가)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    from basalt_gui import view
    view.main()
    return 0


def _show_missing_dialog(msg: str = "PySide6가 필요합니다."):
    """콘솔이 없는 환경에서는 ctypes MessageBox로 안내한다."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0,
            f"{msg}\n\npip install PySide6 명령으로 설치해주세요.",
            "Basalt 설정 도우미",
            0
        )
    except Exception:
        pass  # MessageBox도 안 되면 조용히 종료


if __name__ == "__main__":
    sys.exit(_bootstrap())