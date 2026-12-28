"""Basalt 설정 도우미 - --gpu-plan 메모리 계획 결과를 초보자용으로 보여주는 대화상자.

엔진이 한 줄로 내주는 JSON(basalt serve MODEL --gpu-plan)을 그대로 보여주는 대신
결과 배지 → 계산 조건 → GPU 카드별 사용량 → RAM 요약 → KV 형식별 최대 컨텍스트 →
원문 JSON 순서로 풀어준다. 필드 해석은 basalt 문서(docs/configuration/gpus.md)의
표를 따르고, JSON 키는 엔진 버전에 따라 없을 수 있으니 모두 .get()으로 읽는다.
해석 규칙은 Qt 없이도 검사할 수 있게 순수 함수로 분리한다(tests/test_gpu_plan_dialog.py).
"""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from .ui_widgets import _set_button_icon


# -- 판정(verdict)·모드·역할 해석표 ------------------------------------------
# verdict: "fits" 시작+전문가 전부 GPU 유지 / "ram" 시작하나 전문가 일부가 RAM /
# "no" 시작 거부. 배지 색은 STYLESHEET의 serverBadge 상태(ok=초록, checking=노랑,
# down=빨강)를 그대로 빌려 쓴다.
_VERDICTS = {
    "fits": ("시작 가능", "ok",
             "모든 전문가(Expert)가 GPU에 들어가고, 대화가 길어져도 그대로 유지됩니다."),
    "ram": ("일부 전문가를 RAM이 처리", "checking",
            "GPU 한도를 넘는 전문가는 시스템 RAM에서 읽어 처리합니다. 동작은 하지만 RAM을 더 쓰고\n"
            "속도가 느려질 수 있습니다."),
    "no": ("시작 불가", "down",
           "메모리가 부족해 이 조건으로는 시작이 거부됩니다. 아래 '부족한 이유'를 확인하고\n"
           "gpu-mode를 바꾸거나 KV 형식을 낮춰 보세요."),
}

_MODE_LABELS = {
    "one": "GPU 1장 사용",
    "peer": "GPU 협업 — 전문가 분담(peer)",
    "split": "GPU 협업 — 레이어 분담(split)",
    "tensor": "GPU 협업 — 연산 분담(tensor)",
}

_ROLE_LABELS = {
    "main": "주 카드 — 모델 본체 실행",
    "peer": "보조 카드 — 전문가 일부 분담",
    "split": "분할 카드 — 뒤쪽 레이어 실행",
}


def _num(v) -> float:
    """숫자를 안전하게 꺼낸다(bool·없음·비숫자는 0)."""
    if isinstance(v, bool) or v is None:
        return 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _fmt_bytes(v) -> str:
    """바이트를 읽기 쉬운 크기로(GB 표기, 1GB 미만은 MB·KB)."""
    b = _num(v)
    if b <= 0:
        return "0 GB"
    if b < 1024 ** 2:
        return f"{b / 1024:.0f} KB"
    if b < 1024 ** 3:
        return f"{b / 1024 ** 2:.0f} MB"
    return f"{b / 1024 ** 3:.1f} GB"


def _fmt_ctx(v) -> str:
    """컨텍스트(토큰 수) 표시. 0이나 없으면 "-"(호출부에서 '불가' 등으로 바꿔 쓴다)."""
    n = int(_num(v))
    if n <= 0:
        return "-"
    return f"{n:,} 토큰"


def _mode_label(mode: str) -> str:
    """gpu-mode 값을 초보자용 문구로."""
    return _MODE_LABELS.get(str(mode or "").strip(), str(mode or "").strip() or "GPU 미지정")


def _role_label(role: str) -> str:
    """카드 역할(main/peer/split)을 초보자용 문구로."""
    return _ROLE_LABELS.get(str(role or "").strip(), str(role or "").strip() or "역할 없음")


