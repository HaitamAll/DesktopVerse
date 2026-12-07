"""Right-click menu for a companion.

The menu only emits signals.  Wiring those signals to engine methods belongs to
``PetManager``, which keeps the UI free of behavior logic.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QIcon, QKeySequence
from PySide6.QtWidgets import QMenu, QWidget

from models.pet_state import PetState


class PetContextMenu(QMenu):
    walk_requested = Signal()
    sleep_toggled = Signal()
    always_on_top_toggled = Signal(bool)
    reset_position_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        *,
        state: str | None,
        always_on_top: bool,
        can_walk: bool,
        can_sleep: bool,
        icon: QIcon | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setToolTipsVisible(True)

        walking = state == PetState.WALKING
        sleeping = state == PetState.SLEEPING

        walk_action = self.addAction("Take a walk")
        walk_action.setEnabled(can_walk and not walking and not sleeping)
        walk_action.triggered.connect(lambda: self.walk_requested.emit())

        sleep_action = self.addAction("Wake up" if sleeping else "Go to sleep")
        sleep_action.setEnabled(can_sleep or sleeping)
        sleep_action.triggered.connect(lambda: self.sleep_toggled.emit())

        self.addSeparator()

        top_action = self.addAction("Always on top")
        top_action.setCheckable(True)
        top_action.setChecked(always_on_top)
        top_action.toggled.connect(self.always_on_top_toggled.emit)

        reset_action = self.addAction("Reset position")
        reset_action.triggered.connect(lambda: self.reset_position_requested.emit())

        settings_action = self.addAction("Settings...")
        settings_action.setShortcut(QKeySequence("Ctrl+,"))
        if icon is not None:
            settings_action.setIcon(icon)
        settings_action.triggered.connect(lambda: self.settings_requested.emit())

        self.addSeparator()

        quit_action = self.addAction("Exit DesktopVerse")
        if icon is not None:
            quit_action.setIcon(icon)
        quit_action.triggered.connect(lambda: self.quit_requested.emit())
