"""Screen capture overlay, crop dialog and clipboard → asset helpers."""
from __future__ import annotations

import sys
from typing import Callable, Optional

from PyQt5.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (QApplication, QDialog, QVBoxLayout, QWidget)

from ..services import storage
from . import theme
from .widgets import button, fit_to_screen, hbox, label


def pil_to_qimage(img) -> QImage:
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    q = QImage(data, img.width, img.height, img.width * 4, QImage.Format_RGBA8888)
    return q.copy()


def save_qimage_asset(img: QImage) -> str:
    name = storage.new_asset_name(".png")
    img.save(str(storage.asset_path(name)), "PNG")
    return name


def clipboard_image_asset() -> Optional[str]:
    """If the clipboard holds an image (or an image file), store it as an asset."""
    cb = QApplication.clipboard()
    md = cb.mimeData()
    if md is not None and md.hasImage():
        img = cb.image()
        if not img.isNull():
            return save_qimage_asset(img)
    if md is not None and md.hasUrls():
        for url in md.urls():
            f = url.toLocalFile()
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                return storage.import_asset_file(f)
    return None


def clipboard_has_image() -> bool:
    md = QApplication.clipboard().mimeData()
    if md is None:
        return False
    if md.hasImage():
        return True
    return md.hasUrls() and any(u.toLocalFile().lower().endswith((".png", ".jpg", ".jpeg", ".bmp"))
                                for u in md.urls())


# ------------------------------------------------------------ overlay
class CaptureOverlay(QWidget):
    """Overlay for one monitor over a frozen screenshot of the whole desktop.

    One overlay is shown per screen so each maps its own logical geometry to
    that monitor's physical pixels (correct on mixed-DPI setups).

    mode: "image" (returns cropped QImage), "region" (returns x,y,w,h), "point" (x,y).
    Results are physical virtual-desktop pixels, the same space the automation uses.
    """
    finished = pyqtSignal(object)      # result or None

    def __init__(self, mode: str, shot: QImage, origin, geometry: QRect, phys, primary: bool = True):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.mode = mode
        self.origin = origin                       # virtual-desktop origin of `shot`
        self.phys = phys                           # (x, y, w, h) this overlay covers
        self.primary = primary
        local = QRect(phys[0] - origin[0], phys[1] - origin[1], phys[2], phys[3])
        self.shot = shot.copy(local)
        self.pix = QPixmap.fromImage(self.shot)
        self.setGeometry(geometry)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._start: Optional[QPoint] = None
        self._end: Optional[QPoint] = None
        self._mouse = QPoint(-1, -1)
        self._done = False

    # widget <-> physical
    def _sx(self):
        return self.shot.width() / max(1, self.width())

    def _sy(self):
        return self.shot.height() / max(1, self.height())

    def _clamp(self, p: QPoint) -> QPoint:
        return QPoint(min(max(p.x(), 0), self.width() - 1), min(max(p.y(), 0), self.height() - 1))

    def _sel(self) -> QRect:
        if not self._start or not self._end:
            return QRect()
        return QRect(self._start, self._end).normalized()

    def showEvent(self, e):
        super().showEvent(e)
        if self.primary:
            self.activateWindow()
            self.raise_()
            self.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._finish(None)

    def enterEvent(self, e):
        self.setFocus()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._mouse = QPoint(-1, -1)
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self._finish(None)
            return
        if e.button() == Qt.LeftButton:
            if self.mode == "point":
                p = e.pos()
                self._finish((int(p.x() * self._sx()) + self.phys[0], int(p.y() * self._sy()) + self.phys[1]))
                return
            self._start = self._end = self._clamp(e.pos())
            self.update()

    def mouseMoveEvent(self, e):
        self._mouse = e.pos()
        if self._start is not None and e.buttons() & Qt.LeftButton:
            self._end = self._clamp(e.pos())
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self._start is None:
            return
        r = self._sel()
        if r.width() < 4 or r.height() < 4:
            self._start = self._end = None
            self.update()
            return
        px = QRect(int(r.x() * self._sx()), int(r.y() * self._sy()),
                   int(r.width() * self._sx()), int(r.height() * self._sy()))
        if self.mode == "image":
            self._finish(self.shot.copy(px))
        else:
            self._finish((px.x() + self.phys[0], px.y() + self.phys[1], px.width(), px.height()))

    def _finish(self, result):
        if self._done:
            return
        self._done = True
        self.finished.emit(result)

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self.pix)
        pal = theme.palette()
        p.fillRect(self.rect(), QColor(8, 12, 22, 110))
        sel = self._sel()
        accent = QColor(pal.accent)
        if not sel.isNull():
            src = QRectF(sel.x() * self._sx(), sel.y() * self._sy(), sel.width() * self._sx(),
                         sel.height() * self._sy())
            p.drawPixmap(QRectF(sel), self.pix, src)
            p.setPen(QPen(accent, 2))
            p.drawRect(sel)
            txt = f"{int(sel.width() * self._sx())} × {int(sel.height() * self._sy())}"
            self._tag(p, sel.bottomRight() + QPoint(-4, 8), txt, right=True)
        elif self.rect().contains(self._mouse):
            p.setPen(QPen(QColor(255, 255, 255, 90), 1, Qt.DashLine))
            p.drawLine(0, self._mouse.y(), self.width(), self._mouse.y())
            p.drawLine(self._mouse.x(), 0, self._mouse.x(), self.height())
            if self.mode == "point":
                x = int(self._mouse.x() * self._sx()) + self.phys[0]
                y = int(self._mouse.y() * self._sy()) + self.phys[1]
                self._tag(p, self._mouse + QPoint(14, 14), f"{x}, {y}")
        if not self.primary:
            return
        hint = {"image": "Drag to capture the widget", "region": "Drag to select the screen area",
                "point": "Click to pick a position"}[self.mode] + "   ·   Esc to cancel"
        f = theme.font(14, 63)
        p.setFont(f)
        w = min(p.fontMetrics().horizontalAdvance(hint) + 36, self.width() - 24)
        r = QRectF((self.width() - w) / 2, 28, w, 40)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal.chrome))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(r, Qt.AlignCenter, p.fontMetrics().elidedText(hint, Qt.ElideRight, int(w) - 20))

    def _tag(self, p: QPainter, pos: QPoint, text: str, right: bool = False):
        f = theme.font(12, 63)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 16
        x = pos.x() - w if right else pos.x()
        x = min(max(x, 4), self.width() - w - 4)
        y = min(pos.y(), self.height() - 28)
        r = QRectF(x, y, w, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.palette().accent))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(r, Qt.AlignCenter, text)


