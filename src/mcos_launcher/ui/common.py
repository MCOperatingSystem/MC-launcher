# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared bits of the launcher's screens: the look, background jobs, pictures from the internet."""

import hashlib
import os
import threading
import traceback

from PyQt6.QtCore import QObject, QPoint, QRect, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                             QWidget)

from .. import net, paths

GREEN = "#6cc04a"
GREEN_DARK = "#4e9a33"
BG = "#121417"
PANEL = "#1c1f24"
PANEL_2 = "#262a31"
TEXT = "#f1f1f1"
DIM = "#a3a9b3"
RED = "#e5534b"

STYLE = f"""
QWidget {{ background: {BG}; color: {TEXT}; font-size: 17px; }}
QLabel {{ background: transparent; }}
QWidget#hbox {{ background: transparent; }}
QLabel#title {{ font-size: 34px; font-weight: 700; }}
QLabel#subtitle {{ font-size: 19px; color: {DIM}; }}
QLabel#dim {{ color: {DIM}; }}
QLabel#error {{ color: {RED}; }}
QPushButton {{ background: {PANEL_2}; border: 2px solid transparent; border-radius: 10px;
               padding: 12px 22px; font-size: 18px; }}
QPushButton:hover {{ background: #323843; }}
QPushButton:focus {{ border-color: {TEXT}; }}
QPushButton:disabled {{ color: #6b717b; background: #1f2227; }}
QPushButton#primary {{ background: {GREEN}; color: #0b1a05; font-weight: 700; }}
QPushButton#primary:hover {{ background: #7fd05c; }}
QPushButton#primary:disabled {{ background: #34502a; color: #7c8a75; }}
QPushButton#play {{ background: {GREEN}; color: #0b1a05; font-weight: 800; font-size: 30px;
                    padding: 18px 70px; border-radius: 14px; }}
QPushButton#play:hover {{ background: #7fd05c; }}
QPushButton#danger {{ background: #3a1f1f; color: #ffb4ae; }}
QPushButton#danger:hover {{ background: #4d2626; }}
QPushButton#flat {{ background: transparent; padding: 8px 14px; }}
QPushButton#flat:hover {{ background: {PANEL_2}; }}
QPushButton#tab {{ background: transparent; border-radius: 0; border-bottom: 3px solid transparent;
                   padding: 10px 18px; color: {DIM}; }}
QPushButton#tab:checked {{ color: {TEXT}; border-bottom-color: {GREEN}; }}
QPushButton#tab:focus {{ border: 2px solid {TEXT}; }}
QLineEdit, QComboBox, QSpinBox {{ background: {PANEL_2}; border: 2px solid transparent; border-radius: 10px;
               padding: 10px 14px; font-size: 18px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {GREEN}; }}
QComboBox QAbstractItemView {{ background: {PANEL_2}; selection-background-color: {GREEN_DARK}; }}
QScrollArea {{ border: none; }}
QProgressBar {{ background: {PANEL_2}; border: none; border-radius: 7px; }}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 7px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; }}
QScrollBar::handle:vertical {{ background: #3a3f48; border-radius: 6px; min-height: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QCheckBox {{ font-size: 18px; spacing: 12px; }}
QCheckBox::indicator {{ width: 26px; height: 26px; border-radius: 6px; background: {PANEL_2}; }}
QCheckBox::indicator:checked {{ background: {GREEN}; }}
QCheckBox:focus {{ color: {GREEN}; }}
QSlider::groove:horizontal {{ height: 8px; background: {PANEL_2}; border-radius: 4px; }}
QSlider::handle:horizontal {{ background: {GREEN}; width: 24px; margin: -9px 0; border-radius: 12px; }}
QSlider:focus {{ border: 1px solid {TEXT}; }}
QToolTip {{ background: {PANEL_2}; color: {TEXT}; border: 1px solid #3a3f48; }}
"""


class Job(QThread):
    """Runs fn(status) in the background. status(text) shows progress; done/failed come back on
    the screen's thread."""
    status = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(object)

    _running = set()

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.cancelled = False

    def run(self):
        try:
            result = self.fn(self.status.emit)
        except Exception as e:  # shown to the player in words
            traceback.print_exc()
            self.failed.emit(e)
        else:
            self.done.emit(result)


