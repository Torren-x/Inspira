import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QLineEdit,
    QPushButton, QScrollArea, QApplication,
)
from PySide6.QtGui import QPixmap, QPixmapCache, QCursor, QMouseEvent, QKeyEvent, QShortcut
from PySide6.QtCore import Signal, Qt, QTimer

from app.database import Database
from app.ui.tag_widget import TagInput
from app.ui.widgets import SectionTitle
from app.ui.lightbox import LightboxDialog
from app.ui.theme import DARK, FONT_STACK_CSS


def _save_pil(img, path: str):
    """Save a PIL Image, preserving format based on file extension."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".jpg", ".jpeg"):
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(path, "JPEG", quality=95)
    elif ext == ".webp":
        img.save(path, "WEBP", quality=95)
    else:
        img.save(path, "PNG")


class _ClickablePreview(QLabel):
    """Image preview label that emits double-click to open lightbox."""
    double_clicked = Signal()

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


class DetailPanel(QWidget):
    """Full-page detail view for a single image."""

    back_requested = Signal()
    image_deleted = Signal(int)
    image_updated = Signal()
    tags_updated = Signal(int)  # emitted when tags change (no page jump)
    ai_analyze_requested = Signal(int, str)
    favorite_toggled = Signal(int)
    navigate_requested = Signal(int)  # +1 = next, -1 = prev
    image_file_changed = Signal(int)  # emitted after rotation / crop

    def __init__(self, db: Database, palette: dict | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self._pal = palette or DARK
        self._current_id: int | None = None
        self._current_path: str | None = None
        self._original_pix: QPixmap | None = None
        self._sections: list[SectionTitle] = []

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(100)
        self._resize_timer.timeout.connect(self._rescale_preview)

        self._build_ui()
        self.apply_theme(self._pal)

    def _build_ui(self):
        p = self._pal

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Back bar with navigation
        back_bar = QHBoxLayout()
        back_bar.setContentsMargins(24, 14, 24, 10)
        self._back_btn = QPushButton("\u2190 返回灵感库")
        self._back_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._back_btn.setFixedHeight(34)
        self._back_btn.clicked.connect(self._on_back_clicked)
        back_bar.addWidget(self._back_btn)

        back_bar.addStretch()

        self._prev_btn = QPushButton("\u276e  上一张")
        self._prev_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._prev_btn.setFixedHeight(34)
        self._prev_btn.clicked.connect(self._on_prev_clicked)
        back_bar.addWidget(self._prev_btn)

        self._pos_label = QLabel("")
        self._pos_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pos_label.setFixedWidth(80)
        back_bar.addWidget(self._pos_label)

        self._next_btn = QPushButton("下一张  \u276f")
        self._next_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._next_btn.setFixedHeight(34)
        self._next_btn.clicked.connect(self._on_next_clicked)
        back_bar.addWidget(self._next_btn)

        root.addLayout(back_bar)

        # Scrollable content
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll = scroll
        root.addWidget(scroll, stretch=1)

        container = QWidget()
        container.setObjectName("detailContainer")
        scroll.setWidget(container)

        body = QHBoxLayout(container)
        body.setContentsMargins(40, 10, 40, 30)
        body.setSpacing(36)

        # ── Left: large image ──
        left = QVBoxLayout()
        left.setSpacing(12)
        self._preview = _ClickablePreview()
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setMinimumSize(480, 400)
        self._preview.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._preview.double_clicked.connect(self._open_lightbox)
        left.addWidget(self._preview, stretch=1)

        view_row = QHBoxLayout()
        view_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._view_btn = QPushButton("查看大图")
        self._view_btn.setFixedSize(100, 30)
        self._view_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._view_btn.clicked.connect(self._open_lightbox)
        view_row.addWidget(self._view_btn)
        left.addLayout(view_row)

        edit_row = QHBoxLayout()
        edit_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        edit_row.setSpacing(8)

        self._rotate_left_btn = QPushButton("\u21b6 左旋")
        self._rotate_left_btn.setFixedSize(80, 30)
        self._rotate_left_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._rotate_left_btn.setToolTip("逆时针旋转 90\u00b0")
        self._rotate_left_btn.clicked.connect(self._on_rotate_left)
        edit_row.addWidget(self._rotate_left_btn)

        self._rotate_right_btn = QPushButton("\u21b7 右旋")
        self._rotate_right_btn.setFixedSize(80, 30)
        self._rotate_right_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._rotate_right_btn.setToolTip("顺时针旋转 90\u00b0")
        self._rotate_right_btn.clicked.connect(self._on_rotate_right)
        edit_row.addWidget(self._rotate_right_btn)

        self._crop_btn = QPushButton("\u2702 裁剪")
        self._crop_btn.setFixedSize(80, 30)
        self._crop_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._crop_btn.setToolTip("裁剪图片")
        self._crop_btn.clicked.connect(self._on_crop)
        edit_row.addWidget(self._crop_btn)

        left.addLayout(edit_row)

        self._filename_lbl = QLabel()
        self._filename_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self._filename_lbl)

        self._meta_lbl = QLabel()
        self._meta_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self._meta_lbl)

        # Favorite button under the image
        fav_row = QHBoxLayout()
        fav_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._fav_btn = QPushButton()
        self._fav_btn.setFixedSize(120, 34)
        self._fav_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._fav_btn.clicked.connect(self._on_toggle_fav)
        fav_row.addWidget(self._fav_btn)
        left.addLayout(fav_row)

        body.addLayout(left, stretch=5)

        # ── Right: metadata ──
        right = QVBoxLayout()
        right.setSpacing(0)

        # Color palette
        s_color = SectionTitle("COLOR PALETTE", p)
        self._sections.append(s_color)
        right.addWidget(s_color)
        right.addSpacing(8)

        color_row = QHBoxLayout()
        color_row.setSpacing(12)
        self._swatches: list[QLabel] = []
        self._hex_labels: list[QLabel] = []
        self._copy_btns: list[QPushButton] = []
        for i in range(3):
            col = QVBoxLayout()
            col.setSpacing(4)
            col.setAlignment(Qt.AlignmentFlag.AlignCenter)
            swatch = QLabel()
            swatch.setFixedSize(80, 52)
            col.addWidget(swatch, alignment=Qt.AlignmentFlag.AlignCenter)
            hex_lbl = QLabel()
            hex_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(hex_lbl)
            copy_btn = QPushButton("复制")
            copy_btn.setFixedSize(72, 30)
            copy_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            copy_btn.clicked.connect(lambda checked, idx=i: self._copy_color(idx))
            col.addWidget(copy_btn, alignment=Qt.AlignmentFlag.AlignCenter)
            self._swatches.append(swatch)
            self._hex_labels.append(hex_lbl)
            self._copy_btns.append(copy_btn)
            color_row.addLayout(col)

        right.addLayout(color_row)
        right.addSpacing(24)

        # Tags
        s_tags = SectionTitle("TAGS", p)
        self._sections.append(s_tags)
        right.addWidget(s_tags)
        right.addSpacing(8)
        self._tag_input = TagInput(p)
        self._tag_input.tags_changed.connect(self._on_tags_changed)
        right.addWidget(self._tag_input)
        right.addSpacing(20)

        # Prompt
        s_prompt = SectionTitle("PROMPT", p)
        self._sections.append(s_prompt)
        right.addWidget(s_prompt)
        right.addSpacing(8)
        self._prompt_edit = QTextEdit()
        self._prompt_edit.setMinimumHeight(120)
        self._prompt_edit.setPlaceholderText("暂无 prompt...")
        right.addWidget(self._prompt_edit)
        right.addSpacing(12)

        # AI button
        self._ai_btn = QPushButton("\u2728 AI 反推 Prompt")
        self._ai_btn.setFixedHeight(40)
        self._ai_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._ai_btn.clicked.connect(self._on_ai_analyze)
        right.addWidget(self._ai_btn)
        right.addSpacing(20)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self._save_btn = QPushButton("保存修改")
        self._save_btn.setFixedHeight(38)
        self._save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self._save_btn, stretch=1)

        self._copy_prompt_btn = QPushButton("复制 Prompt")
        self._copy_prompt_btn.setFixedHeight(38)
        self._copy_prompt_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._copy_prompt_btn.clicked.connect(self._copy_prompt)
        btn_row.addWidget(self._copy_prompt_btn)

        self._del_btn = QPushButton("删除")
        self._del_btn.setFixedSize(70, 38)
        self._del_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._del_btn.clicked.connect(self._on_delete)
        btn_row.addWidget(self._del_btn)

        right.addLayout(btn_row)
        right.addStretch()

        body.addLayout(right, stretch=4)

        self._shortcut_save = QShortcut("Ctrl+S", self)
        self._shortcut_save.activated.connect(self._on_save)
        self._shortcut_copy = QShortcut("Ctrl+Shift+C", self)
        self._shortcut_copy.activated.connect(self._copy_prompt)
        self._shortcut_esc = QShortcut("Escape", self)
        self._shortcut_esc.activated.connect(self._on_back_clicked)
        self._shortcut_prev = QShortcut("Alt+Left", self)
        self._shortcut_prev.activated.connect(self._on_prev_clicked)
        self._shortcut_next = QShortcut("Alt+Right", self)
        self._shortcut_next.activated.connect(self._on_next_clicked)

    # ── Theme ──

    def apply_theme(self, p: dict):
        self._pal = p
        self.setStyleSheet(f"background: {p['bg']};")
        self._scroll.widget().setStyleSheet(f"#detailContainer {{ background: {p['bg']}; }}")
        nav_btn_style = (
            f"QPushButton {{ background: {p['input_bg']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  font-size: 13px; padding: 0 16px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
            f"QPushButton:disabled {{ color: {p['text_dim']};"
            f"  background: {p['surface']}; border-color: {p['border']}; }}"
        )
        self._back_btn.setStyleSheet(nav_btn_style)
        self._prev_btn.setStyleSheet(nav_btn_style)
        self._next_btn.setStyleSheet(nav_btn_style)
        self._pos_label.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 12px; background: transparent;"
        )
        self._scroll.setStyleSheet(
            f"QScrollArea {{ background: {p['bg']}; border: none; }}"
            f"QScrollBar:vertical {{"
            f"  background: transparent; width: 14px; margin: 4px 2px; }}"
            f"QScrollBar::handle:vertical {{"
            f"  background: {p['scrollbar']}; border-radius: 6px; min-height: 30px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: {p['scrollbar_hover']}; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}"
        )
        self._preview.setStyleSheet(
            f"background: {p['image_placeholder']}; border-radius: 14px;"
        )
        edit_btn_style = (
            f"QPushButton {{ background: {p['surface']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
        )
        self._view_btn.setStyleSheet(edit_btn_style)
        self._rotate_left_btn.setStyleSheet(edit_btn_style)
        self._rotate_right_btn.setStyleSheet(edit_btn_style)
        self._crop_btn.setStyleSheet(edit_btn_style)
        self._filename_lbl.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 12px; background: transparent;"
        )
        self._meta_lbl.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 11px; background: transparent;"
        )
        self._apply_fav_style()
        for sw in self._swatches:
            sw.setStyleSheet(f"background: {p['surface_hover']}; border-radius: 8px;")
        for lbl in self._hex_labels:
            lbl.setStyleSheet(
                f"color: {p['text_sec']}; font-size: 11px; font-family: Consolas, monospace;"
                "background: transparent;"
            )
        for btn in self._copy_btns:
            btn.setStyleSheet(
                f"QPushButton {{ background: {p['surface_hover']}; color: {p['text_dim']};"
                f"  border: none; border-radius: 6px; font-size: 12px; padding: 0 12px; }}"
                f"QPushButton:hover {{ background: {p['accent_bg']}; color: {p['text']}; }}"
            )
        self._tag_input.apply_theme(p)
        self._prompt_edit.setStyleSheet(
            f"QTextEdit {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 10px;"
            f"  padding: 12px; font-size: 13px; }}"
            f"QTextEdit:focus {{ border: 1px solid {p['input_focus_border']};"
            f"  background: {p['input_focus_bg']}; }}"
        )
        self._ai_btn.setStyleSheet(
            f"QPushButton {{ background: {p['accent_bg']}; color: {p['accent']};"
            f"  border: 2px solid {p['accent_border']}; border-radius: 10px;"
            f"  font-size: 13px; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: 2px solid {p['accent']}; }}"
            f"QPushButton:disabled {{ background: {p['surface']}; color: {p['text_dim']};"
            f"  border: 1px solid {p['border']}; }}"
        )
        self._save_btn.setStyleSheet(
            f"QPushButton {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: none; border-radius: 8px; font-size: 13px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p['accent_grad_h']}; }}"
        )
        self._copy_prompt_btn.setStyleSheet(
            f"QPushButton {{ background: {p['input_bg']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  font-size: 13px; padding: 0 16px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
        )
        self._del_btn.setStyleSheet(
            f"QPushButton {{ background: {p['danger_bg']}; color: {p['danger_text']};"
            f"  border: 1px solid {p['danger_border']}; border-radius: 8px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {p['danger_hover_bg']}; color: {p['danger_hover_text']};"
            f"  border: 1px solid {p['danger_hover_border']}; }}"
        )
        for s in self._sections:
            s.apply_theme(p)

    # ── Keyboard navigation ──

    def keyPressEvent(self, event: QKeyEvent):
        focused = QApplication.focusWidget()
        is_text_input = isinstance(focused, QTextEdit) or isinstance(focused, QLineEdit)
        if not is_text_input:
            if event.key() == Qt.Key.Key_Left:
                self._save_pending_tags()
                self.navigate_requested.emit(-1)
                return
            if event.key() == Qt.Key.Key_Right:
                self._save_pending_tags()
                self.navigate_requested.emit(1)
                return
        super().keyPressEvent(event)

    # ── Public ──

    def _refresh_tag_suggestions(self):
        all_tags = self.db.get_all_tags()
        tag_names = [t["name"] for t in all_tags]
        self._tag_input.set_suggestions(tag_names)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._original_pix:
            self._resize_timer.start()

    def _rescale_preview(self):
        if not self._original_pix or self._original_pix.isNull():
            return
        w = max(self._preview.width() - 4, 200)
        h = max(self._preview.height() - 4, 200)
        scaled = self._original_pix.scaled(
            w, h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._preview.setPixmap(scaled)

    def set_nav_state(self, current_index: int, total: int):
        """Update the prev/next buttons and position label."""
        self._prev_btn.setEnabled(current_index > 0)
        self._next_btn.setEnabled(current_index < total - 1)
        self._pos_label.setText(f"{current_index + 1} / {total}" if total > 0 else "")

    def show_image(self, image_data: dict):
        self._current_id = image_data["id"]
        self._current_path = image_data["stored_path"]
        self._current_fav = bool(image_data.get("favorite"))

        pix = QPixmap(image_data["stored_path"])
        if not pix.isNull():
            self._original_pix = pix
            self._rescale_preview()
        else:
            self._original_pix = None
            self._preview.setPixmap(QPixmap())
        self._filename_lbl.setText(image_data.get("filename", ""))

        # Build metadata string
        meta_parts = []
        if not pix.isNull():
            meta_parts.append(f"{pix.width()} \u00d7 {pix.height()} px")
        stored = image_data.get("stored_path", "")
        if stored and os.path.exists(stored):
            size_bytes = os.path.getsize(stored)
            if size_bytes < 1024:
                meta_parts.append(f"{size_bytes} B")
            elif size_bytes < 1024 * 1024:
                meta_parts.append(f"{size_bytes / 1024:.1f} KB")
            else:
                meta_parts.append(f"{size_bytes / (1024 * 1024):.1f} MB")
        created = image_data.get("created_at", "")
        if created:
            meta_parts.append(f"\u4e0a\u4f20\u4e8e {str(created)[:19]}")
        self._meta_lbl.setText("   \u00b7   ".join(meta_parts))

        self._apply_fav_style()

        for idx, key in enumerate(("color1", "color2", "color3")):
            hex_color = image_data.get(key)
            if hex_color:
                self._swatches[idx].setStyleSheet(
                    f"background: {hex_color}; border-radius: 8px;"
                )
                self._hex_labels[idx].setText(hex_color)
            else:
                p = self._pal
                self._swatches[idx].setStyleSheet(
                    f"background: {p['surface_hover']}; border-radius: 8px;"
                )
                self._hex_labels[idx].setText("")

        self._prompt_edit.setPlainText(image_data.get("prompt", ""))

        tags = self.db.get_image_tags(image_data["id"])
        self._tag_input.set_tags(tags)
        self._refresh_tag_suggestions()

    def _apply_fav_style(self):
        p = self._pal
        fav = getattr(self, "_current_fav", False)
        self._fav_btn.setText("\u2605 \u5df2\u6536\u85cf" if fav else "\u2606 \u6536\u85cf")
        if fav:
            self._fav_btn.setStyleSheet(
                "QPushButton { background: rgba(245,200,66,0.15); color: #f5c842;"
                "  border: 1px solid rgba(245,200,66,0.5); border-radius: 8px;"
                "  font-size: 13px; font-weight: 600;"
                f"  font-family: 'Segoe UI Symbol', 'Segoe UI Emoji', {FONT_STACK_CSS}; }}"
                "QPushButton:hover { background: rgba(245,200,66,0.25); }"

            )
        else:
            self._fav_btn.setStyleSheet(
                f"QPushButton {{ background: {p['surface']}; color: {p['text_sec']};"
                f"  border: 1px solid {p['border']}; border-radius: 8px;"
                f"  font-size: 13px;"
                f"  font-family: 'Segoe UI Symbol', 'Segoe UI Emoji', {FONT_STACK_CSS}; }}"
                f"QPushButton:hover {{ background: {p['surface_hover']}; color: #f5c842; }}"
            )

    def _on_toggle_fav(self):
        if self._current_id is not None:
            self._current_fav = not self._current_fav
            self._apply_fav_style()
            self.favorite_toggled.emit(self._current_id)

    def set_ai_analyzing(self, busy: bool):
        self._ai_btn.setEnabled(not busy)
        self._ai_btn.setText("正在分析..." if busy else "AI 反推 Prompt")

    # ── Slots ──

    def _copy_color(self, idx: int):
        text = self._hex_labels[idx].text()
        if text:
            QApplication.clipboard().setText(text)
            self._copy_btns[idx].setText("已复制")
            QTimer.singleShot(1500, lambda: self._copy_btns[idx].setText("复制"))

    def _copy_prompt(self):
        text = self._prompt_edit.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self._copy_prompt_btn.setText("已复制!")
            QTimer.singleShot(1500, lambda: self._copy_prompt_btn.setText("复制 Prompt"))

    def _on_ai_analyze(self):
        if self._current_id is not None and self._current_path:
            self._ai_btn.setEnabled(False)
            self._ai_btn.setText("正在分析...")
            self.ai_analyze_requested.emit(self._current_id, self._current_path)

    def _on_tags_changed(self, tags: list[str]):
        """Auto-save tags when changed."""
        if self._current_id is None:
            return
        try:
            self.db.set_image_tags(self._current_id, tags)
            self._refresh_tag_suggestions()
            # Emit tags_updated instead of image_updated to refresh card without page jump
            self.tags_updated.emit(self._current_id)
        except Exception as e:
            # Silently fail to avoid interrupting user workflow
            pass

    def _on_back_clicked(self):
        """Handle back button click, saving pending tags first."""
        self._save_pending_tags()
        self.back_requested.emit()

    def _on_prev_clicked(self):
        """Handle previous button click, saving pending tags first."""
        self._save_pending_tags()
        self.navigate_requested.emit(-1)

    def _on_next_clicked(self):
        """Handle next button click, saving pending tags first."""
        self._save_pending_tags()
        self.navigate_requested.emit(1)

    def _save_pending_tags(self):
        """Save any uncommitted tags from the input field."""
        if self._current_id is None:
            return
        # Flush any pending input in the tag field
        self._tag_input._flush_pending()

    def _on_save(self):
        if self._current_id is None:
            return
        prompt = self._prompt_edit.toPlainText()
        tags = self._tag_input.get_tags()
        try:
            self.db.update_image(self._current_id, prompt=prompt)
            self.db.set_image_tags(self._current_id, tags)
        except Exception as e:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "保存失败", f"保存时出错：\n{e}")
            return
        self._refresh_tag_suggestions()
        self.image_updated.emit()

    def _open_lightbox(self):
        if self._original_pix and not self._original_pix.isNull():
            dlg = LightboxDialog(
                self._original_pix,
                filename=self._filename_lbl.text(),
                palette=self._pal,
                parent=self.window(),
            )
            dlg.exec()

    def _on_delete(self):
        if self._current_id is not None:
            self.image_deleted.emit(self._current_id)

    # ── Image editing (rotate / crop) ──

    def _apply_image_edit(self, pil_image):
        """Save edited PIL image, update DB colours & hash, refresh UI."""
        from app.color_extractor import extract_top_colors
        from app.ui.gallery_widget import invalidate_thumbnail

        path = self._current_path
        _save_pil(pil_image, path)
        invalidate_thumbnail(path)
        QPixmapCache.clear()

        colors = extract_top_colors(path)
        c1, c2, c3 = (colors + [None, None, None])[:3]
        new_hash = Database.compute_file_hash(path)
        self.db.update_image(
            self._current_id,
            color1=c1, color2=c2, color3=c3, file_hash=new_hash,
        )
        self.image_file_changed.emit(self._current_id)

    def _on_rotate_left(self):
        self._rotate(clockwise=False)

    def _on_rotate_right(self):
        self._rotate(clockwise=True)

    def _rotate(self, clockwise: bool):
        if not self._current_id or not self._current_path:
            return
        from PIL import Image, ImageOps

        img = Image.open(self._current_path)
        img = ImageOps.exif_transpose(img)
        method = Image.Transpose.ROTATE_270 if clockwise else Image.Transpose.ROTATE_90
        img = img.transpose(method)
        self._apply_image_edit(img)

    def _on_crop(self):
        if not self._current_id or not self._current_path or not self._original_pix:
            return
        from app.ui.crop_dialog import CropDialog

        dlg = CropDialog(self._original_pix, self._pal, parent=self.window())
        if dlg.exec() != CropDialog.DialogCode.Accepted:
            return
        left, top, right, bottom = dlg.get_crop()
        if right - left < 10 or bottom - top < 10:
            return
        from PIL import Image, ImageOps

        img = Image.open(self._current_path)
        img = ImageOps.exif_transpose(img)
        img = img.crop((left, top, right, bottom))
        self._apply_image_edit(img)
