# SPDX-License-Identifier: GPL-3.0-or-later
"""Shows Prism Launcher's windows from the virtual screen inside the launcher, and passes the
mouse and keyboard to them. Prism's own window never opens on the real screen."""

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QWidget

from .. import xscreen
from .common import DIM, PANEL


class StreamView(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        self.image = None
        self.area = None  # the part of the virtual screen shown (x, y, w, h)
        self.target = QRectF()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(400, 300)
        self.timer = QTimer(self)
        self.timer.setInterval(66)  # about 15 pictures a second
        self.timer.timeout.connect(self.refresh)

    def start(self):
        self.timer.start()
        self.refresh()

    def stop(self):
        self.timer.stop()

    def refresh(self):
        if not self.screen.running():
            self.image = None
            self.update()
            return
        try:
            area = self.screen.area()
            if area is None:
                self.image = None
            else:
                # keep a little room around the windows, and don't jump around for small changes
                x, y, w, h = area
                pad = 0
                x, y = max(0, x - pad), max(0, y - pad)
                w = min(xscreen.WIDTH - x, w + 2 * pad)
                h = min(xscreen.HEIGHT - y, h + 2 * pad)
                self.area = (x, y, w, h)
                data, w, h = self.screen.grab(*self.area)
                self.image = QImage(data, w, h, w * 4, QImage.Format.Format_RGB32).copy()
        except Exception:
            self.image = None
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(PANEL))
        if self.image is None:
            p.setPen(QColor(DIM))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Waiting for Prism Launcher…")
            p.end()
            return
        iw, ih = self.image.width(), self.image.height()
        # never bigger than 1.6x (Prism's small text gets blurry), centred
        scale = min(self.width() / iw, self.height() / ih, 1.6)
        tw, th = iw * scale, ih * scale
        self.target = QRectF((self.width() - tw) / 2, (self.height() - th) / 2, tw, th)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(self.target, self.image)
        if self.hasFocus():
            p.setPen(QColor("#6cc04a"))
            p.drawRect(self.target.adjusted(-2, -2, 2, 2))
        p.end()

    def _map(self, pos):
        if self.image is None or self.area is None or not self.target.contains(pos):
            return None
        sx = (pos.x() - self.target.x()) / self.target.width() * self.area[2] + self.area[0]
        sy = (pos.y() - self.target.y()) / self.target.height() * self.area[3] + self.area[1]
        return int(sx), int(sy)

    def mouseMoveEvent(self, e):
        p = self._map(e.position())
        if p:
            self.screen.move(*p)

    def mousePressEvent(self, e):
        self.setFocus()
        p = self._map(e.position())
        if p:
            self.screen.move(*p)
            self.screen.button(self._button(e), True)

    def mouseReleaseEvent(self, e):
        p = self._map(e.position())
        if p:
            self.screen.move(*p)
        self.screen.button(self._button(e), False)
        QTimer.singleShot(80, self.refresh)

    def wheelEvent(self, e):
        p = self._map(e.position())
        if p:
            self.screen.move(*p)
            self.screen.scroll(e.angleDelta().y() > 0, max(1, abs(e.angleDelta().y()) // 120))

    @staticmethod
    def _button(e):
        return {Qt.MouseButton.LeftButton: 1, Qt.MouseButton.MiddleButton: 2,
                Qt.MouseButton.RightButton: 3}.get(e.button(), 1)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            # Ctrl+Tab leaves Prism's window (plain Tab moves around inside it)
            parent = self.parentWidget()
            if parent:
                parent.focusNextPrevChild(e.key() == Qt.Key.Key_Tab)
            return
        sym = xscreen.keysym_for(e.key(), e.text())
        if sym is None:
            return super().keyPressEvent(e)
        if e.text() and e.text().isprintable() and len(e.text()) == 1:
            self.screen.type_text(e.text())
        else:
            self.screen.key(sym, True)
            self.screen.key(sym, False)
        QTimer.singleShot(60, self.refresh)

    def focusNextPrevChild(self, _next):
        # Tab goes to Prism's window, not out of this one
        return False
