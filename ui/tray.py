"""System tray integration.

The control panel can be hidden without stopping the companions.  The tray is
the bridge back to the panel and the place to show/hide every pet at once.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


class DesktopTray(QSystemTrayIcon):
    open_requested = Signal()
    show_companions_requested = Signal()
    hide_companions_requested = Signal()
    quit_requested = Signal()

    def __init__(self, icon: QIcon, parent=None) -> None:
        super().__init__(icon, parent)
        self.setToolTip("DesktopVerse")

        self._menu = QMenu()
        open_action = self._menu.addAction("Open DesktopVerse")
        open_action.triggered.connect(lambda: self.open_requested.emit())

        self._menu.addSeparator()
        show_action = self._menu.addAction("Show companions")
        show_action.triggered.connect(lambda: self.show_companions_requested.emit())
        hide_action = self._menu.addAction("Hide companions")
        hide_action.triggered.connect(lambda: self.hide_companions_requested.emit())

        self._menu.addSeparator()
        quit_action = self._menu.addAction("Exit DesktopVerse")
        quit_action.triggered.connect(lambda: self.quit_requested.emit())

        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_requested.emit()
