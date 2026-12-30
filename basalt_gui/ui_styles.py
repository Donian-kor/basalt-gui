"""Basalt 설정 도우미 - Qt 스타일시트와 디자인 토큰."""


# 디자인 토큰(pyside6-gui-design): 라이트 테마, 대비 4.5:1 이상
C_PRIMARY = "#4F46E5"
C_BACKGROUND = "#F5F7FB"
C_CARD = "#FFFFFF"
C_TEXT = "#0F172A"
C_MUTED = "#64748B"
C_BORDER = "#E2E8F0"
STYLESHEET = f"""
QWidget {{
    font-family: "Segoe UI", "Malgun Gothic", sans-serif;
    font-size: 11pt;
    color: #1E293B;
}}
QMainWindow, QDialog {{ background-color: {C_BACKGROUND}; }}
QWidget#statusPage, QWidget#dashboardViewport, QWidget#dashboardContent,
QScrollArea#statusScroll, QScrollArea#statusScroll > QWidget > QWidget {{
    background-color: {C_BACKGROUND};
}}
QLabel, QCheckBox {{ background: transparent; }}
QLabel[hint="true"] {{ color: #64748B; }}
QLabel[error="true"] {{ color: #B91C1C; font-weight: 600; }}
QLabel[title="true"] {{ font-size: 18pt; font-weight: 700; color: #0F172A; }}
QLabel[strong="true"] {{ font-weight: 600; color: #0F172A; }}
QFrame#headerCard, QFrame#bannerCard {{
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    background-color: #FFFFFF;
}}
QFrame#bannerCard {{ background-color: #EFF6FF; border-color: #BFDBFE; }}
QLabel#serverBadge {{
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 10pt;
    font-weight: 700;
}}
QLabel#serverBadge[state="ok"] {{
    color: #166534; background-color: #DCFCE7; border: 1px solid #86EFAC;
}}
QLabel#serverBadge[state="down"] {{
    color: #991B1B; background-color: #FEE2E2; border: 1px solid #FCA5A5;
}}
QLabel#serverBadge[state="checking"] {{
    color: #92400E; background-color: #FEF3C7; border: 1px solid #FCD34D;
}}
QLabel#serverUptime {{
    color: #475569;
    font-size: 10pt;
    font-weight: 600;
}}
QLabel[heroModel="true"] {{ color: #0F172A; font-size: 14pt; font-weight: 700; }}
QLabel[heroHint="true"] {{ color: #64748B; font-size: 10pt; }}
QLabel#connBadge {{
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 10pt;
    font-weight: 700;
}}
QLabel#connBadge[state="ok"] {{
    color: #166534; background-color: #DCFCE7; border: 1px solid #86EFAC;
}}
QLabel#connBadge[state="checking"] {{
    color: #92400E; background-color: #FEF3C7; border: 1px solid #FCD34D;
}}
QLabel#connBadge[state="down"] {{
    color: #991B1B; background-color: #FEE2E2; border: 1px solid #FCA5A5;
}}
QLineEdit[heroInput="true"] {{
    color: #0F172A; background-color: #FFFFFF; border: 1px solid #CBD5E1;
}}
QLineEdit[heroInput="true"]:focus {{ border: 2px solid {C_PRIMARY}; }}
QTabWidget::pane {{
    border: 1px solid #DCE3EC;
    border-radius: 8px;
    background-color: #F8FAFC;
    top: -1px;
}}
QTabBar::tab {{
    background: #E2E8F0;
    color: #475569;
    border: 1px solid transparent;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 9px 18px;
    margin-right: 4px;
    min-width: 92px;
    font-weight: 600;
}}
QTabBar::tab:hover {{ background: #DBEAFE; color: #1D4ED8; }}
QTabBar::tab:selected {{
    background: #FFFFFF;
    color: {C_PRIMARY};
    border-color: #CBD5E1;
}}
QGroupBox {{
    border: 1px solid #E8EEF5;
    border-radius: 9px;
    margin-top: 12px;
    padding-top: 10px;
    background-color: #FFFFFF;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #334155;
    background-color: #F8FAFC;
}}
/* 설정 카드: 제목이 아래 설명·항목과 겹치지 않게 제목 전용 여백을 확보한다. */
QGroupBox[settingsCard="true"] {{
    margin-top: 22px;
    padding-top: 8px;
}}
QGroupBox[settingsCard="true"]::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 4px;
    color: #334155;
    font-weight: 700;
}}
QLabel[metricValue="true"] {{
    color: {C_TEXT};
    font-size: 14pt;
    font-weight: 700;
    padding: 0px 2px 4px 2px;
}}
/* KPI: 얇은 컬러 액센트와 보조 설명으로 네 지표를 빠르게 구분 */
QFrame[kpiCard="true"] {{
    background-color: {C_CARD};
    border: 1px solid #E8EEF5;
    border-top: 3px solid #4F46E5;
    border-radius: 10px;
}}
QFrame[kpiCard="true"]:hover {{ border-color: #CBD5E1; }}
QFrame[kpiCard="true"][tone="sky"] {{ border-top-color: #0284C7; }}
QFrame[kpiCard="true"][tone="slate"] {{ border-top-color: #64748B; }}
QFrame[kpiCard="true"][tone="green"] {{ border-top-color: #15803D; }}
QFrame[kpiCard="true"][tone="cyan"] {{ border-top-color: #0891B2; }}
QFrame[kpiCard="true"][tone="violet"] {{ border-top-color: #7C3AED; }}
QFrame[kpiCard="true"][tone="amber"] {{ border-top-color: #D97706; }}
QLabel[kpiTitle="true"] {{ color: #334155; font-size: 10pt; font-weight: 700; }}
QLabel[kpiCaption="true"] {{ color: {C_MUTED}; font-size: 9pt; }}
QLabel[kpiMarker="true"] {{ color: #4F46E5; font-size: 9pt; }}
QLabel[kpiMarker="true"][tone="sky"] {{ color: #0284C7; }}
QLabel[kpiMarker="true"][tone="slate"] {{ color: #64748B; }}
QLabel[kpiMarker="true"][tone="green"] {{ color: #15803D; }}
QLabel[kpiMarker="true"][tone="cyan"] {{ color: #0891B2; }}
QLabel[kpiMarker="true"][tone="violet"] {{ color: #7C3AED; }}
QLabel[kpiMarker="true"][tone="amber"] {{ color: #D97706; }}
QLabel[kpiValue="true"] {{
    color: {C_TEXT}; font-size: 22pt; font-weight: 800; padding: 1px 0px;
}}
/* 보조 지표 스트립(첫토큰·컨텍스트·활성 슬롯·대기열) */
/* Stitch Light 상태 헤더/표 카드 */
QFrame[dashboardHeader="true"] {{
    background-color: #FFFFFF;
    border: 1px solid #E8EEF5;
    border-radius: 12px;
}}
QFrame[tableCard="true"] {{
    background-color: #FFFFFF;
    border: 1px solid #E8EEF5;
    border-radius: 10px;
}}
QLabel[chip="true"] {{
    background-color: #F1F5F9;
    border: 1px solid #E8EEF5;
    border-radius: 6px;
    padding: 2px 8px;
    color: #334155;
    font-size: 9pt;
    font-weight: 600;
}}
QLabel[sectionHint="true"] {{ color: #64748B; font-size: 9pt; }}
QPushButton[dangerOutline="true"] {{
    background-color: #FFFFFF; color: #B91C1C; border: 1px solid #FCA5A5;
}}
QPushButton[dangerOutline="true"]:hover {{
    background-color: #FEF2F2; border-color: #F87171;
}}
QPushButton[dangerOutline="true"]:disabled {{
    background-color: #F8FAFC; color: #94A3B8; border-color: #E2E8F0;
}}
QFrame[divider="true"] {{ background-color: #E2E8F0; border: none; }}
QFrame[summaryStrip="true"] {{
    background-color: #FFFFFF;
    border: 1px solid #E8EEF5;
    border-radius: 10px;
}}
QLabel[summaryLabel="true"] {{ color: #64748B; font-size: 9pt; font-weight: 600; }}
QLabel[summaryValue="true"] {{ color: #0F172A; font-size: 13pt; font-weight: 700; }}
QLabel[summaryValue="true"][tone="amber"] {{ color: #B45309; }}
QLabel[summaryValue="true"][tone="red"] {{ color: #B91C1C; }}
QLabel[summaryGroup="true"] {{
    color: #94A3B8; font-size: 8pt; font-weight: 700; padding: 0px 0px 2px 0px;
}}
QProgressBar {{
    border: none; background-color: #E2E8F0; border-radius: 4px; height: 8px;
}}
QProgressBar::chunk {{ background-color: #4F46E5; border-radius: 4px; }}
QProgressBar[tone="primary"]::chunk {{ background-color: #4F46E5; }}
QProgressBar[tone="sky"]::chunk {{ background-color: #0284C7; }}
QProgressBar[tone="green"]::chunk {{ background-color: #15803D; }}
QProgressBar[tone="amber"]::chunk {{ background-color: #D97706; }}
QProgressBar[tone="red"]::chunk {{ background-color: #DC2626; }}
QProgressBar[tone="violet"]::chunk {{ background-color: #7C3AED; }}
QProgressBar[tone="muted"]::chunk {{ background-color: #CBD5E1; }}
/* 대시보드 섹션 카드: 제목·힌트·내용을 카드 하나로 묶어 근접성 유지 */
QFrame[dashCard="true"] {{
    background-color: {C_CARD};
    border: 1px solid #E8EEF5;
    border-radius: 12px;
}}
QLabel[cardTitle="true"] {{ color: #0F172A; font-size: 11pt; font-weight: 700; }}
QLabel[cardHint="true"] {{ color: #64748B; font-size: 9pt; }}
/* 슬롯 타일: 표를 읽지 않아도 상태·컨텍스트가 한눈에 보임 */
QFrame[slotTile="true"] {{
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 9px;
}}
QLabel[slotName="true"] {{ color: #334155; font-size: 9pt; font-weight: 700; }}
QLabel[slotSpeed="true"] {{ color: #0F172A; font-size: 14pt; font-weight: 700; }}
QLabel[slotMeta="true"] {{ color: #64748B; font-size: 9pt; }}
QLabel[slotValue="true"] {{ color: #0F172A; font-size: 12pt; font-weight: 700; }}
QLabel[slotState="true"] {{
    border-radius: 8px; padding: 2px 8px; font-size: 8pt; font-weight: 700;
}}
QLabel[slotState="true"][tone="green"] {{ color: #166534; background-color: #DCFCE7; }}
QLabel[slotState="true"][tone="amber"] {{ color: #92400E; background-color: #FEF3C7; }}
QLabel[slotState="true"][tone="blue"] {{ color: #1E40AF; background-color: #DBEAFE; }}
QLabel[slotState="true"][tone="orange"] {{ color: #9A3412; background-color: #FFEDD5; }}
QLabel[slotState="true"][tone="violet"] {{ color: #6B21A8; background-color: #F3E8FF; }}
QLabel[slotState="true"][tone="slate"] {{ color: #475569; background-color: #F1F5F9; }}
/* 카드의 '항목: 값' 한 줄 — 값이 바로 옆에 붙고 크게 읽힌다 */
QLabel[cardLabel="true"] {{ color: #475569; font-size: 11pt; }}
QLabel[cardValue="true"] {{ color: #0F172A; font-size: 12pt; font-weight: 700; }}
/* 하드웨어 보드: 단일 GPU를 큰 카드로, CPU·RAM·디스크를 옆 타일로 */
QFrame[hwTile="true"] {{
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 9px;
}}
QLabel[hwTitle="true"] {{ color: #334155; font-size: 10pt; font-weight: 700; }}
QLabel[hwBig="true"] {{ color: #0F172A; font-size: 22pt; font-weight: 700; }}
QLabel[hwUnit="true"] {{ color: #64748B; font-size: 10pt; font-weight: 600; }}
QLabel[hwMeta="true"] {{ color: #64748B; font-size: 9pt; }}
QLabel[hwMetaStrong="true"] {{ color: #0F172A; font-size: 9pt; font-weight: 700; }}
QLabel[hwBadge="true"] {{
    border-radius: 8px; padding: 2px 8px; font-size: 8pt; font-weight: 700;
}}
QLabel[hwBadge="true"][tone="slate"] {{ color: #475569; background-color: #F1F5F9; }}
QLabel[hwBadge="true"][tone="amber"] {{ color: #92400E; background-color: #FEF3C7; }}
QLabel[hwBadge="true"][tone="red"] {{ color: #B91C1C; background-color: #FEE2E2; }}
QLabel[hwStatKey="true"] {{ color: #64748B; font-size: 9pt; }}
QLabel[hwStatValue="true"] {{ color: #334155; font-size: 9pt; font-weight: 600; }}
QFrame[statTile="true"] {{
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 9px;
}}
QLabel[statTitle="true"] {{ color: #64748B; font-size: 9pt; font-weight: 700; }}
QLabel[statValue="true"] {{ color: #0F172A; font-size: 12pt; font-weight: 700; }}
/* 최근 요청 요약 행: 표 대신 한 줄짜리 카드로 최신 요청을 읽는다 */
QFrame[reqRow="true"] {{
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}}
QLabel[reqId="true"] {{ color: #64748B; font-size: 8pt; font-weight: 700; }}
QLabel[reqPath="true"] {{ color: #334155; font-size: 9pt; }}
QLabel[reqPrimary="true"] {{ color: #0F172A; font-size: 10pt; font-weight: 700; }}
QLabel[reqMeta="true"] {{ color: #64748B; font-size: 9pt; }}
QPushButton {{
    background-color: {C_PRIMARY};
    color: white;
    border: 1px solid {C_PRIMARY};
    border-radius: 7px;
    padding: 5px 12px;
    min-height: 18px;
    font-weight: 600;
}}
QPushButton:hover {{ background-color: #4338CA; border-color: #4338CA; }}
QPushButton:pressed {{ background-color: #3730A3; border-color: #3730A3; }}
QPushButton:focus {{ border: 2px solid #60A5FA; }}
QPushButton:disabled {{ background-color: #CBD5E1; border-color: #CBD5E1; color: #64748B; }}
QPushButton[flat="true"] {{
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #CBD5E1;
    padding: 5px 11px;
}}
QPushButton[flat="true"]:hover {{ background-color: #F1F5F9; border-color: #94A3B8; }}
QPushButton[flat="true"]:pressed {{ background-color: #E2E8F0; }}
QPushButton[flat="true"]:disabled {{ background-color: #F1F5F9; color: #94A3B8; }}
QPushButton[flat="true"]:checked {{ background-color: #DBEAFE; color: #1D4ED8; border-color: #60A5FA; }}
QPushButton[danger="true"] {{ background-color: #DC2626; border-color: #DC2626; color: white; }}
QPushButton[danger="true"]:hover {{ background-color: #B91C1C; border-color: #B91C1C; }}
QPushButton[danger="true"]:disabled {{ background-color: #F1F5F9; border-color: #CBD5E1; color: #94A3B8; }}
QPushButton[recommend="true"] {{
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 7px;
    padding: 0px;
}}
QPushButton[recommend="true"]:hover {{ background-color: #DBEAFE; border-color: #60A5FA; }}
QPushButton[recommend="true"]:disabled {{ background-color: #F1F5F9; border-color: #E2E8F0; color: #94A3B8; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 4px 8px;
    min-height: 18px;
    background-color: #FFFFFF;
    selection-background-color: #BFDBFE;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: #94A3B8; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 2px solid {C_PRIMARY};
}}
/* 저장값과 달라진 필드: 한눈에 보이도록 연한 노랑 배경 + 주황 테두리 */
QLineEdit[changed="true"], QComboBox[changed="true"],
QSpinBox[changed="true"], QDoubleSpinBox[changed="true"] {{
    background-color: #FEF3C7;
    border: 2px solid #D97706;
    color: #92400E;
}}
QLabel[changed="true"] {{ color: #92400E; font-weight: 700; }}
QCheckBox[changed="true"] {{ color: #92400E; font-weight: 700; }}
QCheckBox[changed="true"]::indicator {{ border: 2px solid #D97706; background-color: #FDE68A; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: #F1F5F9; color: #94A3B8;
}}
QComboBox::drop-down {{ border: none; width: 24px; }}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; height: 13px; }}
/* 스핀박스는 화살표(14+14px)가 들어갈 높이만 남기고 위아래 여백을 줄인다. */
QSpinBox, QDoubleSpinBox {{ padding: 2px 6px; }}
/* 설정 폼의 다단 압축 배치용 라벨: 좁은 칸에서도 한 줄에 들어가게 작게 그린다. */
QLabel[fieldLabel="true"] {{ font-size: 9pt; color: #475569; }}
/* 설정 폼의 다단 압축 배치용: 한 화면에 들어가도록 입력칸을 낮게 그린다. */
QLineEdit[compact="true"], QComboBox[compact="true"],
QSpinBox[compact="true"], QDoubleSpinBox[compact="true"] {{
    padding: 1px 5px;
    min-height: 15px;
    border-radius: 5px;
}}
QComboBox[compact="true"]::drop-down {{ width: 18px; }}
QTableWidget, QPlainTextEdit {{
    border: 1px solid #E8EEF5;
    border-radius: 6px;
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    gridline-color: #E8EDF3;
    selection-background-color: #DBEAFE;
    selection-color: #1E293B;
}}
QPlainTextEdit {{
    font-family: "Consolas", "Malgun Gothic", monospace;
    padding: 6px;
}}
QHeaderView::section {{
    background-color: #EEF2FF;
    color: #3730A3;
    border: none;
    border-right: 1px solid #E2E8F0;
    border-bottom: 1px solid #CBD5E1;
    padding: 6px 4px;
    font-weight: 700;
}}
QTableWidget::item {{ padding: 4px; }}
QTableWidget::item:hover {{ background-color: #F8FAFC; }}
QScrollArea {{ border: none; background: transparent; }}
/* 대시보드 카드: 흰 바탕 + 옅은 테두리 + 8px 여백으로 정돈된 느낌 */
QGroupBox[card="true"] {{
    border: 1px solid #E8EEF5;
    border-radius: 9px;
    background-color: #FFFFFF;
}}
QGroupBox[card="true"]::title {{
    color: #334155;
    background-color: {C_BACKGROUND};
    font-weight: 700;
}}
/* 미니 그래프: 카드 안에서 얌전하게(점선 placeholder는 sparkline이 직접 그린다) */
QWidget[sparkline="true"] {{
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}}
QPushButton[logFilter="true"] {{ border-radius: 9px; padding: 3px 12px; }}
QPushButton[logFilter="true"]:checked {{
    color: #FFFFFF; background-color: {C_PRIMARY}; border-color: {C_PRIMARY};
}}
/* 대시보드 섹션 구분선 */
QFrame[separator="true"] {{
    background-color: #E2E8F0;
    border: none;
}}
/* 상태/로그 스플리터 손잡이: 얇은 구분선, 잡으면 눈에 띄게 */
QSplitter::handle:vertical {{
    background: #E2E8F0;
    border-radius: 2px;
    margin: 2px 0;
}}
QSplitter::handle:vertical:hover {{
    background: #94A3B8;
}}
QScrollBar:vertical {{ width: 11px; background: #F1F5F9; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #94A3B8; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: #64748B; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar:horizontal {{ height: 11px; background: #F1F5F9; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #94A3B8; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
QStatusBar {{ background: #FFFFFF; border-top: 1px solid #E2E8F0; }}
QToolTip {{
    background-color: #0F172A; color: #FFFFFF; border: none; padding: 6px;
}}
"""