def _verdict_info(result: dict) -> dict:
    """결과를 배지(라벨·상태·설명)로 해석한다.

    순서: 엔진의 GPU 선택 오류 → 메모리 계획 판정 → dry run 미지원 → 해석 실패.
    state는 serverBadge 스타일 상태(ok/checking/down)를 가리킨다.
    """
    result = result if isinstance(result, dict) else {}
    err = str(result.get("error") or "").strip()
    if err:
        return {"key": "gpu-error", "label": "GPU 선택 실패", "state": "down",
                "desc": "엔진이 이 조건으로 쓸 GPU를 고르지 못했습니다."}
    mem = result.get("memory")
    if isinstance(mem, dict):
        label, state, desc = _VERDICTS.get(
            str(mem.get("verdict") or ""),
            ("결과를 알 수 없음", "checking", "엔진이 알려주지 않은 판정입니다. 원문 JSON을 확인해 주세요."))
        return {"key": str(mem.get("verdict") or "unknown"), "label": label,
                "state": state, "desc": desc}
    reason = str(result.get("memory_reason") or "").strip()
    if reason:
        return {"key": "no-dryrun", "label": "미리 계산을 지원하지 않는 모델", "state": "checking",
                "desc": "이 모델은 시작하면서 메모리를 배치해 미리 계산(dry run)을 하지 않습니다.\n"
                        f"엔진 설명: {reason}"}
    return {"key": "unknown", "label": "결과를 해석하지 못했습니다", "state": "down",
            "desc": "메모리 계획 결과가 비어 있거나 형식이 다릅니다. 아래 원문 출력을 확인해 주세요."}


def _gpu_names(result: dict) -> list[str]:
    """선택된 카드 목록(result.cards)을 "0 RTX 5060" 형태 표시 목록으로."""
    cards = result.get("cards")
    names: list[str] = []
    if isinstance(cards, list):
        for c in cards:
            if not isinstance(c, dict):
                continue
            token = str(c.get("token") or c.get("visible") or "").strip()
            name = str(c.get("name") or "").strip()
            if token and name:
                names.append(f"{token} {name}")
            elif name:
                names.append(name)
            elif token:
                names.append(f"GPU {token}")
    return names


def _card_names(result: dict) -> dict[int, str]:
    """memory 카드의 visible 번호 → 카드 이름(엔진 memory.cards엔 이름이 없다)."""
    out: dict[int, str] = {}
    cards = result.get("cards")
    if isinstance(cards, list):
        for c in cards:
            if not isinstance(c, dict):
                continue
            try:
                vis = int(c.get("visible"))
            except (TypeError, ValueError):
                continue
            name = str(c.get("name") or "").strip()
            if not name:
                token = str(c.get("token") or "").strip()
                name = f"GPU {token}" if token else ""
            if name:
                out[vis] = name
    return out


def _condition_items(result: dict, mem: dict) -> list[tuple[str, str]]:
    """이 계획이 어떤 조건으로 계산됐는지 (항목, 값) 목록으로."""
    result = result if isinstance(result, dict) else {}
    mem = mem if isinstance(mem, dict) else {}
    items: list[tuple[str, str]] = []
    model = str(result.get("model") or "").strip()
    if model:
        items.append(("모델", model))
    arch = str(result.get("arch") or "").strip()
    if arch:
        items.append(("아키텍처", arch))
    kv = str(mem.get("kv") or result.get("community_kv") or "").strip()
    if kv:
        items.append(("KV 형식", kv))
    ctx = _fmt_ctx(mem.get("context"))
    items.append(("계획된 컨텍스트", ctx if ctx != "-" else "기본값 사용"))
    items.append(("GPU 모드", _mode_label(str(result.get("mode") or ""))))
    names = _gpu_names(result)
    items.append(("사용 GPU", " · ".join(names) if names else str(result.get("devices") or "-")))
    shares = [s for s in (result.get("shares") or [])
              if isinstance(s, (int, float)) and not isinstance(s, bool)]
    if len(shares) > 1:
        items.append(("GPU 비율", " : ".join(f"{s * 100:.0f}%" for s in shares)))
    return items


