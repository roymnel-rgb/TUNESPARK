"""Tablet / touch support: detection, bigger controls, and the narrow (portrait) layout."""
from __future__ import annotations

from PySide6.QtGui import QPointingDevice

from . import roll
from . import theme as T

TOUCH_QSS = """
* { font-size: 15px; }
QPushButton { min-height: 26px; padding: 7px 12px; }
QPushButton#step { padding: 10px 12px; }
QComboBox { min-height: 28px; padding: 6px 10px; }
QSpinBox { min-height: 28px; }
QCheckBox { spacing: 10px; min-height: 30px; }
QCheckBox::indicator { width: 26px; height: 26px; }
QSlider::groove:horizontal { height: 10px; }
QSlider::handle:horizontal { width: 30px; height: 30px; margin: -11px 0; border-radius: 15px; }
QScrollBar:vertical { width: 24px; }
QScrollBar:horizontal { height: 24px; }
QListWidget::item { min-height: 34px; }
"""


def detect_touch() -> bool:
    try:
        return any(d.type() == QPointingDevice.DeviceType.TouchScreen for d in QPointingDevice.devices())
    except Exception:
        return False


def stylesheet(on: bool) -> str:
    return T.STYLE + (TOUCH_QSS if on else "")


def apply(window, on: bool):
    """Switch the whole app between mouse and touch sizing."""
    from PySide6.QtWidgets import QApplication
    QApplication.instance().setStyleSheet(stylesheet(on))
    roll.set_touch_metrics(on)
    window.roll.viewport().update()
    window.roll._update_scroll()
    window.screen_keys.set_touch(on)
    window.learn.keys.setFixedHeight(150 if on else 120)


def narrow_layout(window, narrow: bool):
    """Portrait / small screens: stack the roll above the panel instead of side by side."""
    from PySide6.QtCore import Qt
    sp = window.split
    if narrow:
        sp.setOrientation(Qt.Vertical)
        window.side_panel.setMinimumWidth(0)
        window.side_panel.setMaximumWidth(16777215)
        sp.setSizes([700, 330])
    else:
        sp.setOrientation(Qt.Horizontal)
        window.side_panel.setMinimumWidth(440)
        window.side_panel.setMaximumWidth(560)
        sp.setSizes([860, 500])
    window.progress.setVisible(not narrow)
    window.progress_label.setVisible(not narrow)
