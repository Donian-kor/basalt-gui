"""Basalt 설정 도우미 - 로그 패널(믹스인).

서버 로그를 보여주는 아래쪽 영역. 필터(전체/경고)·파일 보관·티커를 담당한다.
상태 패널과 QSplitter로 위아래를 나눠 쓴다.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from functools import partial

from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from .formatters import _is_warn, _log_color
from .ui_widgets import _set_button_icon

LOG_MAX_BLOCKS = 1000   # 로그 창에 유지하는 최대 줄 수(오래된 줄은 버린다)

# Stitch Light 로그 패널처럼 타임스탬프·등급 배지·본문을 나눠 그린다.
_LOG_LINE_RE = re.compile(r"^(\d{2}:\d{2}:\d{2})(\s+)(\[[^\]]+\])(\s*)(.*)$")
# 등급 -> (배지 글자색, 배지 배경색, 본문색(None이면 기본색))
_LEVEL_BADGE_STYLE = {
    "info": ("#1D4ED8", "#DBEAFE", None),
    "warn": ("#92400E", "#FEF3C7", "#B45309"),
    "warning": ("#92400E", "#FEF3C7", "#B45309"),
    "error": ("#991B1B", "#FEE2E2", "#B91C1C"),
    "critical": ("#991B1B", "#FEE2E2", "#B91C1C"),
    "fatal": ("#991B1B", "#FEE2E2", "#B91C1C"),
    "debug": ("#475569", "#F1F5F9", "#64748B"),
    "trace": ("#64748B", "#F8FAFC", "#94A3B8"),
}


class LogPanelMixin:
    # -- 로그 패널 ------------------------------------------------------------
    def _build_log_panel(self) -> QWidget:
        """스플리터 아래쪽에 들어가는 로그 영역."""
        box = QGroupBox("로그")
        box.setProperty("card", "true")
        box.setMinimumHeight(64)   # 너무 눌리면 필터 줄이 겹쳐 보인다
        col = QVBoxLayout(box)
        col.setContentsMargins(6, 4, 6, 4)
        col.setSpacing(3)

        row = QHBoxLayout()
        row.addWidget(QLabel("표시"))
        for label, key in (("전체", "all"), ("경고", "warn")):
            btn = QPushButton(label)
            btn.setProperty("logFilter", key)
            btn.setProperty("flat", "true")
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.clicked.connect(partial(self._set_log_filter, key))
            self._log_buttons = getattr(self, "_log_buttons", {})
            self._log_buttons[key] = btn
            row.addWidget(btn)
        row.addStretch(1)
        clear_btn = QPushButton("지우기")
        clear_btn.setProperty("flat", "true")
        clear_btn.setToolTip("화면에 쌓인 로그를 비웁니다(파일 기록은 유지).")
        _set_button_icon(clear_btn,
                         QStyle.StandardPixmap.SP_DialogResetButton,
                         "로그 지우기")
        clear_btn.clicked.connect(self._on_clear_log_clicked)
        row.addWidget(clear_btn)
        col.addLayout(row)

        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumBlockCount(LOG_MAX_BLOCKS)
        # 창이 작을 때 로그가 대시보드를 밀어내지 않게 최소 높이를 낮춘다.
        self.log_text.setMinimumSize(0, 18)
        self.log_text.setToolTip("서버 로그가 등급 색으로 표시됩니다.")
        self.log_text.setAccessibleName("서버 로그")
        col.addWidget(self.log_text)
        return box

    def _on_clear_log_clicked(self):
        self.log_text.clear()

    def _insert_formatted_log_line(self, cursor, line: str):
        """타임스탬프(진한 회색) + 등급 배지(틴트 배경) + 본문(등급색)으로 한 줄을 넣는다."""
        match = _LOG_LINE_RE.match(line)
        if not match:
            fmt = QTextCharFormat()
            color = _log_color(line)
            if color is not None:
                fmt.setForeground(color)
            cursor.insertText(line + "\n", fmt)
            return
        stamp, gap1, tag, gap2, rest = match.groups()
        level = tag.strip("[]").lower()
        badge_fg, badge_bg, rest_color = _LEVEL_BADGE_STYLE.get(
            level, ("#334155", "#F1F5F9", None))

        stamp_fmt = QTextCharFormat()
        stamp_fmt.setForeground(QColor("#334155"))
        cursor.insertText(stamp, stamp_fmt)
        cursor.insertText(gap1)

        badge_fmt = QTextCharFormat()
        badge_fmt.setForeground(QColor(badge_fg))
        badge_fmt.setBackground(QColor(badge_bg))
        badge_fmt.setFontWeight(QFont.Weight.Bold)
        cursor.insertText(tag, badge_fmt)
        cursor.insertText(gap2)

        rest_fmt = QTextCharFormat()
        if rest_color:
            rest_fmt.setForeground(QColor(rest_color))
        cursor.insertText(rest + "\n", rest_fmt)

    def _append_log_line(self, line: str):
        """로그 한 줄을 타임스탬프·등급 배지·본문 색으로 나눠 붙인다.

        사용자가 위로 스크롤해 과거 로그를 읽는 중이면 보던 위치를 유지하고,
        맨 아래에 있을 때만 새 줄을 따라 내려간다.
        """
        bar = self.log_text.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        cursor = self.log_text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._insert_formatted_log_line(cursor, line)
        if at_bottom:
            bar.setValue(bar.maximum())

    def _ensure_log_file(self) -> bool:
        if getattr(self, "_log_file_started", False):
            return True
        try:
            path = self._log_file_path
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self._log_file_handle = open(path, "a", encoding="utf-8")
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._log_file_handle.write(f"\n===== GUI 시작 {stamp} =====\n")
            self._log_file_started = True
            return True
        except OSError:
            return False

    def _write_log_file(self, line: str):
        if not self._ensure_log_file():
            return
        try:
            self._log_file_handle.write(line + "\n")
            self._log_file_handle.flush()
        except OSError:
            pass

    def _close_log_file(self):
        if getattr(self, "_log_file_handle", None) is not None:
            try:
                self._log_file_handle.close()
            except OSError:
                pass
        self._log_file_handle = None
        self._log_file_started = False

    def _on_log_line(self, line: str):
        """스트림에서 로그 한 줄을 받을 때: 파일 기록 + 버퍼 + (보일 때) 화면."""
        if not line:
            return
        self._last_log_line = line
        self._write_log_file(line)
        self._log_buffer.append(line)
        if len(self._log_buffer) > 2000:
            del self._log_buffer[:1000]
        if self._log_buffer_dirty_ok():
            if self._log_filter == "all" or _is_warn(line):
                self._append_log_line(line)

    def _log_buffer_dirty_ok(self) -> bool:
        """로그 패널이 보일 때만 화면에 붙인다(상태 탭이 선택됐는지)."""
        return getattr(self, "tabs", None) is None or self.tabs.currentIndex() == 1

    def _set_log_filter(self, key: str):
        self._log_filter = key
        for k, btn in getattr(self, "_log_buttons", {}).items():
            btn.setChecked(k == key)
        self._refresh_log_view()

    def _refresh_log_view(self):
        """버퍼를 현재 필터로 다시 채운다(탭 전환·필터 변경 시)."""
        lines = list(self._log_buffer)
        if self._log_filter == "warn":
            lines = [x for x in lines if _is_warn(x)]
        self.log_text.clear()
        cursor = self.log_text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        for line in lines[-LOG_MAX_BLOCKS:]:
            self._insert_formatted_log_line(cursor, line)
        bar = self.log_text.verticalScrollBar()
        bar.setValue(bar.maximum())