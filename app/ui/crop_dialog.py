from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QWidget, QLabel,
)
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QMouseEvent, QCursor
from PySide6.QtCore import Signal, Qt, QRectF, QPointF

from app.ui.theme import DARK


class _CropCanvas(QWidget):
    """Interactive widget that displays an image with a draggable crop rectangle."""

    crop_changed = Signal()

    _HANDLE = 8
    _MIN_CROP = 20

    def __init__(self, pixmap: QPixmap, parent=None):
        super().__init__(parent)
        self._pix = pixmap
        self._img_w = float(pixmap.width())
        self._img_h = float(pixmap.height())
        self._crop = QRectF(0, 0, self._img_w, self._img_h)
        self._ratio = 0.0
        self._action: str = ""
        self._drag_origin = QPointF()
        self._crop_origin = QRectF()
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)

    # ── public API ──

    def set_ratio(self, ratio: float):
        self._ratio = ratio
        if ratio > 0:
            self._enforce_ratio()
        self.update()
        self.crop_changed.emit()

    def get_crop(self) -> tuple[int, int, int, int]:
        """Return (left, top, right, bottom) in original image pixels."""
        r = self._crop
        left = max(0, int(round(r.left())))
        top = max(0, int(round(r.top())))
        right = min(int(self._img_w), int(round(r.right())))
        bottom = min(int(self._img_h), int(round(r.bottom())))
        return left, top, right, bottom

    # ── coordinate helpers ──

    def _display_params(self) -> tuple[float, float, float]:
        vw, vh = float(self.width()), float(self.height())
        if self._img_w <= 0 or self._img_h <= 0:
            return 1.0, 0.0, 0.0
        scale = min(vw / self._img_w, vh / self._img_h)
        ox = (vw - self._img_w * scale) / 2.0
        oy = (vh - self._img_h * scale) / 2.0
        return scale, ox, oy

    def _to_widget(self, pt: QPointF) -> QPointF:
        s, ox, oy = self._display_params()
        return QPointF(pt.x() * s + ox, pt.y() * s + oy)

    def _to_image(self, pt: QPointF) -> QPointF:
        s, ox, oy = self._display_params()
        if s == 0:
            return QPointF()
        return QPointF((pt.x() - ox) / s, (pt.y() - oy) / s)

    def _crop_widget(self) -> QRectF:
        return QRectF(
            self._to_widget(self._crop.topLeft()),
            self._to_widget(self._crop.bottomRight()),
        )

    # ── aspect ratio ──

    def _enforce_ratio(self):
        if self._ratio <= 0:
            return
        cw, ch = self._crop.width(), self._crop.height()
        cx, cy = self._crop.center().x(), self._crop.center().y()
        if cw / max(ch, 0.1) > self._ratio:
            nw, nh = ch * self._ratio, ch
        else:
            nw, nh = cw, cw / self._ratio
        nw = min(nw, self._img_w)
        nh = min(nh, self._img_h)
        if nw / max(nh, 0.1) > self._ratio:
            nw = nh * self._ratio
        elif nh > 0 and nw / nh < self._ratio:
            nh = nw / self._ratio
        nl = max(0.0, min(cx - nw / 2, self._img_w - nw))
        nt = max(0.0, min(cy - nh / 2, self._img_h - nh))
        self._crop = QRectF(nl, nt, nw, nh)

    # ── painting ──

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        s, ox, oy = self._display_params()
        dw, dh = self._img_w * s, self._img_h * s
        img_rect = QRectF(ox, oy, dw, dh)
        painter.drawPixmap(img_rect, self._pix, QRectF(self._pix.rect()))

        cw = self._crop_widget()
        overlay = QColor(0, 0, 0, 140)
        painter.fillRect(QRectF(ox, oy, dw, cw.top() - oy), overlay)
        painter.fillRect(QRectF(ox, cw.bottom(), dw, oy + dh - cw.bottom()), overlay)
        painter.fillRect(QRectF(ox, cw.top(), cw.left() - ox, cw.height()), overlay)
        painter.fillRect(
            QRectF(cw.right(), cw.top(), ox + dw - cw.right(), cw.height()), overlay
        )

        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(cw)

        painter.setPen(QPen(QColor(255, 255, 255, 70), 1, Qt.PenStyle.DashLine))
        for i in (1, 2):
            x = cw.left() + cw.width() * i / 3
            painter.drawLine(QPointF(x, cw.top()), QPointF(x, cw.bottom()))
            y = cw.top() + cw.height() * i / 3
            painter.drawLine(QPointF(cw.left(), y), QPointF(cw.right(), y))

        hs = self._HANDLE
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        for pt in (cw.topLeft(), cw.topRight(), cw.bottomLeft(), cw.bottomRight()):
            painter.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))
        for pt in (
            QPointF(cw.center().x(), cw.top()),
            QPointF(cw.center().x(), cw.bottom()),
            QPointF(cw.left(), cw.center().y()),
            QPointF(cw.right(), cw.center().y()),
        ):
            painter.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))

        painter.end()

    # ── hit test ──

    _CURSORS = {
        "tl": Qt.CursorShape.SizeFDiagCursor,
        "br": Qt.CursorShape.SizeFDiagCursor,
        "tr": Qt.CursorShape.SizeBDiagCursor,
        "bl": Qt.CursorShape.SizeBDiagCursor,
        "t": Qt.CursorShape.SizeVerCursor,
        "b": Qt.CursorShape.SizeVerCursor,
        "l": Qt.CursorShape.SizeHorCursor,
        "r": Qt.CursorShape.SizeHorCursor,
        "move": Qt.CursorShape.SizeAllCursor,
    }

    def _hit_test(self, pos: QPointF) -> str:
        cr = self._crop_widget()
        tol = self._HANDLE + 6
        on_l = abs(pos.x() - cr.left()) < tol
        on_r = abs(pos.x() - cr.right()) < tol
        on_t = abs(pos.y() - cr.top()) < tol
        on_b = abs(pos.y() - cr.bottom()) < tol
        in_x = cr.left() - tol < pos.x() < cr.right() + tol
        in_y = cr.top() - tol < pos.y() < cr.bottom() + tol
        if on_l and on_t:
            return "tl"
        if on_r and on_t:
            return "tr"
        if on_l and on_b:
            return "bl"
        if on_r and on_b:
            return "br"
        if on_t and in_x:
            return "t"
        if on_b and in_x:
            return "b"
        if on_l and in_y:
            return "l"
        if on_r and in_y:
            return "r"
        if cr.contains(pos):
            return "move"
        return ""

    # ── mouse interaction ──

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            act = self._hit_test(event.position())
            if act:
                self._action = act
                self._drag_origin = self._to_image(event.position())
                self._crop_origin = QRectF(self._crop)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._action:
            ip = self._to_image(event.position())
            dx = ip.x() - self._drag_origin.x()
            dy = ip.y() - self._drag_origin.y()
            if self._action == "move":
                self._move_crop(dx, dy)
            else:
                self._resize_crop(dx, dy)
            self.update()
            self.crop_changed.emit()
        else:
            act = self._hit_test(event.position())
            self.setCursor(self._CURSORS.get(act, Qt.CursorShape.ArrowCursor))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._action = ""
        super().mouseReleaseEvent(event)

    def _move_crop(self, dx: float, dy: float):
        o = self._crop_origin
        nl = max(0.0, min(o.left() + dx, self._img_w - o.width()))
        nt = max(0.0, min(o.top() + dy, self._img_h - o.height()))
        self._crop = QRectF(nl, nt, o.width(), o.height())

    def _resize_crop(self, dx: float, dy: float):
        o = self._crop_origin
        l, t, r, b = o.left(), o.top(), o.right(), o.bottom()
        a = self._action

        if a in ("tl", "t", "tr"):
            t += dy
        if a in ("bl", "b", "br"):
            b += dy
        if a in ("tl", "l", "bl"):
            l += dx
        if a in ("tr", "r", "br"):
            r += dx

        if self._ratio > 0:
            w, h = r - l, b - t
            if a in ("tl", "tr", "bl", "br"):
                h = w / self._ratio
                if "t" in a:
                    t = b - h
                else:
                    b = t + h
            elif a in ("l", "r"):
                h = w / self._ratio
                cy = o.center().y()
                t, b = cy - h / 2, cy + h / 2
            elif a in ("t", "b"):
                w = h * self._ratio
                cx = o.center().x()
                l, r = cx - w / 2, cx + w / 2

        mc = self._MIN_CROP
        if r - l < mc:
            if a in ("tl", "l", "bl"):
                l = r - mc
            else:
                r = l + mc
        if b - t < mc:
            if a in ("tl", "t", "tr"):
                t = b - mc
            else:
                b = t + mc

        l = max(0.0, l)
        t = max(0.0, t)
        r = min(self._img_w, r)
        b = min(self._img_h, b)

        if r - l >= mc and b - t >= mc:
            self._crop = QRectF(l, t, r - l, b - t)


