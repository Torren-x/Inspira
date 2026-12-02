import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QStackedWidget,
    QMessageBox, QColorDialog, QComboBox, QMenu,
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QPoint
from PySide6.QtGui import QCursor, QColor, QKeyEvent

from app.database import Database
from app.api_client import AnalysisResult, load_ai_config, MISSING_CONFIG_HINT
from app.workers import AnalyzeWorker
from app.ui.gallery_widget import GalleryWidget, invalidate_thumbnail
from app.ui.detail_panel import DetailPanel
from app.ui.confirm_dialog import ConfirmDialog
from app.ui.theme import DARK, FONT_STACK_CSS


class _ColorButton(QPushButton):
    """Small button showing a chosen color or 'no color'."""

    color_changed = Signal(str)

    def __init__(self, palette: dict, parent=None):
        super().__init__(parent)
        self._pal = palette
        self._color = ""
        self.setFixedSize(34, 34)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip("点击选取颜色筛选")
        self.clicked.connect(self._pick)
        self._apply_style()

    def _apply_style(self):
        p = self._pal
        if self._color:
            self.setStyleSheet(
                f"QPushButton {{ background: {self._color};"
                f"  border: 2px solid {p['accent']}; border-radius: 8px; }}"
                f"QPushButton:hover {{ border: 2px solid {p['text']}; }}"
            )
            self.setText("")
        else:
            self.setStyleSheet(
                f"QPushButton {{ background: {p['surface']}; color: {p['text_sec']};"
                f"  border: 1px solid {p['border_hover']}; border-radius: 8px;"
                f"  font-size: 16px; }}"
                f"QPushButton:hover {{ border: 1px solid {p['accent']};"
                f"  color: {p['text']}; background: {p['surface_hover']}; }}"
            )
            self.setText("\U0001f3a8")

    def _pick(self):
        if self._color:
            self._color = ""
            self._apply_style()
            self.color_changed.emit("")
            return

        p = self._pal
        dlg = QColorDialog(QColor("#5b8def"), self)
        dlg.setWindowTitle("选择搜索颜色")
        dlg.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        dlg.setStyleSheet(f"""
            QColorDialog {{
                background-color: {p['dialog_bg']};
            }}
            QWidget {{
                background-color: {p['dialog_bg']};
            }}
            QLabel {{
                color: {p['text']};
                background: transparent;
                font-size: 13px;
            }}
            QPushButton {{
                background: {p['surface']};
                color: {p['text']};
                border: 1px solid {p['border_hover']};
                border-radius: 6px;
                padding: 6px 18px;
                min-height: 26px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background: {p['surface_hover']};
                border-color: {p['accent']};
                color: {p['text']};
            }}
            QLineEdit {{
                background: {p['input_bg']};
                color: {p['text']};
                border: 1px solid {p['border']};
                border-radius: 4px;
                padding: 3px 6px;
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border-color: {p['input_focus_border']};
            }}
            QSpinBox {{
                background: {p['input_bg']};
                color: {p['text']};
                border: 1px solid {p['border']};
                border-radius: 4px;
                padding: 2px 6px;
                font-size: 13px;
            }}
            QSpinBox::up-button, QSpinBox::down-button {{
                background: {p['surface']};
                border: 1px solid {p['border']};
                width: 16px;
            }}
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
                background: {p['surface_hover']};
            }}
            QGroupBox {{
                color: {p['text_sec']};
                border: 1px solid {p['border']};
                border-radius: 6px;
                margin-top: 10px;
                padding-top: 18px;
                font-size: 13px;
            }}
            QGroupBox::title {{
                color: {p['text_sec']};
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
            }}
            QRadioButton {{
                color: {p['text']};
                spacing: 6px;
                font-size: 13px;
            }}
            QRadioButton::indicator {{
                width: 14px;
                height: 14px;
            }}
        """)

        if dlg.exec() == QColorDialog.DialogCode.Accepted:
            color = dlg.currentColor()
            if color.isValid():
                self._color = color.name()
                self._apply_style()
                self.color_changed.emit(self._color)

    def apply_theme(self, p: dict):
        self._pal = p
        self._apply_style()

    def current_color(self) -> str:
        return self._color


