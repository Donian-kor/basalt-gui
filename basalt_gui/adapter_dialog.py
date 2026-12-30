"""Basalt 설정 도우미 - LoRA/제어 벡터 여러 개 관리 대화상자.

설정의 adapter 값(경로 문자열·객체·목록)을 목록 행으로 펼쳐 추가·삭제·순서 변경·
강도(scale) 조절을 GUI로 하게 한다. 파일 형식 변환은 Qt 없이도 검사할 수 있게
순수 함수로 분리한다(tests/test_adapter_dialog.py).
"""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from .ui_widgets import _set_button_icon


# -- 설정값 <-> 편집용 항목 목록(순수 함수) ----------------------------------
def _validate_entry(item: dict, index: int) -> dict:
    """어댑터 항목 하나(객체)를 검사하고 복사본을 돌려준다."""
    file = item.get("file")
    if not isinstance(file, str) or not file.strip():
        raise ValueError(f"{index}번째 항목에 file 경로가 없습니다.")
    out = dict(item)
    out["file"] = file.strip()
    return out


def _entries_from_value(value) -> list[dict]:
    """설정에 저장된 adapter 값을 편집용 항목 목록으로 바꾼다."""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("비어 있는 경로가 있습니다.")
        return [{"file": text}]
    if isinstance(value, dict):
        return [_validate_entry(value, 1)]
    if isinstance(value, list):
        out: list[dict] = []
        for i, item in enumerate(value, 1):
            if isinstance(item, str):
                if not item.strip():
                    raise ValueError(f"{i}번째 항목의 경로가 비어 있습니다.")
                out.append({"file": item.strip()})
            elif isinstance(item, dict):
                out.append(_validate_entry(item, i))
            else:
                raise ValueError(
                    f"{i}번째 항목은 파일 경로 또는 {{'file': ...}} 객체여야 합니다.")
        return out
    raise ValueError("adapter 값은 파일 경로·객체·목록 중 하나여야 합니다.")


def adapter_entries_from_text(text: str) -> list[dict]:
    """입력칸 글자를 편집용 항목 목록으로 바꾼다.

    '{'나 '['로 시작하면 JSON으로 읽고, 형식이 깨졌으면 ValueError로 알린다.
    그 밖의 글자는 경로 하나로 본다. 빈 글자는 빈 목록이다.
    """
    t = str(text or "").strip()
    if not t:
        return []
    if t[:1] in ("{", "["):
        try:
            value = json.loads(t)
        except ValueError as exc:
            raise ValueError(f"JSON 형식이 올바르지 않습니다: {exc}") from exc
        return _entries_from_value(value)
    return [{"file": t}]


def _compact_item(entry: dict):
    """항목 하나를 설정에 저장할 형태로 줄인다(경로만 있으면 문자열)."""
    file = str(entry.get("file", "")).strip()
    if not file:
        raise ValueError("경로가 비어 있는 항목이 있습니다.")
    rest = {k: v for k, v in entry.items() if k != "file"}
    if not rest:
        return file
    item = {"file": file}
    item.update(rest)
    return item


def adapter_entries_to_value(entries: list[dict]):
    """편집용 항목 목록을 설정의 adapter 값(문자열·객체·목록)으로 바꾼다."""
    items = [_compact_item(dict(e)) for e in (entries or [])]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return items


def adapter_entries_to_text(entries: list[dict]) -> str:
    """편집용 항목 목록을 입력칸에 넣을 글자로 바꾼다."""
    value = adapter_entries_to_value(entries)
    if value == "" or isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


