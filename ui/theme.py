"""Dark theme shared by the pet menu, settings dialog and message boxes.

Qt's Fusion style is used first so widgets do not inherit the bright native
Windows palette.  The stylesheet then adds the polished surfaces, accent color
and spacing that make the app feel like a product instead of a default script.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from core.paths import ASSETS_DIR

BACKGROUND = "#0F1117"
SURFACE = "#171A23"
SURFACE_RAISED = "#1C2030"
BORDER = "#272D3D"
TEXT = "#E7E9F2"
MUTED = "#9AA1B5"
ACCENT = "#7C5CFF"
ACCENT_SOFT = "#C7BFFF"
CHECK_ICON = (ASSETS_DIR / "icons" / "check.png").as_posix()

DARK_STYLESHEET = f"""
QDialog, QMessageBox {{
    background-color: {BACKGROUND};
}}
QLabel {{
    color: {TEXT};
    font-size: 13px;
}}
QLabel#Title {{
    color: #FFFFFF;
    font-size: 22px;
    font-weight: 700;
}}
QLabel#Subtitle {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#SectionTitle {{
    color: #B9BFD2;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#Hint {{
    color: #7F879D;
    font-size: 11px;
}}
QLabel#Value {{
    color: {ACCENT_SOFT};
    font-size: 12px;
    font-weight: 600;
}}
QFrame#Card {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QPushButton {{
    background-color: {SURFACE_RAISED};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 9px 18px;
    font-size: 13px;
}}
QPushButton:hover {{
    background-color: #252B3C;
}}
QPushButton:pressed {{
    background-color: #202534;
}}
QPushButton#PrimaryButton {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
    color: #FFFFFF;
    font-weight: 600;
}}
QPushButton#PrimaryButton:hover {{
    background-color: #8C70FF;
}}
QPushButton#GhostButton {{
    background-color: transparent;
    border: 1px solid {BORDER};
    color: {MUTED};
}}
QPushButton#GhostButton:hover {{
    color: {TEXT};
    border-color: #3A4155;
}}
QCheckBox {{
    color: {TEXT};
    font-size: 13px;
    spacing: 10px;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid #353C50;
    background-color: #12151D;
}}
QCheckBox::indicator:hover {{
    border-color: {ACCENT};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    image: url("{CHECK_ICON}");
}}
QSlider {{
    min-height: 20px;
}}
QSlider::groove:horizontal {{
    height: 5px;
    border-radius: 3px;
    background-color: #2A3040;
}}
QSlider::sub-page:horizontal {{
    background-color: {ACCENT};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -7px 0;
    border-radius: 9px;
    background-color: #F4F1FF;
    border: 2px solid {ACCENT};
}}
QMenu {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 26px 7px 12px;
    border-radius: 6px;
    color: {TEXT};
    font-size: 13px;
}}
QMenu::item:selected {{
    background-color: #292344;
}}
QMenu::item:disabled {{
    color: #5F6678;
}}
QMenu::separator {{
    height: 1px;
    background-color: #2A3040;
    margin: 6px 10px;
}}
QToolTip {{
    background-color: {SURFACE_RAISED};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 6px;
}}
QMainWindow, QWidget#AppRoot {{
    background-color: {BACKGROUND};
}}
QStackedWidget, QWidget#PageContent {{
    background-color: transparent;
}}
QFrame#Sidebar {{
    background-color: #0B0E14;
    border-right: 1px solid {BORDER};
}}
QLabel#Wordmark {{
    color: #FFFFFF;
    font-size: 17px;
    font-weight: 700;
}}
QLabel#SidebarCaption {{
    color: #6E768C;
    font-size: 10px;
    letter-spacing: 1px;
}}
QLabel#Logo {{
    background-color: #171A23;
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QPushButton#NavButton {{
    background-color: transparent;
    border: none;
    border-radius: 9px;
    color: {MUTED};
    font-size: 13px;
    padding: 11px 14px;
    text-align: left;
}}
QPushButton#NavButton:hover {{
    background-color: #151925;
    color: {TEXT};
}}
QPushButton#NavButton:checked {{
    background-color: #241F3D;
    color: #FFFFFF;
    font-weight: 600;
}}
QLabel#PageTitle {{
    color: #FFFFFF;
    font-size: 28px;
    font-weight: 700;
}}
QLabel#PageSubtitle {{
    color: {MUTED};
    font-size: 13px;
}}
QLabel#SectionHeading {{
    color: #8E96AB;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QFrame#StatCard, QFrame#CharacterCard, QFrame#LibraryCard, QFrame#EmptyState {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QFrame#WarningCard {{
    background-color: #241D12;
    border: 1px solid #4A3A20;
    border-radius: 12px;
}}
QLabel#WarningText {{
    color: #E8C48B;
    font-size: 12px;
}}
QLabel#StatValue {{
    color: #FFFFFF;
    font-size: 28px;
    font-weight: 700;
}}
QLabel#StatLabel {{
    color: {MUTED};
    font-size: 11px;
}}
QLabel#CardTitle {{
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 600;
}}
QLabel#UniverseTag {{
    color: {ACCENT_SOFT};
    font-size: 11px;
}}
QLabel#Description {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#EmptyTitle {{
    color: #FFFFFF;
    font-size: 16px;
    font-weight: 600;
}}
QLabel#EmptyBody {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#PreviewBox {{
    background-color: #12151D;
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QLabel#PreviewBoxLarge {{
    background-color: #12151D;
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QLabel#StatusPill {{
    background-color: #232838;
    color: #8E96AB;
    border-radius: 9px;
    font-size: 10px;
    font-weight: 600;
    padding: 3px 9px;
}}
QLabel#StatusPill[active="true"] {{
    background-color: #1C2C23;
    color: #7FE0A3;
}}
QPushButton#SmallButton {{
    padding: 6px 12px;
    font-size: 12px;
    border-radius: 7px;
}}
QPushButton#SmallPrimary {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
    color: #FFFFFF;
    font-size: 12px;
    font-weight: 600;
    padding: 6px 12px;
    border-radius: 7px;
}}
QPushButton#SmallPrimary:hover {{
    background-color: #8C70FF;
}}
QPushButton#DangerButton {{
    background-color: transparent;
    border: 1px solid #3B2A32;
    color: #FF9BAA;
    font-size: 12px;
    padding: 6px 12px;
    border-radius: 7px;
}}
QPushButton#DangerButton:hover {{
    background-color: #2A1B22;
    border-color: #5A3542;
}}
QLineEdit {{
    background-color: #12151D;
    border: 1px solid {BORDER};
    border-radius: 8px;
    color: {TEXT};
    padding: 9px 12px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus {{
    border-color: {ACCENT};
}}
QComboBox {{
    background-color: #12151D;
    border: 1px solid {BORDER};
    border-radius: 8px;
    color: {TEXT};
    padding: 8px 12px;
}}
QComboBox:hover {{
    border-color: #3A4155;
}}
QComboBox QAbstractItemView {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    color: {TEXT};
    selection-background-color: #292344;
    padding: 4px;
}}
QStatusBar {{
    background-color: #0B0E14;
    color: {MUTED};
    border-top: 1px solid {BORDER};
}}
QStatusBar::item {{
    border: none;
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 4px 2px;
}}
QScrollBar::handle:vertical {{
    background-color: #343B4F;
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: #454D66;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
"""


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 9))

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BACKGROUND))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#12151D"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(SURFACE_RAISED))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(SURFACE_RAISED))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6E768C"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#6A7288"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#6A7288"))
    app.setPalette(palette)
    app.setStyleSheet(DARK_STYLESHEET)
