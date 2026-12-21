# SPDX-License-Identifier: GPL-3.0-or-later
"""A grid of tiles that fills the width, and arrow-key moving between things on screen."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QGridLayout, QWidget


class TileGrid(QWidget):
    def __init__(self, tile_width=260, spacing=18):
        super().__init__()
        self.tile_width = tile_width
        self.tiles = []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(spacing)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.columns = 0

    def set_tiles(self, tiles):
        for t in self.tiles:
            self.grid.removeWidget(t)
            t.setParent(None)
            t.deleteLater()
        self.tiles = list(tiles)
        self.columns = 0
        self.relayout()

    def relayout(self):
        cols = max(1, (self.width() + self.grid.spacing()) // (self.tile_width + self.grid.spacing()))
        if cols == self.columns and all(t.parent() is self for t in self.tiles):
            return
        self.columns = cols
        for t in self.tiles:
            self.grid.removeWidget(t)
        for i, t in enumerate(self.tiles):
            self.grid.addWidget(t, i // cols, i % cols)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()


def move_focus(window, key):
    """Arrow keys: go to the nearest focusable thing in that direction (like a console menu)."""
    current = QApplication.focusWidget()
    if current is None or not window.isAncestorOf(current):
        window.focusNextChild()
        return True
    c = current.mapTo(window, current.rect().center())
    best, best_score = None, None
    for w in window.findChildren(QWidget):
        if (w is current or not w.isVisible() or not w.isEnabled()
                or w.focusPolicy() & Qt.FocusPolicy.TabFocus != Qt.FocusPolicy.TabFocus or w.focusProxy()):
            continue
        p = w.mapTo(window, w.rect().center())
        dx, dy = p.x() - c.x(), p.y() - c.y()
        if key == Qt.Key.Key_Right and dx <= 4:
            continue
        if key == Qt.Key.Key_Left and dx >= -4:
            continue
        if key == Qt.Key.Key_Down and dy <= 4:
            continue
        if key == Qt.Key.Key_Up and dy >= -4:
            continue
        along, across = (abs(dx), abs(dy)) if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) else (abs(dy), abs(dx))
        score = along + across * 2.5
        if best_score is None or score < best_score:
            best, best_score = w, score
    if best is not None:
        best.setFocus(Qt.FocusReason.TabFocusReason)
        scroll = best.parentWidget()
        while scroll is not None and not hasattr(scroll, "ensureWidgetVisible"):
            scroll = scroll.parentWidget()
        if scroll is not None:
            scroll.ensureWidgetVisible(best, 40, 40)
        return True
    return False