def overlay_plan(screens, monitors: dict, origin, size):
    """Pair each logical screen geometry with its physical rect.

    ``screens`` is a list of (name, QRect, is_primary). Falls back to a single
    overlay over the union of screens when the monitors cannot be matched.
    """
    plan = []
    for name, geo, prim in screens:
        rect = monitors.get(name)
        if rect is None:
            plan = []
            break
        plan.append((geo, rect, prim))
    if not plan:
        union = QRect()
        for _, geo, _ in screens:
            union = union.united(geo)
        plan = [(union, (origin[0], origin[1], size[0], size[1]), True)]
    return plan


def build_overlays(mode: str):
    from ..services import vision
    img, origin = vision.grab()
    shot = pil_to_qimage(img)
    primary = QGuiApplication.primaryScreen()
    screens = [(s.name(), s.geometry(), s is primary) for s in QGuiApplication.screens()]
    if sys.platform == "darwin":
        screens = [s for s in screens if s[2]]   # macOS capture covers the main display only
    plan = overlay_plan(screens, vision.monitor_rects(), origin, (shot.width(), shot.height()))
    if not any(p for _, _, p in plan):
        plan[0] = (plan[0][0], plan[0][1], True)
    return [CaptureOverlay(mode, shot, origin, geo, rect, prim) for geo, rect, prim in plan]


_active = []


