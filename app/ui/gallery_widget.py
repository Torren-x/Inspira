import os

from PySide6.QtWidgets import (
    QWidget, QScrollArea, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QFrame, QPushButton, QSizePolicy,
)
from PySide6.QtGui import QPixmap, QMouseEvent, QKeyEvent, QColor, QPainter
from PySide6.QtCore import (
    Signal, Qt, QSize, QTimer, QPropertyAnimation, QEasingCurve,
    QObject, QRunnable, QThreadPool,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect

from app.ui.theme import DARK


_thumb_dir: str | None = None

_swatch_cache: dict[tuple[str, int, int], QPixmap] = {}


def _repolish(widget: QWidget):
    """Re-evaluate the stylesheet for *widget* after a dynamic property change."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def _swatch_pixmap(color: str, w: int = 16, h: int = 16) -> QPixmap:
    """Rounded colour chip, cached per colour+size.

    Drawing these once and reusing the pixmap avoids a per-widget stylesheet
    parse for every swatch on every card.
    """
    key = (color, w, h)
    cached = _swatch_cache.get(key)
    if cached is not None:
        return cached

    dpr = 2
    pix = QPixmap(w * dpr, h * dpr)
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(0, 0, w * dpr, h * dpr, 3 * dpr, 3 * dpr)
    painter.end()

    _swatch_cache[key] = pix
    return pix


def set_thumb_dir(path: str):
    global _thumb_dir
    _thumb_dir = path
    os.makedirs(path, exist_ok=True)


def invalidate_thumbnail(stored_path: str):
    """Delete cached thumbnail so it gets regenerated on next load."""
    if _thumb_dir is None:
        return
    base = os.path.splitext(os.path.basename(stored_path))[0]
    thumb_path = os.path.join(_thumb_dir, f"{base}.jpg")
    try:
        if os.path.exists(thumb_path):
            os.remove(thumb_path)
    except OSError:
        pass


def _thumb_path(stored_path: str) -> str | None:
    """Return the cached thumbnail path, or None if it doesn't exist yet."""
    if _thumb_dir is None:
        return None
    base = os.path.splitext(os.path.basename(stored_path))[0]
    thumb_path = os.path.join(_thumb_dir, f"{base}.jpg")
    return thumb_path if os.path.exists(thumb_path) else None


def _generate_thumb(stored_path: str, max_w: int, max_h: int) -> str | None:
    """Generate a cached JPEG thumbnail. Runs off the UI thread; returns the
    thumbnail path on success, or None on failure."""
    if _thumb_dir is None:
        return None
    base = os.path.splitext(os.path.basename(stored_path))[0]
    thumb_path = os.path.join(_thumb_dir, f"{base}.jpg")
    try:
        from PIL import Image as PILImage
        img = PILImage.open(stored_path)
        img.thumbnail((max_w * 2, max_h * 2), PILImage.Resampling.LANCZOS)
        img.convert("RGB").save(thumb_path, "JPEG", quality=85)
        return thumb_path
    except Exception:
        return None


class _ThumbSignals(QObject):
    ready = Signal(int, object)  # image_id, thumb_path (str or None)


class _ThumbTask(QRunnable):
    """Background thumbnail generator. Emits `ready` from the worker thread;
    the gallery then loads the (already downsampled) file on the UI thread."""

    def __init__(self, image_id: int, stored_path: str, max_w: int, max_h: int):
        super().__init__()
        self._image_id = image_id
        self._stored_path = stored_path
        self._max_w = max_w
        self._max_h = max_h
        self.signals = _ThumbSignals()

    def run(self):
        thumb_path = _generate_thumb(self._stored_path, self._max_w, self._max_h)
        self.signals.ready.emit(self._image_id, thumb_path)


def _card_stylesheet(p: dict) -> str:
    """One stylesheet covering every card state, set once on the gallery.

    Cards carry `sel`/`fav` dynamic properties and the attribute selectors below
    switch their look, so changing state costs an unpolish/polish instead of a
    fresh stylesheet parse per card.
    """
    return (
        f"#thumbCard {{ background: {p['card_bg']};"
        f"  border: 1px solid {p['card_border']}; border-radius: 12px; }}"
        f"#thumbCard:hover {{ background: {p['card_hover_bg']};"
        f"  border: 1px solid {p['card_hover_border']}; }}"
        f"#thumbCard[sel=\"true\"] {{ background: {p['card_sel_bg']};"
        f"  border: 1px solid {p['card_sel_border']}; }}"
        f"#thumbImage {{ background: {p['thumb_bg']}; border-radius: 8px; }}"
        f"#promptPreview {{ color: {p['text_dim']}; font-size: 11px;"
        "  background: transparent; }"
        f"#thumbCard[sel=\"true\"] #promptPreview {{ color: {p['text_sec']}; }}"
        f"#tagLabel {{ background: {p['surface_hover']}; color: {p['text_sec']};"
        "  border-radius: 9px; font-size: 11px; padding: 0 6px; }"
        f"#thumbCard[sel=\"true\"] #tagLabel {{ background: {p['accent_bg']};"
        f"  color: {p['tag_text']}; }}"
        "#cardDelBtn { background: rgba(0,0,0,0.5); color: white;"
        "  border: none; border-radius: 12px; font-size: 14px; font-weight: bold; }"
        "#cardDelBtn:hover { background: rgba(220,50,50,0.85); }"
        "#cardFavBtn { background: rgba(0,0,0,0.45); color: rgba(255,255,255,0.8);"
        "  border: none; border-radius: 13px; font-size: 15px;"
        "  font-family: 'Segoe UI Symbol', 'Segoe UI Emoji'; }"
        "#cardFavBtn[fav=\"true\"] { color: #f5c842; }"
        "#cardFavBtn:hover { background: rgba(0,0,0,0.65); color: #f5c842; }"
        "#cardCheck { background: rgba(0,0,0,0.45);"
        "  border: 2px solid rgba(255,255,255,0.85); border-radius: 12px; }"
        f"#cardCheck[on=\"true\"] {{ background: {p['accent']}; color: white;"
        "  border: 2px solid white; border-radius: 12px;"
        "  font-size: 14px; font-weight: bold; }"
    )


class _ThumbCard(QFrame):
    clicked = Signal(int)
    delete_requested = Signal(int)
    favorite_toggled = Signal(int)
    check_toggled = Signal(int)

    CARD_W = 220
    THUMB_H = 180

    def __init__(self, image_data: dict, palette: dict, parent=None):
        super().__init__(parent)
        self.image_id: int = image_data["id"]
        self._pal = palette
        self._selected = False
        self._favorite = bool(image_data.get("favorite"))
        self._check_mode = False
        self._checked = False

        self.setFixedSize(self.CARD_W, self.THUMB_H + 52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("thumbCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(0)

        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(self.CARD_W - 12, self.THUMB_H)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setObjectName("thumbImage")
        self._stored_path = image_data["stored_path"]
        layout.addWidget(self.thumb_label)

        layout.addSpacing(5)

        # Row 1: tags (left) + color swatches (right)
        row1 = QHBoxLayout()
        row1.setContentsMargins(2, 0, 2, 0)
        row1.setSpacing(0)

        tag_names = image_data.get("tag_names") or ""
        tags = [t.strip() for t in tag_names.split(",") if t.strip()] if tag_names else []
        self._tag_labels: list[QLabel] = []
        tags_box = QHBoxLayout()
        tags_box.setSpacing(4)
        tags_box.setContentsMargins(0, 0, 0, 0)
        for tag_text in tags[:3]:
            display = tag_text if len(tag_text) <= 6 else tag_text[:5] + "\u2026"
            tag_lbl = QLabel(display)
            tag_lbl.setObjectName("tagLabel")
            tag_lbl.setFixedHeight(18)
            tag_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tag_lbl.adjustSize()
            tag_lbl.setFixedWidth(min(max(tag_lbl.sizeHint().width() + 12, 30), 60))
            self._tag_labels.append(tag_lbl)
            tags_box.addWidget(tag_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)
        row1.addLayout(tags_box)

        row1.addStretch()

        colors_box = QHBoxLayout()
        colors_box.setSpacing(3)
        self._swatches: list[tuple[QLabel, str | None]] = []
        for key in ("color1", "color2", "color3"):
            hex_color = image_data.get(key)
            swatch = QLabel()
            swatch.setFixedSize(16, 16)
            swatch.setPixmap(
                _swatch_pixmap(
                    hex_color or palette.get("surface_hover", "#28282e")
                )
            )
            self._swatches.append((swatch, hex_color))
            colors_box.addWidget(swatch)
        row1.addLayout(colors_box)

        layout.addLayout(row1)

        # Row 2: prompt preview
        prompt_text = image_data.get("prompt") or ""
        preview = prompt_text[:28] + "..." if len(prompt_text) > 28 else prompt_text
        self.prompt_lbl = QLabel(preview)
        self.prompt_lbl.setObjectName("promptPreview")
        self.prompt_lbl.setContentsMargins(2, 2, 2, 0)
        layout.addWidget(self.prompt_lbl)

        # Favorite button (overlay, top-left corner)
        self._fav_btn = QPushButton()
        self._fav_btn.setParent(self)
        self._fav_btn.setFixedSize(26, 26)
        self._fav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fav_btn.setObjectName("cardFavBtn")
        self._fav_btn.setProperty("fav", "false")
        self._fav_btn.clicked.connect(lambda: self.favorite_toggled.emit(self.image_id))
        self._fav_btn.move(8, 8)
        self._update_fav_icon()

        # Delete button (overlay, top-right corner, visible on hover)
        self._del_btn = QPushButton("\u00d7")
        self._del_btn.setParent(self)
        self._del_btn.setFixedSize(24, 24)
        self._del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._del_btn.setObjectName("cardDelBtn")
        self._del_btn.clicked.connect(lambda: self.delete_requested.emit(self.image_id))
        self._del_btn.move(self.CARD_W - 32, 8)
        self._del_btn.hide()

        # Check badge (overlay, top-left corner, only visible in multi-select).
        self._check_badge = QLabel(self)
        self._check_badge.setFixedSize(24, 24)
        self._check_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._check_badge.setObjectName("cardCheck")
        self._check_badge.setProperty("on", "false")
        self._check_badge.move(8, 8)
        self._check_badge.hide()

        self._apply_style()

    def set_selected(self, selected: bool):
        self._selected = selected
        self._apply_style()

    def _update_fav_icon(self):
        self._fav_btn.setText("\u2605" if self._favorite else "\u2606")
        want = "true" if self._favorite else "false"
        if self._fav_btn.property("fav") != want:
            self._fav_btn.setProperty("fav", want)
            _repolish(self._fav_btn)
        if self._favorite:
            self._fav_btn.show()
        else:
            self._fav_btn.hide()

    def set_favorite(self, fav: bool):
        self._favorite = fav
        self._update_fav_icon()
        self._apply_style()

    def set_check_mode(self, enabled: bool):
        self._check_mode = enabled
        if enabled:
            self._del_btn.hide()
            self._fav_btn.hide()
            self._update_check_badge()
            self._check_badge.show()
            self._check_badge.raise_()
        else:
            self._checked = False
            self._check_badge.hide()
            self._update_fav_icon()
        self._apply_style()

    def set_checked(self, checked: bool):
        self._checked = checked
        self._update_check_badge()
        self._apply_style()

    def is_checked(self) -> bool:
        return self._checked

    def _update_check_badge(self):
        self._check_badge.setText("✓" if self._checked else "")
        want = "true" if self._checked else "false"
        if self._check_badge.property("on") != want:
            self._check_badge.setProperty("on", want)
            _repolish(self._check_badge)

    def enterEvent(self, event):
        if not self._check_mode:
            self._del_btn.show()
            self._del_btn.raise_()
            self._fav_btn.show()
            self._fav_btn.raise_()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self._check_mode:
            self._del_btn.hide()
            if not self._favorite:
                self._fav_btn.hide()
        super().leaveEvent(event)

    def _apply_style(self):
        highlight = self._selected or (self._check_mode and self._checked)
        want = "true" if highlight else "false"
        if self.property("sel") != want:
            self.setProperty("sel", want)
            _repolish(self)

    def load_thumbnail(self) -> bool:
        """Display the cached thumbnail if present. Returns False when the
        thumbnail still needs to be generated in the background."""
        path = _thumb_path(self._stored_path)
        if path is None:
            self.thumb_label.clear()
            return False
        self.set_thumbnail(path)
        return True

    def set_thumbnail(self, path: str | None):
        """Display a (small) thumbnail file with a fast, non-blocking scale."""
        if not path:
            self.thumb_label.clear()
            return
        pix = QPixmap(path)
        if pix.isNull():
            self.thumb_label.clear()
            return
        pix = pix.scaled(
            self.CARD_W - 12, self.THUMB_H,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        self.thumb_label.setPixmap(pix)

    def apply_theme(self, pal: dict):
        self._pal = pal
        fallback = pal.get("surface_hover", "#28282e")
        for swatch, hex_color in self._swatches:
            if hex_color is None:
                swatch.setPixmap(_swatch_pixmap(fallback))
        self._apply_style()

    def mousePressEvent(self, event: QMouseEvent):
        if self._check_mode:
            self.check_toggled.emit(self.image_id)
        else:
            self.clicked.emit(self.image_id)
        super().mousePressEvent(event)


class _EmptyPlaceholder(QWidget):
    def __init__(self, palette: dict, parent=None):
        super().__init__(parent)
        self._pal = palette
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon = QLabel("\U0001f3a8")
        icon.setStyleSheet("font-size: 48px; background: transparent;")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)

        self._title = QLabel("还没有图片")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._title)

        self._sub = QLabel("点击上方「上传图片」开始构建你的灵感库")
        self._sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._sub)

        self.apply_theme(palette)

    def apply_theme(self, p: dict):
        self._pal = p
        self._title.setStyleSheet(
            f"color: {p['text_sec']}; font-size: 18px; font-weight: 600; background: transparent;"
        )
        self._sub.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 13px; background: transparent;"
        )


