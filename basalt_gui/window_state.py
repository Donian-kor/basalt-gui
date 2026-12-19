"""Basalt 설정 도우미 - 창 크기·위치와 표 열 너비 기억.

프로젝트 폴더 밖 사용자 영역(%LOCALAPPDATA%/BasaltGui)의 window.json에
저장한다. 실패해도 앱 시작을 막지 않도록 모든 함수가 예외를 삼킨다.
"""

from __future__ import annotations

import json
import os


# --- 창 크기·위치 기억(껏다켜도 유지) ---------------------------------------
# 프로젝트 폴더 밖 사용자 영역에 둔다(설정 파일과 섞이지 않게).
def _window_state_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "BasaltGui", "window.json")


def _gui_log_path() -> str:
    """GUI 로그를 계속 덧붙여 쓸 파일 경로."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "BasaltGui", "basalt_gui.log")


def _read_window_json() -> dict:
    """창 상태 파일 전체를 읽는다. 없거나 망가졌으면 {}."""
    try:
        with open(_window_state_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - 기억 실패가 앱 시작을 막지 않는다
        return {}


def _write_window_json(data: dict):
    """창 상태 파일을 임시 파일 후 교체로 쓴다(실패해도 앱에 영향 없음)."""
    try:
        path = _window_state_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # 두 인스턴스가 동시 저장해도 임시 파일이 겹쳐 JSON이 뒤섞이지 않게 PID를 붙인다.
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def _load_window_geometry() -> bytes | None:
    """저장된 창 형태(바이트열)를 돌려준다. 파일이 없거나 망가졌으면 None."""
    try:
        geo = _read_window_json().get("geometry")
        if isinstance(geo, str):
            return bytes.fromhex(geo)
    except Exception:  # noqa: BLE001
        pass
    return None


def _save_window_geometry(geo: bytes):
    """창 형태를 저장한다(표 열 너비 등 다른 키 보존).

    geo는 QByteArray(saveGeometry() 결과) 또는 원시 bytes 모두 받는다.
    """
    try:
        data = _read_window_json()
        hexv = (geo.toHex().data().decode("ascii")
                if hasattr(geo, "toHex") else bytes(geo).hex())
        data["geometry"] = hexv
        _write_window_json(data)
    except Exception:  # noqa: BLE001
        pass


# 표 열 너비 기본값(사용자가 드래그로 조절하면 아래에 저장·복원된다).
_TABLE_DEFAULT_WIDTHS = {
    "slots": [90, 110, 90, 230, 110, 90, 170, 130],
    "hw": [210, 90, 75, 135, 160, 140, 250],
    "req": [120, 220, 70, 85, 90, 80, 85, 105, 85, 95, 90, 110],
}


# --- 상태/로그 스플리터 높이 기억 --------------------------------------------
_SPLITTER_KEY = "status_log_splitter"   # window.json 안의 키


def _load_splitter_sizes() -> list[int] | None:
    """저장된 스플리터 높이(위/아래 픽셀)를 돌려준다. 없거나 망가졌으면 None."""
    try:
        sizes = _read_window_json().get(_SPLITTER_KEY)
        if (isinstance(sizes, list) and len(sizes) == 2
                and all(type(s) is int and s > 0 for s in sizes)):
            return sizes
    except Exception:  # noqa: BLE001 - 기억 실패가 앱 시작을 막지 않는다
        pass
    return None


def _save_splitter_sizes(sizes: list[int]):
    """스플리터 높이를 저장한다(다른 키 보존)."""
    try:
        data = _read_window_json()
        data[_SPLITTER_KEY] = [int(s) for s in sizes]
        _write_window_json(data)
    except Exception:  # noqa: BLE001
        pass


def _load_table_widths() -> dict:
    """저장된 표 열 너비를 검증해 돌려준다. 없거나 망가진 항목은 제외한다."""
    try:
        tables = _read_window_json().get("tables")
        if not isinstance(tables, dict):
            return {}
        valid = {}
        for name, defaults in _TABLE_DEFAULT_WIDTHS.items():
            widths = tables.get(name)
            if (isinstance(widths, list) and len(widths) == len(defaults)
                    and all(type(width) is int and width >= 0 for width in widths)):
                valid[name] = widths
        return valid
    except Exception:  # noqa: BLE001
        return {}


def _save_table_widths(widths: dict):
    """표 열 너비를 저장한다(창 기하 등 다른 키 보존)."""
    try:
        data = _read_window_json()
        data["tables"] = widths
        _write_window_json(data)
    except Exception:  # noqa: BLE001
        pass