def run_job(fn, done=None, failed=None, status=None, parent=None):
    job = Job(fn, parent)
    if done:
        job.done.connect(done)
    if failed:
        job.failed.connect(failed)
    if status:
        job.status.connect(status)
    Job._running.add(job)
    job.finished.connect(lambda: Job._running.discard(job))
    job.start()
    return job


def message(error):
    """Words for the player from an exception."""
    text = str(error).strip()
    if not text or text.startswith(("[Errno", "<")) or "Traceback" in text:
        return "Something went wrong. Try again; if it keeps happening, report it from Settings."
    return text


class ImageLoader(QObject):
    """Pictures from the internet (pack and mod icons), cached on disk, loaded in the background."""
    loaded = pyqtSignal(str, QPixmap)

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._pending = set()

    def path_for(self, url):
        return os.path.join(paths.cache(), "images", hashlib.sha1(url.encode()).hexdigest())

    def get(self, url, callback):
        if not url:
            return
        path = self.path_for(url)
        if os.path.exists(path):
            pix = QPixmap(path)
            if not pix.isNull():
                callback(pix)
                return

        def handler(u, pix):
            if u == url:
                callback(pix)
        self.loaded.connect(handler)
        with self._lock:
            if url in self._pending:
                return
            self._pending.add(url)

        def work():
            try:
                data = net.get_bytes(url, timeout=20)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:
                    f.write(data)
            except Exception:
                return
            finally:
                with self._lock:
                    self._pending.discard(url)
            QTimer.singleShot(0, lambda: self._emit(url, path))
        threading.Thread(target=work, daemon=True).start()

    def _emit(self, url, path):
        pix = QPixmap(path)
        if not pix.isNull():
            self.loaded.emit(url, pix)


_images = None


def images():
    global _images
    if _images is None:
        _images = ImageLoader()
    return _images