def start_capture(window: QWidget, mode: str, callback: Callable[[object], None]) -> None:
    """Hide the app, freeze the screen, let the user select, restore the app."""
    was_visible = window.isVisible() and not window.isMinimized()
    if was_visible:
        window.setWindowOpacity(0.0)
        window.showMinimized()

    def launch():
        try:
            overlays = build_overlays(mode)
        except Exception:  # capture failure should never crash the app
            restore()
            callback(None)
            return

        def done(result):
            if not _active:
                return
            for ov in list(_active):
                ov.hide()
                ov.close()
            _active.clear()
            restore()
            callback(result)
        for ov in overlays:
            ov.finished.connect(done)
            _active.append(ov)
        for ov in sorted(overlays, key=lambda o: o.primary):
            ov.show()

    def restore():
        if was_visible:
            window.showNormal() if not window.property("wasMaximized") else window.showMaximized()
            window.setWindowOpacity(1.0)
            window.activateWindow()

    window.setProperty("wasMaximized", window.isMaximized())
    QTimer.singleShot(350 if was_visible else 50, launch)


# -------------------------------------------------------------- crop
class _CropCanvas(QWidget):
    def __init__(self, img: QImage):
        super().__init__()
        self.img = img
        self.pix = QPixmap.fromImage(img)
        self.sel = QRect()
        self._start = None
        self.setMinimumSize(420, 260)
        self.setCursor(Qt.CrossCursor)

    def _target(self) -> QRectF:
        w, h = self.width() - 20, self.height() - 20
        s = min(w / self.img.width(), h / self.img.height(), 4.0)
        tw, th = self.img.width() * s, self.img.height() * s
        return QRectF((self.width() - tw) / 2, (self.height() - th) / 2, tw, th)

    def _to_img(self, p: QPointF) -> QPoint:
        t = self._target()
        x = (p.x() - t.x()) / t.width() * self.img.width()
        y = (p.y() - t.y()) / t.height() * self.img.height()
        return QPoint(int(max(0, min(self.img.width(), x))), int(max(0, min(self.img.height(), y))))

    def mousePressEvent(self, e):
        self._start = self._to_img(e.pos())
        self.sel = QRect(self._start, self._start)
        self.update()

    def mouseMoveEvent(self, e):
        if self._start is not None:
            self.sel = QRect(self._start, self._to_img(e.pos())).normalized()
            self.update()

    def mouseReleaseEvent(self, e):
        self._start = None

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        pal = theme.palette()
        p.fillRect(self.rect(), QColor(pal.surface_alt))
        t = self._target()
        p.drawPixmap(t, self.pix, QRectF(self.pix.rect()))
        if self.sel.width() > 2 and self.sel.height() > 2:
            sx, sy = t.width() / self.img.width(), t.height() / self.img.height()
            r = QRectF(t.x() + self.sel.x() * sx, t.y() + self.sel.y() * sy, self.sel.width() * sx, self.sel.height() * sy)
            dim = QColor(0, 0, 0, 100)
            p.fillRect(QRectF(t.x(), t.y(), t.width(), r.y() - t.y()), dim)
            p.fillRect(QRectF(t.x(), r.bottom(), t.width(), t.bottom() - r.bottom()), dim)
            p.fillRect(QRectF(t.x(), r.y(), r.x() - t.x(), r.height()), dim)
            p.fillRect(QRectF(r.right(), r.y(), t.right() - r.right(), r.height()), dim)
            p.setPen(QPen(QColor(pal.accent), 2))
            p.drawRect(r)


class CropDialog(QDialog):
    """Lets the user keep only part of a pasted / loaded screenshot."""

    def __init__(self, img: QImage, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crop reference image")
        self.canvas = _CropCanvas(img)
        info = label("Drag to select the part of the image to keep. Leave unselected to keep the whole image.",
                     "Muted", wrap=True)
        ok = button("Use image", "check", "primary", slot=self.accept)
        cancel = button("Cancel", slot=self.reject)
        reset = button("Reset selection", "refresh", slot=self._reset)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)
        lay.addWidget(info)
        lay.addWidget(self.canvas, 1)
        lay.addLayout(hbox(reset, None, cancel, ok))
        fit_to_screen(self, 760, 540)

    def _reset(self):
        self.canvas.sel = QRect()
        self.canvas.update()

    def result_image(self) -> QImage:
        s = self.canvas.sel
        if s.width() > 2 and s.height() > 2:
            return self.canvas.img.copy(s)
        return self.canvas.img