def _card_rows(card: dict) -> list[tuple[str, str, str]]:
    """한 카드의 메모리 구성 → (항목, 값, 설명) 목록. 0인 항목은 생략한다."""
    card = card if isinstance(card, dict) else {}
    rows: list[tuple[str, str, str]] = []
    weights = _num(card.get("weights"))
    if weights > 0:
        rows.append(("가중치(모델 본체)", _fmt_bytes(weights),
                     "모델의 가중치와 int8·FP8 사본, head·drafter 등이 함께 들어간 양입니다."))
    kv = card.get("kv") if isinstance(card.get("kv"), dict) else {}
    kv_bytes = _num(kv.get("bytes"))
    if kv_bytes > 0:
        val = _fmt_bytes(kv_bytes)
        full = _num(kv.get("full"))
        if full > kv_bytes:
            val += f" → 최대 {_fmt_bytes(full)}"
        rows.append(("KV 캐시(대화 기억)", val,
                     "대화를 기억하는 영역으로 대화가 길어질수록 늘어납니다.\n"
                     "'→ 최대'는 컨텍스트를 전부 쓸 때의 크기입니다."))
    exp = card.get("experts") if isinstance(card.get("experts"), dict) else {}
    exp_bytes = _num(exp.get("bytes"))
    if exp_bytes > 0:
        val = _fmt_bytes(exp_bytes)
        count = int(_num(exp.get("count")))
        if count > 0:
            val += f" · {count:,}개"
        share = _num(exp.get("share"))
        if 0 < share < 1:
            val += f" (전체의 {share * 100:.0f}%)"
        rows.append(("전문가(Expert)", val,
                     "MoE 모델의 전문가 네트워크입니다. 카드에 얼마나 들어가는지가 RAM 사용을 좌우합니다."))
    workspace = _num(card.get("workspace"))
    if workspace > 0:
        rows.append(("작업 버퍼", _fmt_bytes(workspace),
                     "프롬프트를 처리하고 답을 만들 때 쓰는 임시 버퍼입니다."))
    runtime = _num(card.get("runtime"))
    if runtime > 0:
        rows.append(("런타임(시스템)", _fmt_bytes(runtime),
                     "CUDA 그래프·런타임이 쓰는 메모리와 첫 요청에 더해지는 양입니다."))
    vision = _num(card.get("vision"))
    if vision > 0:
        rows.append(("이미지 인코더", _fmt_bytes(vision),
                     "--vision(이미지 읽기)을 켤 때 필요한 인코더입니다."))
    reserve = _num(card.get("reserve"))
    if reserve > 0:
        rows.append(("비워 둠(예비)", _fmt_bytes(reserve),
                     "시작이 남겨 두는 여유 공간입니다(--vram-reserve-mib 등)."))
    return rows


def _host_rows(host: dict) -> list[tuple[str, str, str]]:
    """호스트(RAM) 사용 → (항목, 값, 설명) 목록. 0인 항목은 생략한다."""
    host = host if isinstance(host, dict) else {}
    rows: list[tuple[str, str, str]] = []
    experts = _num(host.get("experts"))
    expert_bytes = _num(host.get("expert_bytes"))
    if experts > 0:
        rows.append(("RAM에서 처리하는 전문가", f"{int(experts):,}개 · {_fmt_bytes(expert_bytes)}",
                     "GPU에 다 안 들어간 전문가입니다. CPU가 RAM에서 읽어 처리합니다."))
    elif expert_bytes > 0:
        rows.append(("전문가용 RAM(고정 복사본)", _fmt_bytes(expert_bytes),
                     "전문가 전체를 담는 페이지 고정 복사본입니다(qwen4exp 등)."))
    ple_mode = str(host.get("ple_mode") or "").strip()
    ple = _num(host.get("ple"))
    if ple_mode or ple > 0:
        where = "RAM에 올림(ram)" if ple_mode == "ram" else "디스크에서 직접 읽음(direct)"
        rows.append(("n-gram 표(PLE)", where + (f" · {_fmt_bytes(ple)}" if ple > 0 else ""),
                     "문장을 이어 쓰는 보조 표(n-gram)를 어디에 두는지와 그 크기입니다."))
    pinned = _num(host.get("pinned"))
    if pinned > 0:
        rows.append(("기타 고정 버퍼", _fmt_bytes(pinned),
                     "토큰 임베딩·코드북 등 페이지 고정 RAM입니다."))
    pageable = _num(host.get("pageable"))
    if pageable > 0:
        rows.append(("일반 버퍼", _fmt_bytes(pageable),
                     "보통 방식으로 쓰는 RAM입니다."))
    total = _num(host.get("total"))
    if total > 0:
        rows.append(("시작에 쓰는 RAM 합계", _fmt_bytes(total),
                     "위 항목들의 합계입니다."))
    available = _num(host.get("available"))
    if available > 0:
        rows.append(("시작 전 가용 RAM", _fmt_bytes(available),
                     "지금 다른 프로그램이 쓰고 남은 RAM입니다."))
    return rows