class CropDialog(QDialog):
    """Dialog for interactively cropping an image."""

    def __init__(
        self, pixmap: QPixmap, palette: dict | None = None, parent=None
    ):
        super().__init__(parent)
        p = palette or DARK
        self._pal = p
        self.setWindowTitle("裁剪图片")
        self.setMinimumSize(700, 500)
        self.resize(960, 680)
        self.setModal(True)

        bg = p["bg"]
        text = p["text"]
        text_sec = p["text_sec"]
        text_dim = p["text_dim"]
        surface = p["surface"]
        border = p["border"]
        surface_hover = p["surface_hover"]

        self.setStyleSheet(f"QDialog {{ background: {bg}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # ── top bar: ratio presets + size info ──
        top = QHBoxLayout()
        top.setSpacing(6)
        ratio_lbl = QLabel("比例")
        ratio_lbl.setStyleSheet(
            f"color: {text_sec}; font-size: 12px; font-weight: 600;"
            "background: transparent;"
        )
        top.addWidget(ratio_lbl)

        btn_style = (
            f"QPushButton {{ background: {surface}; color: {text_sec};"
            f"  border: 1px solid {border}; border-radius: 6px;"
            f"  font-size: 12px; padding: 4px 12px; }}"
            f"QPushButton:hover {{ background: {surface_hover}; color: {text}; }}"
            f"QPushButton:checked {{ background: {p['accent_bg']};"
            f"  color: {p['accent']}; border-color: {p['accent_border']}; }}"
        )
        ratios = [
            ("自由", 0.0),
            ("1 : 1", 1.0),
            ("4 : 3", 4.0 / 3.0),
            ("3 : 4", 3.0 / 4.0),
            ("16 : 9", 16.0 / 9.0),
            ("9 : 16", 9.0 / 16.0),
        ]
        self._ratio_btns: list[QPushButton] = []
        for label, ratio in ratios:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setFixedHeight(30)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setStyleSheet(btn_style)
            btn.clicked.connect(
                lambda _, r=ratio, b=btn: self._set_ratio(r, b)
            )
            self._ratio_btns.append(btn)
            top.addWidget(btn)
        self._ratio_btns[0].setChecked(True)

        top.addStretch()
        self._size_lbl = QLabel()
        self._size_lbl.setStyleSheet(
            f"color: {text_dim}; font-size: 12px; background: transparent;"
            "font-family: Consolas, monospace;"
        )
        top.addWidget(self._size_lbl)
        root.addLayout(top)

        # ── canvas ──
        self._canvas = _CropCanvas(pixmap)
        self._canvas.setStyleSheet(f"background: {p['image_placeholder']};")
        self._canvas.crop_changed.connect(self._update_size)
        root.addWidget(self._canvas, stretch=1)

        # ── bottom bar ──
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.setFixedHeight(36)
        cancel_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        cancel_btn.setStyleSheet(
            f"QPushButton {{ background: {surface}; color: {text_sec};"
            f"  border: 1px solid {border}; border-radius: 8px;"
            f"  font-size: 13px; padding: 0 24px; }}"
            f"QPushButton:hover {{ background: {surface_hover}; color: {text}; }}"
        )
        cancel_btn.clicked.connect(self.reject)
        bottom.addWidget(cancel_btn)

        ok_btn = QPushButton("确认裁剪")
        ok_btn.setFixedHeight(36)
        ok_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        ok_btn.setStyleSheet(
            f"QPushButton {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: none; border-radius: 8px; font-size: 13px;"
            f"  font-weight: 600; padding: 0 28px; }}"
            f"QPushButton:hover {{ background: {p['accent_grad_h']}; }}"
        )
        ok_btn.clicked.connect(self.accept)
        bottom.addWidget(ok_btn)

        root.addLayout(bottom)
        self._update_size()

    def _set_ratio(self, ratio: float, btn: QPushButton):
        for b in self._ratio_btns:
            b.setChecked(b is btn)
        self._canvas.set_ratio(ratio)

    def _update_size(self):
        l, t, r, b = self._canvas.get_crop()
        self._size_lbl.setText(f"{r - l} \u00d7 {b - t} px")

    def get_crop(self) -> tuple[int, int, int, int]:
        return self._canvas.get_crop()
