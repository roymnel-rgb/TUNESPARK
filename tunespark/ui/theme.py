"""Colours and the application stylesheet."""
from PySide6.QtGui import QColor, QPalette

BG = "#12131c"
PANEL = "#1b1d2b"
PANEL2 = "#242739"
EDGE = "#31354d"
TEXT = "#eceef8"
MUTED = "#9aa0bd"
ACCENT = "#8b6cff"
ACCENT2 = "#2fe0b0"
GOLD = "#ffc83d"
WARN = "#ffb020"
DANGER = "#ff5d73"
GOOD = "#35d49a"
BLUE = "#6f9bff"


def qc(hexstr: str, alpha: int = 255) -> QColor:
    c = QColor(hexstr)
    c.setAlpha(alpha)
    return c


STYLE = f"""
* {{ font-family: "Inter", "Noto Sans", "Ubuntu", "Cantarell", "DejaVu Sans", sans-serif; font-size: 13px; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget {{ color: {TEXT}; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {EDGE}; padding: 6px; }}
QFrame#panel {{ background: {PANEL}; border-radius: 14px; }}
QFrame#card {{ background: {PANEL2}; border-radius: 12px; }}
QLabel#h1 {{ font-size: 22px; font-weight: 700; }}
QLabel#h2 {{ font-size: 16px; font-weight: 650; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#big {{ font-size: 30px; font-weight: 800; }}
QPushButton {{
    background: {PANEL2}; border: 1px solid {EDGE}; border-radius: 9px; padding: 8px 14px;
}}
QPushButton:hover {{ background: #2e3250; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: #3a3f63; }}
QPushButton:disabled {{ color: #666b88; background: #1d2030; }}
QPushButton#primary {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {ACCENT}, stop:1 #5b8cff);
    border: none; font-weight: 700; font-size: 15px; padding: 12px 18px; color: white;
}}
QPushButton#primary:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #a08aff, stop:1 #78a0ff); }}
QPushButton#fix {{ background: {GOOD}; color: #07261b; border: none; font-weight: 700; padding: 6px 12px; }}
QPushButton#fix:hover {{ background: #5be8b6; }}
QPushButton#tool:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 700; }}
QPushButton#step {{ background: transparent; border: none; border-radius: 10px; padding: 8px 12px; color: {MUTED}; font-weight: 600; }}
QPushButton#step:hover {{ background: {PANEL2}; color: {TEXT}; }}
QPushButton#step:checked {{ background: {PANEL2}; color: white; border-bottom: 3px solid {ACCENT}; }}
QPushButton#play {{ background: {ACCENT2}; color: #04251c; border: none; border-radius: 22px; font-size: 18px; font-weight: 800; min-width: 44px; min-height: 44px; max-width: 44px; max-height: 44px; padding: 0; }}
QPushButton#play:hover {{ background: #62f0c8; }}
QPushButton#vibe {{ text-align: left; padding: 10px 12px; background: {PANEL2}; }}
QPushButton#vibe:checked {{ border: 2px solid {ACCENT2}; background: #20304a; }}
QComboBox, QLineEdit, QSpinBox {{
    background: {PANEL2}; border: 1px solid {EDGE}; border-radius: 8px; padding: 6px 10px; min-height: 22px;
}}
QComboBox:hover, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {PANEL2}; selection-background-color: {ACCENT}; border: 1px solid {EDGE}; }}
QSlider::groove:horizontal {{ height: 6px; background: {EDGE}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {EDGE}; background: {PANEL2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT2}; border-color: {ACCENT2}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 12px; }}
QScrollBar::handle:vertical {{ background: {EDGE}; border-radius: 6px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; }}
QScrollBar::handle:horizontal {{ background: {EDGE}; border-radius: 6px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QListWidget {{ background: {PANEL}; border: 1px solid {EDGE}; border-radius: 10px; outline: 0; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {ACCENT}; color: white; }}
QListWidget::item:hover:!selected {{ background: {PANEL2}; }}
QMenuBar {{ background: {BG}; }}
QMenuBar::item:selected {{ background: {PANEL2}; }}
QMenu {{ background: {PANEL2}; border: 1px solid {EDGE}; padding: 6px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; }}
QProgressBar {{ background: {PANEL2}; border: none; border-radius: 6px; height: 10px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT2}; border-radius: 6px; }}
"""


def apply_theme(app) -> None:
    """Fusion style + dark palette + stylesheet (the palette makes un-styled widgets dark too)."""
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(BG))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(PANEL))
    pal.setColor(QPalette.AlternateBase, QColor(PANEL2))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor(PANEL2))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ToolTipBase, QColor(PANEL2))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    pal.setColor(QPalette.PlaceholderText, QColor(MUTED))
    app.setPalette(pal)
    app.setStyleSheet(STYLE)