class LibraryPage(QWidget):
    """Page 2: image inspiration library with gallery + detail sub-views."""

    def __init__(self, db: Database, images_dir: str, palette: dict | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.images_dir = images_dir
        self._pal = palette or DARK
        self._worker_thread: QThread | None = None

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(300)
        self._search_timer.timeout.connect(self._refresh_gallery)

        self._image_id_list: list[int] = []
        self._detail_index: int = -1

        self._build_ui()
        self.apply_theme(self._pal)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._stack = QStackedWidget()
        root.addWidget(self._stack)

        # ── Sub-page 0: gallery view ──
        gallery_page = QWidget()
        gp_layout = QHBoxLayout(gallery_page)
        gp_layout.setContentsMargins(0, 0, 0, 0)
        gp_layout.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setObjectName("libSidebar")
        sidebar.setFixedWidth(200)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 14, 14, 14)
        sb_layout.setSpacing(6)

        # Search + color picker row
        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("搜索 prompt / 标签 / 文件名")
        self._search_input.setFixedHeight(34)
        self._search_input.textChanged.connect(self._on_search_text_changed)
        search_row.addWidget(self._search_input)

        self._color_btn = _ColorButton(self._pal)
        self._color_btn.color_changed.connect(self._on_color_filter)
        search_row.addWidget(self._color_btn)

        sb_layout.addLayout(search_row)
        sb_layout.addSpacing(10)

        sort_label = QLabel("排序")
        sort_label.setObjectName("sortLabel")
        sb_layout.addWidget(sort_label)
        sb_layout.addSpacing(4)
        self._sort_label = sort_label

        self._sort_combo = QComboBox()
        self._sort_combo.setFixedHeight(30)
        for key, display in Database.SORT_OPTIONS:
            self._sort_combo.addItem(display, key)
        self._sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        sb_layout.addWidget(self._sort_combo)
        sb_layout.addSpacing(10)

        tag_header = QHBoxLayout()
        tag_header.setContentsMargins(0, 0, 0, 0)
        tag_header.setSpacing(4)
        self._tag_title = QLabel("TAGS")
        self._tag_title.setToolTip("右键标签可删除")
        tag_header.addWidget(self._tag_title)
        tag_header.addStretch()
        self._tag_add_btn = QPushButton("+")
        self._tag_add_btn.setFixedSize(22, 22)
        self._tag_add_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._tag_add_btn.setToolTip("新建标签")
        self._tag_add_btn.clicked.connect(self._on_add_tag)
        tag_header.addWidget(self._tag_add_btn)
        sb_layout.addLayout(tag_header)
        sb_layout.addSpacing(4)

        self._fav_filter_btn = QPushButton("\u2606 收藏筛选")
        self._fav_filter_btn.setFixedHeight(32)
        self._fav_filter_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._fav_filter_btn.setCheckable(True)
        self._fav_filter_btn.clicked.connect(self._on_fav_filter)
        sb_layout.addWidget(self._fav_filter_btn)
        sb_layout.addSpacing(10)

        self._tag_list = QListWidget()
        self._tag_list.setObjectName("tagList")
        self._tag_list.currentRowChanged.connect(self._on_tag_filter)
        self._tag_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tag_list.customContextMenuRequested.connect(self._on_tag_context_menu)
        sb_layout.addWidget(self._tag_list)

        self._sidebar = sidebar
        gp_layout.addWidget(sidebar)

        # Right column: toolbar on top + gallery below
        right_col = QWidget()
        rc_layout = QVBoxLayout(right_col)
        rc_layout.setContentsMargins(0, 0, 0, 0)
        rc_layout.setSpacing(0)

        toolbar = QWidget()
        toolbar.setObjectName("galleryToolbar")
        toolbar.setFixedHeight(46)
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(16, 8, 16, 8)
        tb_layout.setSpacing(8)
        tb_layout.addStretch()

        self._select_all_btn = QPushButton("全选")
        self._select_all_btn.setFixedHeight(30)
        self._select_all_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._select_all_btn.clicked.connect(lambda: self._gallery.select_all())
        self._select_all_btn.hide()
        tb_layout.addWidget(self._select_all_btn)

        self._batch_del_btn = QPushButton("删除选中")
        self._batch_del_btn.setFixedHeight(30)
        self._batch_del_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._batch_del_btn.clicked.connect(self._on_batch_delete)
        self._batch_del_btn.setEnabled(False)
        self._batch_del_btn.hide()
        tb_layout.addWidget(self._batch_del_btn)

        self._multi_btn = QPushButton("多选")
        self._multi_btn.setFixedHeight(30)
        self._multi_btn.setCheckable(True)
        self._multi_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._multi_btn.toggled.connect(self._on_toggle_multi_select)
        tb_layout.addWidget(self._multi_btn)

        self._toolbar = toolbar
        rc_layout.addWidget(toolbar)

        # Gallery
        self._gallery = GalleryWidget(self._pal)
        self._gallery.image_selected.connect(self._on_image_selected)
        self._gallery.image_delete_requested.connect(self._on_delete_image)
        self._gallery.favorite_toggled.connect(self._on_toggle_favorite)
        self._gallery.selection_count_changed.connect(self._on_selection_count_changed)
        self._gallery.batch_delete_requested.connect(self._on_batch_delete)
        rc_layout.addWidget(self._gallery, stretch=1)

        gp_layout.addWidget(right_col, stretch=1)

        self._stack.addWidget(gallery_page)

        # ── Sub-page 1: detail view ──
        self._detail = DetailPanel(self.db, self._pal)
        self._detail.back_requested.connect(self._on_back_to_gallery)
        self._detail.image_deleted.connect(self._on_delete_image)
        self._detail.image_updated.connect(self._on_image_updated)
        self._detail.tags_updated.connect(self._on_tags_updated)
        self._detail.ai_analyze_requested.connect(self._on_ai_analyze)
        self._detail.favorite_toggled.connect(self._on_toggle_favorite)
        self._detail.navigate_requested.connect(self._on_detail_navigate)
        self._detail.image_file_changed.connect(self._on_image_file_changed)
        self._stack.addWidget(self._detail)

        self._stack.setCurrentIndex(0)

        # Status label
        self._status = QLabel("就绪")
        self._status.setFixedHeight(28)
        self._status.setContentsMargins(20, 0, 20, 0)
        layout = self.layout()
        layout.addWidget(self._status)

    # ── Theme ──

    def apply_theme(self, p: dict):
        self._pal = p
        self.setStyleSheet(f"background: {p['bg']};")

        self._sidebar.setStyleSheet(
            f"#libSidebar {{ background: {p['bg_alt']};"
            f"  border-right: 1px solid {p['border']}; }}"
        )
        self._search_input.setStyleSheet(
            f"QLineEdit {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  padding: 4px 12px; font-size: 13px; }}"
            f"QLineEdit:focus {{ border: 1px solid {p['input_focus_border']};"
            f"  background: {p['input_focus_bg']}; }}"
            f"QLineEdit::placeholder {{ color: {p['placeholder']}; }}"
        )
        self._color_btn.apply_theme(p)
        self._sort_label.setStyleSheet(
            f"color: {p['text_sec']}; font-size: 11px; font-weight: 700;"
            f"letter-spacing: 2px; background: transparent;"
        )
        self._sort_combo.setStyleSheet(
            f"QComboBox {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  padding: 4px 8px; font-size: 12px; }}"
            f"QComboBox:hover {{ border: 1px solid {p['border_hover']}; }}"
            f"QComboBox::drop-down {{ border: none; width: 20px; }}"
            f"QComboBox::down-arrow {{ image: none; border: none; }}"
            f"QComboBox QAbstractItemView {{ background: {p['combo_popup_bg']};"
            f"  color: {p['combo_popup_text']}; border: 1px solid {p['border']};"
            f"  border-radius: 6px; padding: 4px; selection-background-color: {p['combo_popup_sel']}; }}"
        )
        self._fav_filter_btn.setStyleSheet(
            f"QPushButton {{ background: {p['surface']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  font-size: 12px;"
            f"  font-family: 'Segoe UI Symbol', 'Segoe UI Emoji', {FONT_STACK_CSS}; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
            f"QPushButton:checked {{ background: rgba(245,200,66,0.15); color: #f5c842;"
            f"  border: 1px solid rgba(245,200,66,0.5); }}"
        )
        self._toolbar.setStyleSheet(
            f"#galleryToolbar {{ background: {p['bg']};"
            f"  border-bottom: 1px solid {p['border']}; }}"
        )
        self._multi_btn.setStyleSheet(
            f"QPushButton {{ background: {p['surface']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  padding: 0 16px; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
            f"QPushButton:checked {{ background: {p['accent_bg']}; color: {p['accent']};"
            f"  border: 1px solid {p['accent_border']}; }}"
        )
        self._select_all_btn.setStyleSheet(
            f"QPushButton {{ background: {p['surface']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  padding: 0 16px; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
        )
        self._batch_del_btn.setStyleSheet(
            f"QPushButton {{ background: {p['danger_bg']}; color: {p['danger_text']};"
            f"  border: 1px solid {p['danger_border']}; border-radius: 8px;"
            f"  padding: 0 16px; font-size: 12px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p['danger_hover_bg']};"
            f"  color: {p['danger_hover_text']};"
            f"  border: 1px solid {p['danger_hover_border']}; }}"
            f"QPushButton:disabled {{ background: {p['surface']}; color: {p['text_dim']};"
            f"  border: 1px solid {p['border']}; }}"
        )
        self._tag_title.setStyleSheet(
            f"color: {p['text_sec']}; font-size: 11px; font-weight: 700;"
            f"letter-spacing: 2px; background: transparent;"
        )
        self._tag_add_btn.setStyleSheet(
            f"QPushButton {{ background: {p['surface']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  font-size: 15px; font-weight: 600; padding-bottom: 2px; }}"
            f"QPushButton:hover {{ background: {p['accent_bg']}; color: {p['accent']};"
            f"  border: 1px solid {p['accent_border']}; }}"
        )
        self._tag_list.setStyleSheet(
            f"QListWidget {{ background: transparent; color: {p['text_sec']};"
            f"  border: none; font-size: 13px; outline: none; }}"
            f"QListWidget::item {{ padding: 8px 14px; border-radius: 8px; margin: 1px 0; }}"
            f"QListWidget::item:selected {{ background: {p['sidebar_item_sel']}; color: {p['text']}; }}"
            f"QListWidget::item:hover:!selected {{ background: {p['surface_hover']}; }}"
        )
        self._gallery.apply_theme(p)
        self._detail.apply_theme(p)
        self._status.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 12px; background: transparent;"
        )

    # ── Keyboard shortcuts ──

    def keyPressEvent(self, event: QKeyEvent):
        if self._stack.currentIndex() == 1:
            if event.key() == Qt.Key.Key_Escape:
                self._show_gallery()
                return
            if event.key() == Qt.Key.Key_Left:
                self._on_detail_navigate(-1)
                return
            if event.key() == Qt.Key.Key_Right:
                self._on_detail_navigate(1)
                return
        super().keyPressEvent(event)

    # ── Data ──

    def refresh(self):
        self._refresh_tags()
        self._refresh_gallery()
        self._show_gallery()

    def _refresh_tags(self):
        self._tag_list.blockSignals(True)
        self._tag_list.clear()
        all_item = QListWidgetItem("全部")
        all_item.setData(Qt.ItemDataRole.UserRole, None)
        self._tag_list.addItem(all_item)
        for tag in self.db.get_all_tags():
            item = QListWidgetItem(tag["name"])
            item.setData(Qt.ItemDataRole.UserRole, tag["name"])
            self._tag_list.addItem(item)
        self._tag_list.setCurrentRow(0)
        self._tag_list.blockSignals(False)

    def _refresh_gallery(self, scroll_to_id: int | None = None):
        tag_item = self._tag_list.currentItem()
        tag = tag_item.data(Qt.ItemDataRole.UserRole) if tag_item else None
        keyword = self._search_input.text().strip()
        color = self._color_btn.current_color()
        fav_only = self._fav_filter_btn.isChecked()
        sort_key = self._sort_combo.currentData() or "time_desc"
        images = self.db.search_images(
            keyword=keyword, tag=tag or "", color=color,
            favorite_only=fav_only, sort_key=sort_key,
        )
        self._image_id_list = [img["id"] for img in images]
        self._gallery.load_images(images, scroll_to_id=scroll_to_id)
        self._status.setText(f"共 {len(images)} 张图片")

    def _show_gallery(self):
        self._stack.setCurrentIndex(0)

    def _on_back_to_gallery(self):
        """Return to the gallery (no save) and scroll back to the image that
        was being viewed. The cards stay alive while detail is open, so this
        needs no rebuild — just select + scroll."""
        current_id = (
            self._image_id_list[self._detail_index]
            if 0 <= self._detail_index < len(self._image_id_list)
            else None
        )
        self._show_gallery()
        if current_id is not None and self._gallery.has_card(current_id):
            # Defer one tick so the gallery has finished becoming visible
            # before we measure card geometry for the scroll.
            QTimer.singleShot(0, lambda: self._gallery.scroll_to_image(current_id))

    # ── Slots ──

    def _on_search_text_changed(self):
        self._search_timer.start()

    def _on_sort_changed(self):
        self._refresh_gallery()

    def _on_color_filter(self, color: str):
        self._refresh_gallery()

    def _on_fav_filter(self):
        btn = self._fav_filter_btn
        btn.setText("\u2605 收藏筛选" if btn.isChecked() else "\u2606 收藏筛选")
        self._refresh_gallery()

    def _on_toggle_favorite(self, image_id: int):
        new_state = self.db.toggle_favorite(image_id)
        self._gallery.update_card_favorite(image_id, new_state)
        if self._fav_filter_btn.isChecked() and not new_state:
            self._refresh_gallery()

    def _on_toggle_multi_select(self, checked: bool):
        self._gallery.set_multi_select_mode(checked)
        self._select_all_btn.setVisible(checked)
        self._batch_del_btn.setVisible(checked)
        self._multi_btn.setText("完成" if checked else "多选")
        self._on_selection_count_changed(0)

    def _on_selection_count_changed(self, n: int):
        self._batch_del_btn.setText(f"删除选中 ({n})" if n else "删除选中")
        self._batch_del_btn.setEnabled(n > 0)

    def _on_batch_delete(self):
        ids = self._gallery.checked_ids()
        if not ids:
            return
        dlg = ConfirmDialog(
            "批量删除",
            f"确定删除选中的 {len(ids)} 张图片吗？\n"
            f"此操作不可撤销，图片文件也会一并删除。",
            palette=self._pal,
            confirm_text="确认删除",
            cancel_text="取消",
            danger=True,
            parent=self,
        )
        if dlg.exec() != dlg.DialogCode.Accepted:
            return

        for image_id in ids:
            data = self.db.get_image(image_id)
            if data:
                try:
                    os.remove(data["stored_path"])
                except OSError:
                    pass
                invalidate_thumbnail(data["stored_path"])
        self.db.delete_images(ids)

        # Exit multi-select mode (also clears the gallery's checked set).
        self._multi_btn.setChecked(False)
        self._refresh_tags()
        self._refresh_gallery()
        self._status.setText(
            f"已删除 {len(ids)} 张，共 {len(self._image_id_list)} 张图片"
        )

    def _on_tag_filter(self):
        self._refresh_gallery()

    def _on_tag_context_menu(self, pos: QPoint):
        item = self._tag_list.itemAt(pos)
        if not item:
            return
        tag_name = item.data(Qt.ItemDataRole.UserRole)
        if not tag_name:
            return  # "全部" row has no tag name
        p = self._pal
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background: {p['dialog_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px; padding: 4px; }}"
            f"QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}"
            f"QMenu::item:selected {{ background: {p['surface_hover']}; color: {p['text']}; }}"
        )
        act_rename = menu.addAction(f"重命名标签「{tag_name}」")
        act_delete = menu.addAction(f"删除标签「{tag_name}」")
        chosen = menu.exec(self._tag_list.viewport().mapToGlobal(pos))
        if chosen is act_rename:
            self._rename_tag(tag_name)
        elif chosen is act_delete:
            self._delete_tag(tag_name)

    def _delete_tag(self, tag_name: str):
        dlg = ConfirmDialog(
            "删除标签",
            f"确定要删除标签「{tag_name}」吗？\n该标签会从所有图片中移除。",
            palette=self._pal,
            confirm_text="确认删除",
            cancel_text="取消",
            danger=True,
            parent=self,
        )
        if dlg.exec() != dlg.DialogCode.Accepted:
            return
        self.db.delete_tag(tag_name)
        # If the current filter is on this tag, reset to "全部" before refresh.
        current_item = self._tag_list.currentItem()
        if current_item and current_item.data(Qt.ItemDataRole.UserRole) == tag_name:
            self._tag_list.blockSignals(True)
            self._tag_list.setCurrentRow(0)
            self._tag_list.blockSignals(False)
        self._refresh_tags()
        self._refresh_gallery()

    def _rename_tag(self, old_name: str):
        from PySide6.QtWidgets import QInputDialog
        p = self._pal
        dlg = QInputDialog(self)
        dlg.setWindowTitle("重命名标签")
        dlg.setLabelText(f"将「{old_name}」重命名为：")
        dlg.setTextValue(old_name)
        dlg.setOkButtonText("保存")
        dlg.setCancelButtonText("取消")
        dlg.setStyleSheet(
            f"QInputDialog, QDialog {{ background: {p['dialog_bg']}; }}"
            f"QLabel {{ color: {p['text']}; font-size: 13px; background: transparent; }}"
            f"QLineEdit {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  padding: 5px 8px; font-size: 13px; }}"
            f"QLineEdit:focus {{ border: 1px solid {p['input_focus_border']}; }}"
            f"QPushButton {{ background: {p['surface']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  padding: 5px 16px; min-width: 64px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']};"
            f"  border: 1px solid {p['accent_border']}; }}"
        )
        if dlg.exec() != QInputDialog.DialogCode.Accepted:
            return
        new_name = dlg.textValue().strip()
        if not new_name or new_name == old_name:
            return

        # If renaming onto an existing tag, confirm the merge.
        existing = {t["name"] for t in self.db.get_all_tags()}
        if new_name in existing:
            confirm = ConfirmDialog(
                "合并标签",
                f"标签「{new_name}」已存在。\n"
                f"重命名会把「{old_name}」的图片合并到「{new_name}」，"
                f"并移除「{old_name}」。是否继续？",
                palette=self._pal,
                confirm_text="合并",
                cancel_text="取消",
                danger=False,
                parent=self,
            )
            if confirm.exec() != confirm.DialogCode.Accepted:
                return

        result = self.db.rename_tag(old_name, new_name)
        if result in ("not_found", "invalid"):
            self._status.setText("重命名失败")
            return

        # Keep the filter on the renamed tag if it was selected.
        current_item = self._tag_list.currentItem()
        was_selected = (
            current_item is not None
            and current_item.data(Qt.ItemDataRole.UserRole) == old_name
        )
        self._refresh_tags()
        if was_selected:
            for i in range(self._tag_list.count()):
                it = self._tag_list.item(i)
                if it.data(Qt.ItemDataRole.UserRole) == new_name:
                    self._tag_list.blockSignals(True)
                    self._tag_list.setCurrentRow(i)
                    self._tag_list.blockSignals(False)
                    break
        self._refresh_gallery()
        self._status.setText(
            "标签已合并" if result == "merged" else "标签已重命名"
        )

    def _on_add_tag(self):
        from PySide6.QtWidgets import QInputDialog
        p = self._pal
        dlg = QInputDialog(self)
        dlg.setWindowTitle("新建标签")
        dlg.setLabelText("标签名称：")
        dlg.setOkButtonText("添加")
        dlg.setCancelButtonText("取消")
        dlg.setStyleSheet(
            f"QInputDialog, QDialog {{ background: {p['dialog_bg']}; }}"
            f"QLabel {{ color: {p['text']}; font-size: 13px; background: transparent; }}"
            f"QLineEdit {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  padding: 5px 8px; font-size: 13px; }}"
            f"QLineEdit:focus {{ border: 1px solid {p['input_focus_border']}; }}"
            f"QPushButton {{ background: {p['surface']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  padding: 5px 16px; min-width: 64px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']};"
            f"  border: 1px solid {p['accent_border']}; }}"
        )
        if dlg.exec() != QInputDialog.DialogCode.Accepted:
            return
        name = dlg.textValue().strip()
        if not name:
            return
        self.db.add_tag(name)
        self._refresh_tags()


    def _on_image_selected(self, image_id: int):
        data = self.db.get_image(image_id)
        if data:
            try:
                self._detail_index = self._image_id_list.index(image_id)
            except ValueError:
                self._detail_index = -1
            self._detail.show_image(data)
            self._detail.set_nav_state(self._detail_index, len(self._image_id_list))
            self._stack.setCurrentIndex(1)

    def _on_detail_navigate(self, direction: int):
        """Navigate to prev (-1) or next (+1) image within the detail view."""
        new_idx = self._detail_index + direction
        if new_idx < 0 or new_idx >= len(self._image_id_list):
            return
        image_id = self._image_id_list[new_idx]
        data = self.db.get_image(image_id)
        if data:
            self._detail_index = new_idx
            self._detail.show_image(data)
            self._detail.set_nav_state(self._detail_index, len(self._image_id_list))
            self._gallery.update_selection(image_id)

    def _on_image_file_changed(self, image_id: int):
        """Handle when the image file itself was modified (rotation / crop)."""
        self._refresh_gallery()
        data = self.db.get_image(image_id)
        if data:
            self._detail.show_image(data)
            self._detail.set_nav_state(
                self._detail_index, len(self._image_id_list)
            )
        self._status.setText("图片已更新")

    def _on_image_updated(self):
        self._status.setText("已保存")
        QTimer.singleShot(10, self._deferred_refresh)

    def _on_tags_updated(self, image_id: int):
        """Refresh only the tags display on the card without jumping pages."""
        # Refresh the card's tags display if it exists in the gallery
        if self._gallery.has_card(image_id):
            # Simply refresh the entire gallery but stay on detail page
            # This will update the card data in background
            edited_id = (
                self._image_id_list[self._detail_index]
                if 0 <= self._detail_index < len(self._image_id_list)
                else None
            )
            self._refresh_tags()
            self._refresh_gallery(scroll_to_id=edited_id)
            # Don't call _show_gallery() - stay on detail page

    def _deferred_refresh(self):
        edited_id = (
            self._image_id_list[self._detail_index]
            if 0 <= self._detail_index < len(self._image_id_list)
            else None
        )
        self._refresh_tags()
        self._refresh_gallery(scroll_to_id=edited_id)
        self._show_gallery()

    def _on_delete_image(self, image_id: int):
        data = self.db.get_image(image_id)
        if not data:
            return
        dlg = ConfirmDialog(
            "删除图片",
            f"确定要删除「{data['filename']}」吗？\n此操作不可撤销。",
            palette=self._pal,
            confirm_text="确认删除",
            cancel_text="取消",
            danger=True,
            parent=self,
        )
        if dlg.exec() != dlg.DialogCode.Accepted:
            return

        # Remember the neighbor so the gallery can scroll back to the same
        # area after deletion (prefer next, fall back to previous).
        neighbor_id: int | None = None
        try:
            idx = self._image_id_list.index(image_id)
        except ValueError:
            idx = -1
        if idx >= 0:
            if idx + 1 < len(self._image_id_list):
                neighbor_id = self._image_id_list[idx + 1]
            elif idx - 1 >= 0:
                neighbor_id = self._image_id_list[idx - 1]

        try:
            os.remove(data["stored_path"])
        except OSError:
            pass
        invalidate_thumbnail(data["stored_path"])
        self.db.delete_image(image_id)

        # Drop the id from our navigation list immediately.
        try:
            self._image_id_list.remove(image_id)
        except ValueError:
            pass

        self._show_gallery()

        if self._gallery.has_card(image_id):
            # Cheap path: fade out just this card and re-flow in place. The
            # gallery cards stay alive while the detail view is open, so this
            # works whether the delete came from the grid or the detail page.
            self._gallery.remove_image(image_id, scroll_to_id=neighbor_id)
            self._refresh_tags()
        else:
            # Card isn't on screen (e.g. filtered out); full refresh.
            self._refresh_tags()
            self._refresh_gallery(scroll_to_id=neighbor_id)
        self._status.setText(f"共 {len(self._image_id_list)} 张图片")

    def _on_ai_analyze(self, image_id: int, stored_path: str):
        cfg = load_ai_config(self.db)
        if cfg is None:
            self._detail.set_ai_analyzing(False)
            QMessageBox.information(self, "提示", MISSING_CONFIG_HINT)
            return
        system_prompt = self.db.get_setting("system_prompt") or ""

        if self._worker_thread and self._worker_thread.isRunning():
            QMessageBox.warning(self, "提示", "上一次分析尚未完成，请稍候。")
            return

        self._worker_thread = QThread()
        self._ai_worker = AnalyzeWorker(
            image_id, stored_path, cfg.api_key, cfg.model, system_prompt, cfg.base_url
        )
        self._ai_worker.moveToThread(self._worker_thread)
        self._worker_thread.started.connect(self._ai_worker.run)
        self._ai_worker.finished.connect(self._on_ai_done)
        self._worker_thread.start()

    def _on_ai_done(self, image_id: int, result):
        self._worker_thread.quit()
        self._worker_thread.wait()
        self._ai_worker.deleteLater()
        self._ai_worker = None
        self._worker_thread.deleteLater()
        self._worker_thread = None
        self._detail.set_ai_analyzing(False)

        if isinstance(result, AnalysisResult):
            self.db.update_image(image_id, prompt=result.prompt)
        else:
            self.db.update_image(image_id, prompt=f"[分析失败] {result}")

        self._refresh_tags()
        self._refresh_gallery()
        data = self.db.get_image(image_id)
        if data:
            self._detail.show_image(data)