class AdapterListDialog(QDialog):
    """LoRA/제어 벡터 여러 개를 목록으로 편집하는 대화상자."""

    def __init__(self, entries: list[dict], path_to_text, start_dir: str,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle("LoRA/제어 벡터 관리")
        self.setModal(True)
        self.resize(720, 420)
        self._path_to_text = path_to_text
        self._start_dir = str(start_dir or "")
        self._entries = [dict(e) for e in (entries or [])]
        self._row_widgets: list[dict] = []

        root = QVBoxLayout(self)
        root.setSpacing(8)

        desc = QLabel(
            "이 모델에 붙일 LoRA/제어 벡터 목록입니다. 여러 개를 넣으면 합쳐서 적용됩니다.\n"
            "강도(scale)는 1이 기본이고, 1보다 작으면 약하게, 크면 강하게 적용됩니다. (0은 안 됨)")
        desc.setWordWrap(True)
        desc.setProperty("hint", "true")
        root.addWidget(desc)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._list_widget = QWidget()
        self._rows_layout = QVBoxLayout(self._list_widget)
        self._rows_layout.setContentsMargins(4, 4, 4, 4)
        self._rows_layout.setSpacing(4)
        scroll.setWidget(self._list_widget)
        root.addWidget(scroll, 1)

        add_row = QHBoxLayout()
        add_file = QPushButton("파일 추가...")
        add_file.setToolTip(
            "LoRA 어댑터(.safetensors)나 제어 벡터(.gguf) 파일을 목록에 더합니다.\n"
            "PEFT LoRA는 adapter_model.safetensors를 고르거나 옆의 폴더 추가를 쓰세요.")
        add_file.clicked.connect(self._on_add_file)
        add_row.addWidget(add_file)
        add_folder = QPushButton("폴더 추가...")
        add_folder.setToolTip(
            "PEFT LoRA가 들어 있는 폴더를 목록에 더합니다\n"
            "(adapter_config.json과 adapter_model.safetensors가 함께 있는 폴더).")
        add_folder.clicked.connect(self._on_add_folder)
        add_row.addWidget(add_folder)
        add_row.addStretch(1)
        self._clear_btn = QPushButton("전체 비우기")
        self._clear_btn.setProperty("flat", "true")
        self._clear_btn.setToolTip("목록의 LoRA/제어 벡터를 모두 뺍니다(어댑터 끄기).")
        self._clear_btn.clicked.connect(self._on_clear)
        add_row.addWidget(self._clear_btn)
        root.addLayout(add_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel = QPushButton("취소")
        cancel.setProperty("flat", "true")
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(cancel)
        ok = QPushButton("확인")
        ok.clicked.connect(self._on_accept)
        btn_row.addWidget(ok)
        root.addLayout(btn_row)

        self._rebuild_rows()

    # -- 목록 표시 ------------------------------------------------------------
    def _clear_rows_layout(self):
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_rows(self):
        self._clear_rows_layout()
        self._row_widgets = []
        self._clear_btn.setEnabled(bool(self._entries))
        if not self._entries:
            empty = QLabel(
                "붙인 LoRA/제어 벡터가 없습니다.\n"
                "아래 '파일 추가...' 또는 '폴더 추가...'로 넣으세요.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setProperty("hint", "true")
            empty.setWordWrap(True)
            self._rows_layout.addWidget(empty)
            self._rows_layout.addStretch(1)
            return
        for idx, entry in enumerate(self._entries):
            row_widget = QFrame()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(4, 4, 4, 4)
            row.setSpacing(6)

            path = str(entry.get("file", ""))
            path_label = QLabel(path)
            path_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            path_label.setWordWrap(True)
            path_label.setSizePolicy(QSizePolicy.Policy.Expanding,
                                     QSizePolicy.Policy.Preferred)
            tip = path
            extra = {k: v for k, v in entry.items()
                     if k not in ("file", "scale")}
            if extra:
                tip += ("\n추가 설정(그대로 유지): "
                        + json.dumps(extra, ensure_ascii=False))
            path_label.setToolTip(tip)
            row.addWidget(path_label, 1)

            scale_label = QLabel("강도")
            scale_label.setProperty("fieldLabel", "true")
            scale_label.setToolTip(
                "이 LoRA/제어 벡터를 얼마나 세게 적용할지 정합니다.\n"
                "1 = 기본, 0.5 = 절반, 2 = 두 배. 0은 쓸 수 없습니다.")
            row.addWidget(scale_label)

            scale = QDoubleSpinBox()
            scale.setRange(-10.0, 10.0)
            scale.setDecimals(2)
            scale.setSingleStep(0.1)
            try:
                scale.setValue(float(entry.get("scale", 1)))
            except (TypeError, ValueError):
                scale.setValue(1.0)
            scale.setFixedWidth(76)
            scale.setAccessibleName(f"{idx + 1}번째 강도")
            scale.setToolTip(
                "이 LoRA/제어 벡터를 얼마나 세게 적용할지 정합니다.\n"
                "1 = 기본, 0.5 = 절반, 2 = 두 배. 0은 쓸 수 없습니다.")
            row.addWidget(scale)

            up = QPushButton()
            up.setProperty("flat", "true")
            _set_button_icon(up, QStyle.StandardPixmap.SP_ArrowUp,
                             f"{idx + 1}번째 위로", icon_only=True)
            up.setFixedSize(22, 22)
            up.setToolTip("위로 옮기기 (적용 순서)")
            up.setEnabled(idx > 0)
            up.clicked.connect(lambda _c=False, i=idx: self._move(i, -1))
            row.addWidget(up)

            down = QPushButton()
            down.setProperty("flat", "true")
            _set_button_icon(down, QStyle.StandardPixmap.SP_ArrowDown,
                             f"{idx + 1}번째 아래로", icon_only=True)
            down.setFixedSize(22, 22)
            down.setToolTip("아래로 옮기기 (적용 순서)")
            down.setEnabled(idx < len(self._entries) - 1)
            down.clicked.connect(lambda _c=False, i=idx: self._move(i, 1))
            row.addWidget(down)

            remove = QPushButton()
            remove.setProperty("flat", "true")
            _set_button_icon(remove, QStyle.StandardPixmap.SP_TrashIcon,
                             f"{idx + 1}번째 빼기", icon_only=True)
            remove.setFixedSize(22, 22)
            remove.setToolTip("이 항목을 목록에서 빼기")
            remove.clicked.connect(lambda _c=False, i=idx: self._remove(i))
            row.addWidget(remove)

            self._rows_layout.addWidget(row_widget)
            self._row_widgets.append({
                "entry": entry,
                "scale": scale,
                "had_scale": "scale" in entry,
            })
        self._rows_layout.addStretch(1)

    def _collect_scales(self):
        """스핀박스의 현재 강도를 항목 목록에 반영한다."""
        for row in self._row_widgets:
            entry = row["entry"]
            value = round(float(row["scale"].value()), 2)
            if abs(value - 1.0) < 1e-9 and not row["had_scale"]:
                entry.pop("scale", None)
            else:
                entry["scale"] = value

    # -- 편집 동작 ------------------------------------------------------------
    def add_path(self, path: str):
        text = str(path or "").strip()
        if not text:
            return
        self._collect_scales()
        self._entries.append({"file": text})
        self._rebuild_rows()

    def _move(self, index: int, delta: int):
        self._collect_scales()
        j = index + delta
        if not (0 <= index < len(self._entries)
                and 0 <= j < len(self._entries)):
            return
        self._entries[index], self._entries[j] = (
            self._entries[j], self._entries[index])
        self._rebuild_rows()

    def _remove(self, index: int):
        self._collect_scales()
        if 0 <= index < len(self._entries):
            self._entries.pop(index)
            self._rebuild_rows()

    def _on_clear(self):
        self._collect_scales()
        self._entries.clear()
        self._rebuild_rows()

    def _on_add_file(self):
        path, _fltr = QFileDialog.getOpenFileName(
            self, "LoRA/제어 벡터 파일 추가", self._start_dir,
            "LoRA·제어 벡터 (*.safetensors *.gguf);;모든 파일 (*.*)")
        if path:
            self.add_path(self._path_to_text(path))

    def _on_add_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "LoRA/제어 벡터 폴더 추가", self._start_dir)
        if path:
            self.add_path(self._path_to_text(path))

    def result_entries(self) -> list[dict]:
        """확인 후 돌려줄 항목 목록(강도 반영, 복사본)."""
        self._collect_scales()
        return [dict(e) for e in self._entries]

    def _on_accept(self):
        self._collect_scales()
        for i, row in enumerate(self._row_widgets, 1):
            if abs(float(row["scale"].value())) < 1e-9:
                QMessageBox.warning(
                    self, "강도 확인",
                    f"{i}번째 항목의 강도(scale)가 0입니다.\n"
                    "0은 쓸 수 없으니 1로 되돌리거나 다른 숫자를 넣어 주세요.")
                row["scale"].setFocus()
                return
        self.accept()