class GalleryWidget(QScrollArea):
    image_selected = Signal(int)
    image_delete_requested = Signal(int)
    favorite_toggled = Signal(int)
    selection_count_changed = Signal(int)
    batch_delete_requested = Signal()

    _GRID_MARGIN = 20
    _GRID_SPACING = 16

    def __init__(self, palette: dict | None = None, parent=None):
        super().__init__(parent)
        self._pal = palette or DARK
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setObjectName("galleryScroll")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._container = QWidget()
        self._container.setObjectName("galleryContainer")
        self._main_layout = QVBoxLayout(self._container)
        self._main_layout.setContentsMargins(
            self._GRID_MARGIN, self._GRID_MARGIN,
            self._GRID_MARGIN, self._GRID_MARGIN,
        )
        self.setWidget(self._container)

        self._grid = QGridLayout()
        self._grid.setSpacing(self._GRID_SPACING)
        self._main_layout.addLayout(self._grid)
        self._main_layout.addStretch()

        self._cards: dict[int, _ThumbCard] = {}
        self._ordered_ids: list[int] = []
        self._current_cols = 0
        self._selected_id: int | None = None
        self._placeholder: _EmptyPlaceholder | None = None
        self._pending_creates: list[dict] = []
        self._pending_loads: list[_ThumbCard] = []
        self._deferred_scroll_id: int | None = None
        self._delete_anim: QPropertyAnimation | None = None
        self._multi_select = False
        self._checked_ids: set[int] = set()
        self._thumb_tasks: dict[int, _ThumbTask] = {}

        self.apply_theme(self._pal)

    def apply_theme(self, p: dict):
        self._pal = p
        # Card rules live on the container so all cards share a single parse
        # instead of each card carrying its own stylesheet.
        self._container.setStyleSheet(
            f"#galleryContainer {{ background: {p['bg']}; }}"
            + _card_stylesheet(p)
        )
        self.setStyleSheet(
            f"#galleryScroll {{ border: none; background: {p['bg']}; }}"
            f"QScrollBar:vertical {{"
            f"  background: transparent; width: 14px; margin: 4px 2px; }}"
            f"QScrollBar::handle:vertical {{"
            f"  background: {p['scrollbar']}; border-radius: 6px; min-height: 40px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: {p['scrollbar_hover']}; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}"
        )
        for card in self._cards.values():
            card.apply_theme(p)
        if self._placeholder:
            self._placeholder.apply_theme(p)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        new_cols = self._calc_cols()
        if new_cols > 0 and new_cols != self._current_cols:
            self._current_cols = new_cols
            self._relayout_grid()

    def _calc_cols(self) -> int:
        available = self.viewport().width() - self._GRID_MARGIN * 2
        slot = _ThumbCard.CARD_W + self._GRID_SPACING
        return max(1, available // slot) if slot > 0 else 4

    def _relayout_grid(self):
        if not self._ordered_ids:
            return
        for image_id in self._ordered_ids:
            card = self._cards.get(image_id)
            if card:
                self._grid.removeWidget(card)
        for idx, image_id in enumerate(self._ordered_ids):
            card = self._cards.get(image_id)
            if card:
                row, col = divmod(idx, self._current_cols)
                self._grid.addWidget(card, row, col, Qt.AlignmentFlag.AlignTop)

    def load_images(self, images: list[dict], scroll_to_id: int | None = None):
        self._pending_creates.clear()
        self._pending_loads.clear()
        self._deferred_scroll_id = scroll_to_id

        for card in self._cards.values():
            self._grid.removeWidget(card)
            card.deleteLater()
        self._cards.clear()
        self._ordered_ids.clear()
        self._selected_id = None
        self._checked_ids.clear()

        if self._placeholder:
            self._main_layout.removeWidget(self._placeholder)
            self._placeholder.deleteLater()
            self._placeholder = None

        if not images:
            self._placeholder = _EmptyPlaceholder(self._pal, self._container)
            self._main_layout.insertWidget(0, self._placeholder)
            return

        cols = self._calc_cols()
        self._current_cols = cols
        self._pending_creates = list(images)

        if scroll_to_id is None:
            self.verticalScrollBar().setValue(0)
        self._process_pending()

    def _process_pending(self):
        _CARD_BATCH = 20
        _THUMB_BATCH = 8

        if self._pending_creates:
            batch = self._pending_creates[:_CARD_BATCH]
            self._pending_creates = self._pending_creates[_CARD_BATCH:]
            start_idx = len(self._ordered_ids)
            cols = self._current_cols

            for i, img in enumerate(batch):
                card = _ThumbCard(img, self._pal, self._container)
                card.clicked.connect(self._on_card_click)
                card.delete_requested.connect(self.image_delete_requested.emit)
                card.favorite_toggled.connect(self.favorite_toggled.emit)
                card.check_toggled.connect(self._on_card_check)
                if self._multi_select:
                    card.set_check_mode(True)
                    card.set_checked(img["id"] in self._checked_ids)
                row, col = divmod(start_idx + i, cols)
                self._grid.addWidget(card, row, col, Qt.AlignmentFlag.AlignTop)
                self._cards[img["id"]] = card
                self._ordered_ids.append(img["id"])
                self._pending_loads.append(card)

        if self._pending_loads:
            batch = self._pending_loads[:_THUMB_BATCH]
            self._pending_loads = self._pending_loads[_THUMB_BATCH:]
            for card in batch:
                if not card.load_thumbnail():
                    self._request_thumbnail(card.image_id, card._stored_path)

        if self._pending_creates or self._pending_loads:
            QTimer.singleShot(0, self._process_pending)
        elif self._deferred_scroll_id is not None:
            sid = self._deferred_scroll_id
            self._deferred_scroll_id = None
            QTimer.singleShot(0, lambda: self.scroll_to_image(sid))

    def _request_thumbnail(self, image_id: int, stored_path: str):
        """Enqueue background thumbnail generation (deduplicated per image)."""
        if image_id in self._thumb_tasks:
            return
        task = _ThumbTask(
            image_id, stored_path, _ThumbCard.CARD_W - 12, _ThumbCard.THUMB_H,
        )
        task.signals.ready.connect(self._on_thumb_ready)
        self._thumb_tasks[image_id] = task
        QThreadPool.globalInstance().start(task)

    def _on_thumb_ready(self, image_id: int, thumb_path):
        self._thumb_tasks.pop(image_id, None)
        card = self._cards.get(image_id)
        if card is not None:
            card.set_thumbnail(thumb_path)

    def has_card(self, image_id: int) -> bool:
        return image_id in self._cards

    def remove_image(self, image_id: int, scroll_to_id: int | None = None):
        """Remove a single card in place (fade-out + grid re-flow), without
        rebuilding the whole gallery. Optionally scroll to a neighbor after."""
        card = self._cards.get(image_id)
        if card is None:
            return

        def _finalize():
            self._grid.removeWidget(card)
            card.deleteLater()
            self._cards.pop(image_id, None)
            try:
                self._ordered_ids.remove(image_id)
            except ValueError:
                pass
            if self._selected_id == image_id:
                self._selected_id = None
            self._relayout_grid()

            if not self._ordered_ids:
                if self._placeholder is None:
                    self._placeholder = _EmptyPlaceholder(self._pal, self._container)
                    self._main_layout.insertWidget(0, self._placeholder)
            elif scroll_to_id is not None and scroll_to_id in self._cards:
                QTimer.singleShot(0, lambda: self.scroll_to_image(scroll_to_id))

        # Fade the card out, then finalize removal + re-flow.
        effect = QGraphicsOpacityEffect(card)
        card.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", card)
        anim.setDuration(160)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(_finalize)
        # Keep a reference so the animation isn't garbage-collected mid-flight.
        self._delete_anim = anim
        anim.start()

    def update_card_favorite(self, image_id: int, fav: bool):
        card = self._cards.get(image_id)
        if card:
            card.set_favorite(fav)

    # ── Multi-select ──────────────────────────────────────

    def set_multi_select_mode(self, enabled: bool):
        self._multi_select = enabled
        if not enabled:
            self._checked_ids.clear()
        for card in self._cards.values():
            card.set_check_mode(enabled)
        self.selection_count_changed.emit(0)

    def _on_card_check(self, image_id: int):
        if image_id in self._checked_ids:
            self._checked_ids.discard(image_id)
            checked = False
        else:
            self._checked_ids.add(image_id)
            checked = True
        card = self._cards.get(image_id)
        if card:
            card.set_checked(checked)
        self.selection_count_changed.emit(len(self._checked_ids))

    def select_all(self):
        for image_id in self._ordered_ids:
            self._checked_ids.add(image_id)
            card = self._cards.get(image_id)
            if card:
                card.set_checked(True)
        self.selection_count_changed.emit(len(self._checked_ids))

    def clear_checks(self):
        self._checked_ids.clear()
        for card in self._cards.values():
            card.set_checked(False)
        self.selection_count_changed.emit(0)

    def checked_ids(self) -> list[int]:
        return list(self._checked_ids)

    def update_selection(self, image_id: int):
        """Visually select a card without emitting image_selected."""
        if self._selected_id is not None and self._selected_id in self._cards:
            self._cards[self._selected_id].set_selected(False)
        self._selected_id = image_id
        if image_id in self._cards:
            self._cards[image_id].set_selected(True)

    def scroll_to_image(self, image_id: int):
        """Select and scroll the viewport so the card is visible."""
        self.update_selection(image_id)
        card = self._cards.get(image_id)
        if not card:
            return
        # Force the grid/container layout to settle first; otherwise the
        # scrollbar's range is still stale and setValue() gets clamped to an
        # old maximum, leaving us at the wrong position.
        layout = self._container.layout()
        if layout is not None:
            layout.activate()
        self._container.adjustSize()
        y = card.mapTo(self._container, card.rect().topLeft()).y()
        viewport_h = self.viewport().height()
        self.verticalScrollBar().setValue(max(0, y - viewport_h // 3))

    def keyPressEvent(self, event: QKeyEvent):
        if not self._ordered_ids:
            super().keyPressEvent(event)
            return

        key = event.key()
        if self._multi_select and key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if self._checked_ids:
                self.batch_delete_requested.emit()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._navigate(key)
        elif key == Qt.Key.Key_Return or key == Qt.Key.Key_Enter:
            if self._selected_id is not None:
                self.image_selected.emit(self._selected_id)
        else:
            super().keyPressEvent(event)

    def _navigate(self, key):
        if not self._ordered_ids:
            return
        cols = max(self._current_cols, 1)
        if self._selected_id is None:
            idx = 0
        else:
            try:
                idx = self._ordered_ids.index(self._selected_id)
            except ValueError:
                idx = 0
            if key == Qt.Key.Key_Right:
                idx += 1
            elif key == Qt.Key.Key_Left:
                idx -= 1
            elif key == Qt.Key.Key_Down:
                idx += cols
            elif key == Qt.Key.Key_Up:
                idx -= cols
        idx = max(0, min(idx, len(self._ordered_ids) - 1))
        new_id = self._ordered_ids[idx]
        self._on_card_click(new_id)
        card = self._cards.get(new_id)
        if card:
            self.ensureWidgetVisible(card)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _on_card_click(self, image_id: int):
        if self._selected_id is not None and self._selected_id in self._cards:
            self._cards[self._selected_id].set_selected(False)
        self._selected_id = image_id
        if image_id in self._cards:
            self._cards[image_id].set_selected(True)
        self.image_selected.emit(image_id)