def format_gpu_plan_text(result: dict) -> str:
    """대화상자에 보이는 내용을 텍스트로 옮긴다(복사용). 해석할 게 없으면 ""."""
    result = result if isinstance(result, dict) else {}
    mem = result.get("memory")
    mem = mem if isinstance(mem, dict) else {}
    info = _verdict_info(result)
    if info["key"] == "unknown":
        # 해석에 실패한 결과는 요약할 내용이 없다. 복사 버튼이 원문 JSON만 담게 한다.
        return ""
    lines = [f"[메모리 계획] {info['label']}", info["desc"], ""]
    lines.append("■ 계산 조건")
    for k, v in _condition_items(result, mem):
        lines.append(f"  {k}: {v}")
    if mem:
        for card in (mem.get("cards") or []):
            if not isinstance(card, dict):
                continue
            names = _card_names(result)
            vis = card.get("visible")
            try:
                vis_i = int(vis)
            except (TypeError, ValueError):
                vis_i = -1
            title = f"GPU {vis} {names.get(vis_i, '')}".strip()
            lines += ["", f"■ {title} ({_role_label(str(card.get('role') or ''))})"]
            total, used = _num(card.get("total")), _num(card.get("used"))
            if total > 0:
                lines.append(f"  사용량: {_fmt_bytes(used)} / {_fmt_bytes(total)}"
                             f" ({used / total * 100:.0f}%)")
            for k, v, _tip in _card_rows(card):
                lines.append(f"  · {k}: {v}")
        host = mem.get("host")
        if isinstance(host, dict) and _host_rows(host):
            lines += ["", "■ RAM(시스템 메모리)"]
            for k, v, _tip in _host_rows(host):
                lines.append(f"  · {k}: {v}")
        lc = mem.get("largest_context")
        if isinstance(lc, dict) and lc:
            lines += ["", "■ KV 형식별 최대 컨텍스트"]
            for fmt, v in lc.items():
                v = v if isinstance(v, dict) else {}
                starts = _fmt_ctx(v.get("starts"))
                fits = _fmt_ctx(v.get("fits"))
                lines.append(f"  {fmt}: 시작 최대 {starts if starts != '-' else '불가'}"
                             f" / 전부 적재 최대 {fits if fits != '-' else '불가'}")
    why = str(mem.get("why") or "").strip()
    if not why:
        why = str(result.get("error") or "").strip()
    if why:
        lines += ["", f"부족한 이유: {why}"]
    notes = [str(n).strip() for n in (result.get("notes") or []) if str(n).strip()]
    if notes:
        lines += ["", "■ 엔진 참고 메시지"]
        lines += [f"  · {n}" for n in notes]
    warning = str(result.get("warning") or "").strip()
    if warning:
        lines += ["", f"⚠ {warning}"]
    return "\n".join(lines)


# -- 대화상자 ----------------------------------------------------------------

def _bar_color(ratio: float) -> str:
    """사용률에 따른 게이지 색(80% 미만 초록, 95% 미만 노랑, 이상 빨강)."""
    if ratio < 0.8:
        return "#16A34A"
    if ratio < 0.95:
        return "#D97706"
    return "#DC2626"


