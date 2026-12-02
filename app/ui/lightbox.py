from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
)
from PySide6.QtGui import QPixmap, QWheelEvent, QMouseEvent, QKeyEvent, QCursor, QPainter
from PySide6.QtCore import Qt, QTimer


class _ZoomView(QGraphicsView):
    """Graphics view with scroll-to-zoom and drag panning."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._zoom = 1.0
        self._min_zoom = 0.1
        self._max_zoom = 10.0
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)

    def wheelEvent(self, event: QWheelEvent):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        new_zoom = self._zoom * factor
        if self._min_zoom <= new_zoom <= self._max_zoom:
            self._zoom = new_zoom
            self.scale(factor, factor)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        self.fit_image()

    def reset_zoom(self):
        self.resetTransform()
        self._zoom = 1.0

    def fit_image(self):
        if self.scene() and not self.scene().sceneRect().isEmpty():
            self.fitInView(
                self.scene().sceneRect(),
                Qt.AspectRatioMode.KeepAspectRatio,
            )
            self._zoom = 1.0


class LightboxDialog(QDialog):
    """Fullscreen / large overlay dialog for viewing an image with zoom."""

    def __init__(self, pixmap: QPixmap, filename: str = "",
                 palette: dict | None = None, parent=None):
        super().__init__(parent)
        self._pal = palette or {}
        self.setWindowTitle(filename or "图片查看")
        self.setMinimumSize(800, 600)
        self.resize(1200, 800)
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)

        bg = self._pal.get("bg", "#131316")
        text = self._pal.get("text", "#e8e8ed")
        text_dim = self._pal.get("text_dim", "#6a6a74")
        surface = self._pal.get("surface", "#1e1e23")
        border = self._pal.get("border", "#2e2e36")
        surface_hover = self._pal.get("surface_hover", "#28282e")

        self.setStyleSheet(f"QDialog {{ background: {bg}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._scene = QGraphicsScene(self)
        self._pixmap_item = QGraphicsPixmapItem(pixmap)
        self._scene.addItem(self._pixmap_item)
        self._scene.setSceneRect(self._pixmap_item.boundingRect())

        self._view = _ZoomView()
        self._view.setScene(self._scene)
        self._view.setStyleSheet(f"QGraphicsView {{ border: none; background: {bg}; }}")
        layout.addWidget(self._view, stretch=1)

        bar = QHBoxLayout()
        bar.setContentsMargins(16, 8, 16, 8)
        bar.setSpacing(12)

        info = QLabel(f"{filename}    {pixmap.width()} x {pixmap.height()} px")
        info.setStyleSheet(f"color: {text_dim}; font-size: 12px; background: transparent;")
        bar.addWidget(info)
        bar.addStretch()

        btn_style = (
            f"QPushButton {{ background: {surface}; color: {text};"
            f"  border: 1px solid {border}; border-radius: 6px;"
            f"  padding: 4px 14px; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {surface_hover}; }}"
        )

        fit_btn = QPushButton("适应窗口")
        fit_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        fit_btn.setStyleSheet(btn_style)
        fit_btn.clicked.connect(self._fit)
        bar.addWidget(fit_btn)

        actual_btn = QPushButton("实际大小")
        actual_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        actual_btn.setStyleSheet(btn_style)
        actual_btn.clicked.connect(self._actual_size)
        bar.addWidget(actual_btn)

        close_btn = QPushButton("关闭  (Esc)")
        close_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close_btn.setStyleSheet(btn_style)
        close_btn.clicked.connect(self.close)
        bar.addWidget(close_btn)

        layout.addLayout(bar)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(50, self._view.fit_image)

    def _fit(self):
        self._view.fit_image()

    def _actual_size(self):
        self._view.reset_zoom()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in (Qt.Key.Key_F11, Qt.Key.Key_F):
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()
            QTimer.singleShot(100, self._view.fit_image)
        else:
            super().keyPressEvent(event)