def rounded(pix, size, radius=14):
    """A picture scaled into a square with rounded corners (pixel-art icons stay sharp)."""
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    if pix is None or pix.isNull():
        return out
    smooth = pix.width() > 64
    ratio = pix.width() / max(1, pix.height())
    # wide or tall pictures fit whole (on a dark square) instead of being cut
    fit = ratio > 1.3 or ratio < 0.77
    scaled = pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio if fit
                        else Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation if smooth else Qt.TransformationMode.FastTransformation)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)
    p.setClipPath(path)
    if fit:
        p.fillRect(0, 0, size, size, QColor("#ffffff"))
    p.drawPixmap((size - scaled.width()) // 2, (size - scaled.height()) // 2, scaled)
    p.end()
    return out


def default_pack_picture():
    return QPixmap(paths.data("default-pack.png"))


def letter_picture(name, size=96):
    """Stands in for a mod or pack with no picture of its own (or while its picture loads)."""
    out = QPixmap(size, size)
    hue = int(hashlib.sha1((name or "?").encode()).hexdigest()[:4], 16) % 360
    out.fill(QColor.fromHsl(hue, 90, 70))
    p = QPainter(out)
    f = p.font()
    f.setPixelSize(size // 2)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#f2f2f2"))
    letter = next((c for c in (name or "") if c.isalnum()), "?").upper()
    p.drawText(out.rect(), Qt.AlignmentFlag.AlignCenter, letter)
    p.end()
    return out


def label(text="", name=None, wrap=True):
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    l.setTextFormat(Qt.TextFormat.PlainText)
    return l


def button(text, slot=None, name=None, tip=None):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def hbox(*widgets, spacing=12, margins=(0, 0, 0, 0), stretch_end=False, stretch_start=False):
    w = QWidget()
    w.setObjectName("hbox")
    l = QHBoxLayout(w)
    l.setContentsMargins(*margins)
    l.setSpacing(spacing)
    if stretch_start:
        l.addStretch()
    for x in widgets:
        if x is None:
            l.addStretch()
        elif isinstance(x, int):
            l.addSpacing(x)
        else:
            l.addWidget(x)
    if stretch_end:
        l.addStretch()
    return w


class Tile(QAbstractButton):
    """A big clickable card: picture, title, line under it."""

    def __init__(self, title, subtitle="", picture=None, size=(260, 300), wide=False):
        super().__init__()
        self.title = title
        self.subtitle = subtitle
        self.picture = picture
        self.badge = None
        self.wide = wide
        self.setFixedSize(*size)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(title)

    def set_picture(self, pix):
        self.picture = pix
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(3, 3, -3, -3)
        hover = self.underMouse()
        p.setBrush(QColor("#2b3038" if hover else PANEL))
        p.setPen(QColor(TEXT) if self.hasFocus() else Qt.PenStyle.NoPen)
        if self.hasFocus():
            pen = p.pen()
            pen.setWidth(3)
            p.setPen(pen)
        p.drawRoundedRect(r, 16, 16)
        pad = 18
        if self.picture is None:
            # words only: a big title and the description under it
            pad = 26
            text_rect = QRect(r.left() + pad, r.top() + pad, r.width() - 2 * pad, r.height() - 2 * pad)
            f = QFont(self.font())
            f.setPixelSize(28)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(GREEN if self.hasFocus() or hover else TEXT))
            p.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.title)
            th = p.fontMetrics().height()
            f.setBold(False)
            f.setPixelSize(18)
            p.setFont(f)
            p.setPen(QColor(DIM))
            p.drawText(text_rect.adjusted(0, th + 14, 0, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self.subtitle)
            p.end()
            return
        if self.wide:
            side = r.height() - 2 * pad
            pic_rect = QRect(r.left() + pad, r.top() + pad, side, side)
            text_rect = QRect(pic_rect.right() + pad, r.top() + pad, r.right() - pic_rect.right() - 2 * pad,
                              r.height() - 2 * pad)
        else:
            side = r.width() - 2 * pad
            pic_rect = QRect(r.left() + pad, r.top() + pad, side, side - 40)
            text_rect = QRect(r.left() + pad, pic_rect.bottom() + 12, side, r.bottom() - pic_rect.bottom() - 12 - pad)
        if self.picture is not None and not self.picture.isNull():
            pix = rounded(self.picture, min(pic_rect.width(), pic_rect.height()), 12)
            p.drawPixmap(pic_rect.center() - QPoint(pix.width() // 2, pix.height() // 2), pix)
        f = QFont(self.font())
        f.setPixelSize(21 if not self.wide else 26)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(TEXT))
        fm = p.fontMetrics()
        title = fm.elidedText(self.title, Qt.TextElideMode.ElideRight, text_rect.width())
        p.drawText(text_rect.adjusted(0, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, title)
        f.setBold(False)
        f.setPixelSize(16 if not self.wide else 18)
        p.setFont(f)
        p.setPen(QColor(DIM))
        sub_rect = text_rect.adjusted(0, fm.height() + 4, 0, 0)
        p.drawText(sub_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                   self.subtitle)
        if self.badge:
            f.setPixelSize(14)
            f.setBold(True)
            p.setFont(f)
            bw = p.fontMetrics().horizontalAdvance(self.badge) + 20
            br = QRect(r.right() - bw - 12, r.top() + 12, bw, 26)
            p.setBrush(QColor(GREEN))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(br, 13, 13)
            p.setPen(QColor("#0b1a05"))
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, self.badge)
        p.end()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.click()
        else:
            super().keyPressEvent(e)


class Row(QFrame):
    """A line in a list: picture, name and details, buttons on the right."""

    def __init__(self, title, detail="", picture=None, buttons=(), icon_size=56):
        super().__init__()
        self.setStyleSheet(f"Row {{ background: {PANEL}; border-radius: 12px; }}")
        l = QHBoxLayout(self)
        l.setContentsMargins(14, 10, 14, 10)
        l.setSpacing(14)
        self.icon = QLabel()
        self.icon.setFixedSize(icon_size, icon_size)
        self.icon_size = icon_size
        if picture is not None:
            self.set_picture(picture)
        l.addWidget(self.icon)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = label(title)
        self.title.setStyleSheet("font-size: 19px; font-weight: 600;")
        self.detail = label(detail, "dim")
        texts.addWidget(self.title)
        if detail:
            texts.addWidget(self.detail)
        l.addLayout(texts, 1)
        for b in buttons:
            l.addWidget(b)

    def set_picture(self, pix):
        self.icon.setPixmap(rounded(pix, self.icon_size, 10))


def search_box(placeholder, on_search):
    box = QLineEdit()
    box.setPlaceholderText(placeholder)
    box.setClearButtonEnabled(True)
    timer = QTimer(box)
    timer.setSingleShot(True)
    timer.setInterval(450)
    timer.timeout.connect(lambda: on_search(box.text()))
    box.textChanged.connect(lambda _: timer.start())
    box.returnPressed.connect(lambda: (timer.stop(), on_search(box.text())))
    return box


def nice_count(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return str(n)