def _copy_icon() -> QIcon:
    """복사 아이콘(겹친 종이 두 장). 표준 픽스맵에는 복사 모양이 없어 직접 그린다."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#475569"), 2.4)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(7, 5, 14, 18, 3, 3)          # 뒤 종이
    p.setBrush(QColor("#FFFFFF"))                   # 앞 종이가 뒤 종이를 가린다
    p.drawRoundedRect(11, 9, 14, 18, 3, 3)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(14, 14, 22, 14)
    p.drawLine(14, 18, 22, 18)
    p.end()
    return QIcon(pm)


class GpuPlanDialog(QDialog):
    """--gpu-plan JSON을 초보자용으로 풀어 보여주는 대화상자.

    위쪽부터 판정 배지 → 계산 조건 → GPU 카드별 사용량 → RAM → KV 형식별 최대
    컨텍스트 → 접을 수 있는 원문 JSON 순서다. 항목 이름에 마우스를 올리면 설명이
    나오고, 복사 버튼은 초보자용 요약과 원문 JSON을 함께 클립보드에 담는다.
    """

    def __init__(self, result: dict, parent=None):
        super().__init__(parent)
        self._result = result if isinstance(result, dict) else {}
        self._raw_box: QPlainTextEdit | None = None
        self.setWindowTitle("메모리 계획 미리보기 (--gpu-plan)")
        self.resize(880, 680)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 12)
        outer.setSpacing(10)
        outer.addWidget(self._make_verdict_banner())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self._fill_content(lay)
        lay.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        outer.addLayout(self._make_bottom_row())

    # -- 만들기 도우미 -------------------------------------------------------
    def _card_frame(self, title: str = "") -> tuple[QFrame, QVBoxLayout]:
        """흰 카드 프레임(기존 headerCard 스타일)과 그 안의 세로 배치를 만든다."""
        frame = QFrame()
        frame.setObjectName("headerCard")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        if title:
            t = QLabel(title)
            t.setProperty("strong", "true")
            lay.addWidget(t)
        return frame, lay

    def _key_value_row(self, label: str, value: str, tip: str = "") -> QHBoxLayout:
        """'항목 .... 값' 한 줄. 항목에 설명(tip)을 툴팁으로 단다."""
        row = QHBoxLayout()
        row.setSpacing(8)
        name_l = QLabel("· " + label)
        if tip:
            name_l.setToolTip(tip)
        val_l = QLabel(value)
        val_l.setProperty("strong", "true")
        val_l.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val_l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if tip:
            val_l.setToolTip(tip)
        row.addWidget(name_l)
        row.addStretch(1)
        row.addWidget(val_l)
        return row

    # -- 위젯 구성 -----------------------------------------------------------
    def _make_verdict_banner(self) -> QFrame:
        """맨 위 판정 배지 + 초보자용 설명(+부족한 이유) 카드."""
        card = QFrame()
        card.setObjectName("headerCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        info = _verdict_info(self._result)
        row = QHBoxLayout()
        badge = QLabel(info["label"])
        badge.setObjectName("serverBadge")
        badge.setProperty("state", info["state"])
        # ID 스타일의 10pt보다 크게 강조한다(위젯 스타일시트가 앱 스타일시트를 이긴다).
        badge.setStyleSheet("font-size: 13pt; padding: 6px 14px;")
        row.addWidget(badge)
        row.addStretch(1)
        lay.addLayout(row)
        desc = QLabel(info["desc"])
        desc.setWordWrap(True)
        lay.addWidget(desc)
        mem = self._result.get("memory")
        why = str(mem.get("why") or "").strip() if isinstance(mem, dict) else ""
        if not why:
            why = str(self._result.get("error") or "").strip()
        if why:
            line = QLabel("부족한 이유: " + why)
            line.setWordWrap(True)
            line.setProperty("error", "true")
            lay.addWidget(line)
        return card

    def _fill_content(self, lay: QVBoxLayout):
        """스크롤 영역 안의 카드들을 순서대로 채운다."""
        result = self._result
        mem = result.get("memory")
        mem = mem if isinstance(mem, dict) else {}
        self._add_conditions(lay, result, mem)
        self._add_messages(lay, result)
        names = _card_names(result)
        for card in (mem.get("cards") or []):
            if isinstance(card, dict):
                self._add_gpu_card(lay, card, names)
        host = mem.get("host")
        if isinstance(host, dict):
            self._add_host_card(lay, host)
        self._add_largest_context(lay, mem)
        self._add_raw_section(lay, result)

    def _add_conditions(self, lay: QVBoxLayout, result: dict, mem: dict):
        items = _condition_items(result, mem)
        if not items:
            return
        frame, inner = self._card_frame("이 계획의 조건")
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        for i, (k, v) in enumerate(items):
            kl = QLabel(k)
            kl.setProperty("sectionHint", "true")
            vl = QLabel(str(v))
            vl.setProperty("strong", "true")
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(kl, i // 3, (i % 3) * 2)
            grid.addWidget(vl, i // 3, (i % 3) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(5, 1)
        inner.addLayout(grid)
        lay.addWidget(frame)

    def _add_messages(self, lay: QVBoxLayout, result: dict):
        """엔진의 참고 메시지(notes)와 경고(warning)를 목록으로."""
        notes = [str(n).strip() for n in (result.get("notes") or []) if str(n).strip()]
        warning = str(result.get("warning") or "").strip()
        if not notes and not warning:
            return
        frame, inner = self._card_frame("엔진 참고 메시지")
        for n in notes:
            l = QLabel("· " + n)
            l.setWordWrap(True)
            inner.addWidget(l)
        if warning:
            w = QLabel("⚠ " + warning)
            w.setWordWrap(True)
            w.setStyleSheet("color:#92400E; background:#FEF3C7; border:1px solid #FCD34D;"
                            "border-radius:6px; padding:6px;")
            inner.addWidget(w)
        lay.addWidget(frame)

    def _add_gpu_card(self, lay: QVBoxLayout, card: dict, names: dict[int, str]):
        """GPU 한 장의 사용량 게이지와 구성 항목 카드."""
        vis = card.get("visible")
        try:
            vis_i = int(vis)
        except (TypeError, ValueError):
            vis_i = -1
        name = names.get(vis_i, f"GPU {vis}")
        frame, inner = self._card_frame()
        head = QHBoxLayout()
        title = QLabel(f"GPU {vis} · {name}")
        title.setProperty("strong", "true")
        role_l = QLabel(_role_label(str(card.get("role") or "")))
        role_l.setProperty("chip", "true")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(role_l)
        inner.addLayout(head)

        total, used = _num(card.get("total")), _num(card.get("used"))
        if total > 0:
            ratio = used / total
            row = QHBoxLayout()
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(min(100, round(ratio * 100)))
            bar.setFormat(f"{ratio * 100:.0f}%")
            bar.setFixedHeight(18)
            bar.setStyleSheet(
                "QProgressBar { background:#EEF2F7; border:1px solid #E2E8F0;"
                "border-radius:6px; color:#334155; font-weight:600; font-size:9pt;"
                "text-align:center; }"
                f"QProgressBar::chunk {{ background:{_bar_color(ratio)}; border-radius:5px; }}")
            val = QLabel(f"{_fmt_bytes(used)} / {_fmt_bytes(total)}")
            val.setProperty("strong", "true")
            row.addWidget(bar, 1)
            row.addWidget(val)
            inner.addLayout(row)

        for label, value, tip in _card_rows(card):
            inner.addLayout(self._key_value_row(label, value, tip))
        lay.addWidget(frame)

    def _add_host_card(self, lay: QVBoxLayout, host: dict):
        rows = _host_rows(host)
        if not rows:
            return
        frame, inner = self._card_frame("RAM(시스템 메모리)")
        host = host if isinstance(host, dict) else {}
        total, available = _num(host.get("total")), _num(host.get("available"))
        if available > 0:
            # VRAM 카드와 같은 형태의 게이지로 "시작에 쓰는 RAM / 지금 가용 RAM"을 보여준다.
            ratio = total / available
            row = QHBoxLayout()
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(min(100, round(ratio * 100)))
            bar.setFormat(f"{ratio * 100:.0f}%")
            bar.setFixedHeight(18)
            bar.setStyleSheet(
                "QProgressBar { background:#EEF2F7; border:1px solid #E2E8F0;"
                "border-radius:6px; color:#334155; font-weight:600; font-size:9pt;"
                "text-align:center; }"
                f"QProgressBar::chunk {{ background:{_bar_color(ratio)}; border-radius:5px; }}")
            val = QLabel(f"{_fmt_bytes(total)} / {_fmt_bytes(available)}")
            val.setProperty("strong", "true")
            val.setToolTip("왼쪽은 이 시작이 쓰는 RAM 합계, 오른쪽은 시작 전 남아 있던 RAM입니다.")
            row.addWidget(bar, 1)
            row.addWidget(val)
            inner.addLayout(row)
        for label, value, tip in rows:
            inner.addLayout(self._key_value_row(label, value, tip))
        lay.addWidget(frame)

    def _add_largest_context(self, lay: QVBoxLayout, mem: dict):
        """KV 형식별 최대 컨텍스트 표. 없는 버전이면 카드 자체를 생략한다."""
        lc = mem.get("largest_context")
        if not isinstance(lc, dict) or not lc:
            return
        frame, inner = self._card_frame("KV 형식별 최대 컨텍스트")
        hint = QLabel(
            "같은 모델을 다른 KV 형식으로 시작하면 어디까지 컨텍스트를 늘릴 수 있는지입니다.\n"
            "'시작 가능'은 일단 시작되는 최대치, '전부 적재'는 전문가까지 전부 GPU에 올라가는 최대치입니다.")
        hint.setProperty("sectionHint", "true")
        hint.setWordWrap(True)
        inner.addWidget(hint)
        planned = str(mem.get("kv") or "")
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        for col, head in enumerate(("KV 형식", "시작 가능 최대", "전부 적재 최대")):
            h = QLabel(head)
            h.setProperty("strong", "true")
            grid.addWidget(h, 0, col)
        for r, (fmt, v) in enumerate(lc.items(), start=1):
            v = v if isinstance(v, dict) else {}
            label = str(fmt) + (" (이 계획)" if str(fmt) == planned else "")
            starts = _fmt_ctx(v.get("starts"))
            fits = _fmt_ctx(v.get("fits"))
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(QLabel(starts if starts != "-" else "불가"), r, 1)
            grid.addWidget(QLabel(fits if fits != "-" else "불가"), r, 2)
        inner.addLayout(grid)
        lay.addWidget(frame)

    def _add_raw_section(self, lay: QVBoxLayout, result: dict):
        """접을 수 있는 원문 JSON(기존 대화상자가 보여주던 것과 같은 내용)."""
        body = {k: v for k, v in result.items() if k not in ("exit_code", "stderr")}
        text = json.dumps(body, ensure_ascii=False, indent=2) if body else "(출력 없음)"
        err = str(result.get("stderr") or "").strip()
        if err:
            text += "\n\n[오류 출력]\n" + err
        toggle = QPushButton("원문 JSON 보기")
        toggle.setProperty("flat", "true")
        toggle.setCheckable(True)
        toggle.setToolTip("엔진이 내려준 결과를 그대로 보여줍니다.")
        self._raw_box = QPlainTextEdit()
        self._raw_box.setReadOnly(True)
        self._raw_box.setPlainText(text)
        self._raw_box.setMaximumHeight(220)
        self._raw_box.setVisible(False)
        toggle.toggled.connect(self._raw_box.setVisible)
        toggle.toggled.connect(
            lambda on: toggle.setText("원문 JSON 숨기기" if on else "원문 JSON 보기"))
        lay.addWidget(toggle)
        lay.addWidget(self._raw_box)

    def _make_bottom_row(self) -> QHBoxLayout:
        """아래쪽 안내 문구와 복사·닫기 아이콘 버튼(30×30 통일)."""
        row = QHBoxLayout()
        hint = QLabel("항목에 마우스를 올리면 자세한 설명이 나옵니다.")
        hint.setProperty("sectionHint", "true")
        row.addWidget(hint)
        row.addStretch(1)
        copy_btn = QPushButton()
        copy_btn.setProperty("flat", "true")
        copy_btn.setIcon(_copy_icon())
        copy_btn.setAccessibleName("결과 복사")
        copy_btn.setToolTip("결과를 클립보드에 복사합니다(초보자용 요약 + 원문 JSON).")
        copy_btn.setFixedSize(30, 30)
        copy_btn.clicked.connect(self._copy_result)
        row.addWidget(copy_btn)
        close_btn = QPushButton()
        close_btn.setProperty("flat", "true")
        _set_button_icon(close_btn, QStyle.StandardPixmap.SP_DialogCloseButton,
                         "닫기", icon_only=True)
        close_btn.clicked.connect(self.reject)
        row.addWidget(close_btn)
        return row

    # -- 동작 ----------------------------------------------------------------
    def _copy_result(self):
        """초보자용 요약(+원문 JSON)을 클립보드에 담는다."""
        text = format_gpu_plan_text(self._result)
        raw = self._raw_box.toPlainText() if self._raw_box is not None else ""
        if raw.strip() and raw.strip() != "(출력 없음)":
            text = (text + "\n\n--- 원문 JSON ---\n" + raw) if text else raw
        QApplication.clipboard().setText(text)

    def keyPressEvent(self, event):  # noqa: N802 - Qt 명명 규칙
        """Esc로 닫기(아이콘 버튼만 있어도 키보드로 끌 수 있게)."""
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)
