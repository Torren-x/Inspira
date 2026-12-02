import os
import shutil
import uuid

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit,
    QPushButton, QFileDialog, QScrollArea, QMessageBox,
    QProgressBar, QFrame, QSizePolicy,
)
from PySide6.QtGui import QPixmap, QImageReader, QCursor, QDragEnterEvent, QDropEvent
from PySide6.QtCore import Signal, Qt, QSize, QThread, QObject, QTimer

from app.database import Database
from app.color_extractor import extract_top_colors
from app.api_client import analyze_image, AnalysisResult, ARK_BASE_URL, load_ai_config, MISSING_CONFIG_HINT
from app.ui.tag_widget import TagInput
from app.ui.widgets import SectionTitle
from app.ui.confirm_dialog import ConfirmDialog


_SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}


class _BatchSaveWorker(QObject):
    """Copies one image, extracts colours, optionally runs AI analysis."""
    progress = Signal(int, str, list, str, str)  # index, dst_path, colors, prompt, file_hash
    error = Signal(int, str)                     # index, error_msg
    all_done = Signal()

    def __init__(self, items: list[dict]):
        super().__init__()
        self.items = items

    def run(self):
        for i, item in enumerate(self.items):
            try:
                shutil.copy2(item["src"], item["dst"])
                file_hash = Database.compute_file_hash(item["dst"])
                colors = extract_top_colors(item["dst"])
                prompt = ""
                if item.get("ai"):
                    try:
                        result = analyze_image(
                            item["dst"],
                            item["api_key"],
                            item["endpoint_id"],
                            system_prompt=item.get("system_prompt", ""),
                            base_url=item.get("base_url", ARK_BASE_URL),
                        )
                        prompt = result.prompt if isinstance(result, AnalysisResult) else ""
                    except Exception:
                        pass
                self.progress.emit(i, item["dst"], colors, prompt, file_hash)
            except Exception as e:
                self.error.emit(i, str(e))
        self.all_done.emit()


class _BatchAnalyzeWorker(QObject):
    """Run AI analysis on multiple source images (before save)."""
    progress = Signal(int, str)   # file_index, prompt
    error = Signal(int, str)      # file_index, error_msg
    all_done = Signal()

    def __init__(self, items: list[dict]):
        super().__init__()
        self.items = items

    def run(self):
        for item in self.items:
            try:
                result = analyze_image(
                    item["path"],
                    item["api_key"],
                    item["endpoint_id"],
                    system_prompt=item.get("system_prompt", ""),
                            base_url=item.get("base_url", ARK_BASE_URL),
                )
                if isinstance(result, AnalysisResult):
                    self.progress.emit(item["index"], result.prompt)
                else:
                    self.error.emit(item["index"], str(result))
            except Exception as e:
                self.error.emit(item["index"], str(e))
        self.all_done.emit()


class _FileCard(QFrame):
    remove_requested = Signal(int)

    def __init__(self, index: int, filepath: str, palette: dict, parent=None):
        super().__init__(parent)
        self.index = index
        self.filepath = filepath
        self._pal = palette
        self.setFixedHeight(56)
        self.setObjectName("fileCard")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(10)

        self._thumb = QLabel()
        self._thumb.setFixedSize(44, 44)
        self._thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Decode at thumbnail resolution instead of loading the full image,
        # then scaling it down — much cheaper per file when batch-adding.
        reader = QImageReader(filepath)
        reader.setAutoTransform(True)
        reader.setScaledSize(QSize(88, 88))
        thumb_img = reader.read()
        if not thumb_img.isNull():
            self._thumb.setPixmap(QPixmap.fromImage(thumb_img))
        layout.addWidget(self._thumb)

        name = os.path.basename(filepath)
        display = name if len(name) <= 32 else name[:29] + "..."
        self._name = QLabel(display)
        self._name.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self._name)

        self._status_lbl = QLabel("等待中")
        self._status_lbl.setFixedWidth(60)
        self._status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._status_lbl)

        self._remove_btn = QPushButton("\u00d7")
        self._remove_btn.setFixedSize(26, 26)
        self._remove_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._remove_btn.clicked.connect(lambda: self.remove_requested.emit(self.index))
        layout.addWidget(self._remove_btn)

        self._apply_theme(palette)

    def set_status(self, text: str):
        self._status_lbl.setText(text)

    def _apply_theme(self, p: dict):
        self.setStyleSheet(
            f"#fileCard {{ background: {p['surface']}; border: 1px solid {p['border']};"
            f"  border-radius: 8px; }}"
        )
        self._name.setStyleSheet(
            f"color: {p['text']}; font-size: 12px; background: transparent;"
        )
        self._status_lbl.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 11px; background: transparent;"
        )
        self._thumb.setStyleSheet(
            f"background: {p['surface_hover']}; border-radius: 6px;"
        )
        self._remove_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {p['text_dim']};"
            f"  border: none; font-size: 16px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {p['danger_text']}; }}"
        )

    def apply_theme(self, p: dict):
        self._pal = p
        self._apply_theme(p)


class UploadPage(QScrollArea):
    image_saved = Signal()

    def __init__(self, db: Database, images_dir: str, theme_pal: dict, parent=None):
        super().__init__(parent)
        self.db = db
        self.images_dir = images_dir
        self._pal = theme_pal
        self._file_paths: list[str] = []
        self._file_cards: list[_FileCard] = []
        self._worker_thread: QThread | None = None
        self._ai_thread: QThread | None = None
        self._ai_prompts: dict[int, str] = {}
        self._first_valid_idx: int | None = None
        self._first_preview_pix: QPixmap | None = None

        self._preview_resize_timer = QTimer(self)
        self._preview_resize_timer.setSingleShot(True)
        self._preview_resize_timer.setInterval(100)
        self._preview_resize_timer.timeout.connect(self._rescale_first_preview)

        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setAcceptDrops(True)

        container = QWidget()
        container.setObjectName("uploadContainer")
        self.setWidget(container)
        self._root = QVBoxLayout(container)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)

        self._build_ui()
        self.apply_theme(theme_pal)
        self._refresh_tag_suggestions()

    def _build_ui(self):
        p = self._pal

        header = QLabel("上传图片")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setFixedHeight(50)
        self._header = header
        self._root.addWidget(header)

        body = QHBoxLayout()
        body.setContentsMargins(40, 10, 40, 30)
        body.setSpacing(32)

        # ── Left: drop zone + file list ──
        left = QVBoxLayout()
        left.setSpacing(0)

        self._left_stack = QWidget()
        self._left_stack.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding,
        )
        self._left_stack.setMinimumWidth(320)
        self._left_stack_layout = QVBoxLayout(self._left_stack)
        self._left_stack_layout.setContentsMargins(0, 0, 0, 0)
        self._left_stack_layout.setSpacing(0)

        # --- Empty state: centered, size-capped drop zone ---
        self._empty_zone = QWidget()
        self._empty_zone.setObjectName("emptyDropZone")
        self._empty_zone.setMinimumWidth(420)
        self._empty_zone.setMaximumWidth(560)
        self._empty_zone.setMinimumHeight(280)
        self._empty_zone.setMaximumHeight(340)
        ez_layout = QVBoxLayout(self._empty_zone)
        ez_layout.setContentsMargins(32, 32, 32, 32)
        ez_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ez_layout.setSpacing(12)

        self._drop_title = QLabel("拖拽图片到此处")
        self._drop_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ez_layout.addWidget(self._drop_title)

        self._drop_sub = QLabel("支持 PNG、JPG、JPEG、BMP、WebP、GIF 格式\n可一次拖入多张图片")
        self._drop_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ez_layout.addWidget(self._drop_sub)

        ez_layout.addSpacing(12)

        self._select_btn = QPushButton("选择图片文件（支持多选）")
        self._select_btn.setFixedHeight(42)
        self._select_btn.setFixedWidth(280)
        self._select_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._select_btn.clicked.connect(self._pick_files)
        ez_layout.addWidget(self._select_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self._left_stack_layout.addWidget(
            self._empty_zone, stretch=1,
            alignment=Qt.AlignmentFlag.AlignCenter,
        )

        # --- Has-files state: compact drop zone + file list ---
        self._files_zone = QWidget()
        fz_layout = QVBoxLayout(self._files_zone)
        fz_layout.setContentsMargins(0, 0, 0, 0)
        fz_layout.setSpacing(8)

        self._dropzone_mini = QLabel("继续拖入图片，或点击按钮添加更多")
        self._dropzone_mini.setObjectName("dropzoneMini")
        self._dropzone_mini.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._dropzone_mini.setFixedHeight(60)
        fz_layout.addWidget(self._dropzone_mini)

        mini_btn_row = QHBoxLayout()
        mini_btn_row.setSpacing(10)
        mini_btn_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._add_more_btn = QPushButton("+ 添加更多图片")
        self._add_more_btn.setFixedHeight(34)
        self._add_more_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._add_more_btn.clicked.connect(self._pick_files)
        mini_btn_row.addWidget(self._add_more_btn)

        self._clear_btn = QPushButton("清空列表")
        self._clear_btn.setFixedHeight(34)
        self._clear_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._clear_btn.clicked.connect(self._clear_files)
        mini_btn_row.addWidget(self._clear_btn)
        fz_layout.addLayout(mini_btn_row)

        self._file_count_lbl = QLabel("")
        fz_layout.addWidget(self._file_count_lbl)

        # First image large preview (max height 避免右侧选 tag 后整体变高导致预览区被拉大、图片缩放)
        self._preview_container = QFrame()
        self._preview_container.setObjectName("firstPreview")
        self._preview_container.setMaximumHeight(420)
        self._preview_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred,
        )
        pc_layout = QVBoxLayout(self._preview_container)
        pc_layout.setContentsMargins(0, 8, 0, 4)
        pc_layout.setSpacing(6)

        self._first_preview = QLabel()
        self._first_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._first_preview.setMinimumHeight(200)
        self._first_preview.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding,
        )
        self._first_preview.setMinimumWidth(200)
        pc_layout.addWidget(self._first_preview, stretch=1)

        first_info = QHBoxLayout()
        first_info.setContentsMargins(4, 0, 4, 0)
        first_info.setSpacing(8)
        self._first_name_lbl = QLabel()
        self._first_name_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred,
        )
        first_info.addWidget(self._first_name_lbl)

        self._first_status_lbl = QLabel("等待中")
        self._first_status_lbl.setFixedWidth(60)
        self._first_status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        first_info.addWidget(self._first_status_lbl)

        self._first_remove_btn = QPushButton("\u00d7")
        self._first_remove_btn.setFixedSize(26, 26)
        self._first_remove_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._first_remove_btn.clicked.connect(self._remove_first_image)
        first_info.addWidget(self._first_remove_btn)

        pc_layout.addLayout(first_info)
        self._preview_container.hide()
        fz_layout.addWidget(self._preview_container, stretch=3)

        self._file_scroll = QScrollArea()
        self._file_scroll.setWidgetResizable(True)
        self._file_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._file_list_widget = QWidget()
        self._file_list_layout = QVBoxLayout(self._file_list_widget)
        self._file_list_layout.setContentsMargins(0, 0, 0, 0)
        self._file_list_layout.setSpacing(6)
        self._file_list_layout.addStretch()
        self._file_scroll.setWidget(self._file_list_widget)
        fz_layout.addWidget(self._file_scroll, stretch=1)

        self._files_zone.hide()
        self._left_stack_layout.addWidget(self._files_zone, stretch=1)

        left.addWidget(self._left_stack, stretch=1)
        body.addLayout(left, stretch=5)

        # ── Right: metadata（放入独立 QScrollArea，高度锁为左侧，避免选 tag 时整体布局变高）
        right_container = QWidget()
        right_container.setObjectName("uploadRightPanel")
        right = QVBoxLayout(right_container)
        right.setSpacing(0)

        self._sec_tags = SectionTitle("TAGS (应用到所有图片)", p)
        right.addWidget(self._sec_tags)
        right.addSpacing(8)

        self._tag_input = TagInput(p)
        right.addWidget(self._tag_input)
        right.addSpacing(20)

        self._sec_prompt = SectionTitle("PROMPT (手动输入, 应用到所有图片)", p)
        right.addWidget(self._sec_prompt)
        right.addSpacing(8)

        self._prompt_edit = QTextEdit()
        self._prompt_edit.setMinimumHeight(90)
        self._prompt_edit.setMaximumHeight(140)
        self._prompt_edit.setPlaceholderText("可选：手动输入提示词（留空则不设置）...")
        right.addWidget(self._prompt_edit)
        right.addSpacing(12)

        self._ai_btn = QPushButton("AI 反推 Prompt")
        self._ai_btn.setFixedHeight(40)
        self._ai_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._ai_btn.setToolTip("点击立即为每张图片运行 AI 反推")
        self._ai_btn.clicked.connect(self._on_ai_analyze)
        right.addWidget(self._ai_btn)
        right.addSpacing(20)

        self._progress_bar = QProgressBar()
        self._progress_bar.setFixedHeight(8)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.hide()
        right.addWidget(self._progress_bar)
        right.addSpacing(8)

        self._progress_lbl = QLabel("")
        self._progress_lbl.hide()
        right.addWidget(self._progress_lbl)
        right.addSpacing(8)

        self._save_btn = QPushButton("保存到灵感库")
        self._save_btn.setFixedHeight(42)
        self._save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._save_btn.clicked.connect(self._save)
        right.addWidget(self._save_btn)

        right.addStretch()

        self._right_scroll = QScrollArea()
        self._right_scroll.setObjectName("uploadRightScroll")
        self._right_scroll.setWidgetResizable(True)
        self._right_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._right_scroll.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred,
        )
        self._right_scroll.setMinimumWidth(260)
        self._right_scroll.setWidget(right_container)
        body.addWidget(self._right_scroll, stretch=4)
        self._root.addLayout(body, stretch=1)

    # ── Theme ──

    def apply_theme(self, p: dict):
        self._pal = p
        self.setStyleSheet(
            f"QScrollArea {{ background: {p['bg']}; border: none; }}"
            f"#uploadContainer {{ background: {p['bg']}; }}"
        )
        self._header.setStyleSheet(
            f"color: {p['text']}; font-size: 20px; font-weight: 700;"
            f"background: transparent;"
        )
        # Empty state styles
        self._empty_zone.setStyleSheet(
            f"#emptyDropZone {{ background: {p['dropzone_bg']};"
            f"  border: 2px dashed {p['dropzone_border']}; border-radius: 20px; }}"
        )
        self._drop_title.setStyleSheet(
            f"color: {p['text']}; font-size: 18px; font-weight: 700;"
            "background: transparent;"
        )
        self._drop_sub.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 13px; background: transparent;"
            "line-height: 1.6;"
        )
        self._select_btn.setStyleSheet(
            f"QPushButton {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: none; border-radius: 10px; font-size: 14px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p['accent_grad_h']}; }}"
        )
        # Has-files state styles
        self._dropzone_mini.setStyleSheet(
            f"#dropzoneMini {{ background: {p['dropzone_bg']};"
            f"  border: 2px dashed {p['dropzone_border']}; border-radius: 12px;"
            f"  color: {p['text_dim']}; font-size: 13px; }}"
        )
        btn_style = (
            f"QPushButton {{ background: {p['surface']}; color: {p['text']};"
            f"  border: 1px solid {p['border_hover']}; border-radius: 8px;"
            f"  font-size: 13px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p['accent_bg']}; color: {p['accent']};"
            f"  border: 1px solid {p['accent_border']}; }}"
        )
        self._add_more_btn.setStyleSheet(btn_style)
        self._clear_btn.setStyleSheet(btn_style)
        self._file_scroll.setStyleSheet(
            f"QScrollArea {{ background: transparent; border: none; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 4px; }}"
            f"QScrollBar::handle:vertical {{ background: {p['scrollbar']}; border-radius: 2px; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}"
        )
        self._right_scroll.setStyleSheet(
            f"#uploadRightScroll {{ background: {p['bg']}; border: none; }}"
            f"#uploadRightScroll QScrollBar:vertical {{ background: transparent; width: 6px; }}"
            f"#uploadRightScroll QScrollBar::handle:vertical {{ background: {p['scrollbar']}; border-radius: 3px; }}"
            f"#uploadRightScroll QScrollBar::add-line:vertical, #uploadRightScroll QScrollBar::sub-line:vertical {{ height: 0; }}"
        )
        self._file_count_lbl.setStyleSheet(
            f"color: {p['text_sec']}; font-size: 12px; font-weight: 600;"
            "background: transparent;"
        )
        self._preview_container.setStyleSheet(
            f"#firstPreview {{ background: {p['surface']};"
            f"  border: 1px solid {p['border']}; border-radius: 12px; }}"
        )
        self._first_preview.setStyleSheet(
            f"background: {p['image_placeholder'] if 'image_placeholder' in p else p['surface_hover']};"
            f"border-radius: 10px;"
        )
        self._first_name_lbl.setStyleSheet(
            f"color: {p['text']}; font-size: 12px; background: transparent;"
        )
        self._first_status_lbl.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 11px; background: transparent;"
        )
        self._first_remove_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {p['text_dim']};"
            f"  border: none; font-size: 16px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {p['danger_text']}; }}"
        )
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
            f"  font-size: 13px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: 2px solid {p['accent']}; }}"
            f"QPushButton:disabled {{ background: {p['surface']}; color: {p['text_dim']};"
            f"  border: 2px solid {p['border']}; }}"
        )
        self._progress_bar.setStyleSheet(
            f"QProgressBar {{ background: {p['progress_bg']}; border: none; border-radius: 4px; }}"
            f"QProgressBar::chunk {{ background: {p['accent']}; border-radius: 4px; }}"
        )
        self._progress_lbl.setStyleSheet(
            f"color: {p['text_sec']}; font-size: 12px; background: transparent;"
        )
        self._save_btn.setStyleSheet(
            f"QPushButton {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: none; border-radius: 10px; font-size: 14px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p['accent_grad_h']}; }}"
            f"QPushButton:disabled {{ background: {p['surface']}; color: {p['text_dim']};"
            f"  border: 1px solid {p['border']}; }}"
        )
        self._sec_prompt.apply_theme(p)
        self._sec_tags.apply_theme(p)
        self._tag_input.apply_theme(p)
        for card in self._file_cards:
            card.apply_theme(p)

    def reset(self):
        self._clear_files()
        self._prompt_edit.clear()
        self._tag_input.clear_tags()
        self._ai_prompts.clear()
        self._ai_btn.setEnabled(True)
        self._ai_btn.setText("AI 反推 Prompt")
        self._progress_bar.hide()
        self._progress_lbl.hide()
        self._progress_lbl.setText("")

    def _refresh_tag_suggestions(self):
        all_tags = self.db.get_all_tags()
        tag_names = [t["name"] for t in all_tags]
        self._tag_input.set_suggestions(tag_names)

    # ── File pick / drag-drop ──

    def _pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择图片（可多选）", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;All Files (*)",
        )
        if paths:
            self._add_files(paths)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                ext = os.path.splitext(url.toLocalFile())[1].lower()
                if ext in _SUPPORTED_EXTS:
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event: QDropEvent):
        paths = []
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path and os.path.splitext(path)[1].lower() in _SUPPORTED_EXTS:
                paths.append(path)
        if paths:
            self._add_files(paths)

    def _add_files(self, paths: list[str]):
        existing = set(self._file_paths)
        dup_names = []
        for path in paths:
            if path in existing:
                continue
            file_hash = Database.compute_file_hash(path)
            existing_img = self.db.find_by_hash(file_hash)
            if existing_img:
                dup_names.append(os.path.basename(path))
                continue
            self._file_paths.append(path)
            idx = len(self._file_paths) - 1
            card = _FileCard(idx, path, self._pal, self._file_list_widget)
            card.remove_requested.connect(self._remove_file)
            self._file_cards.append(card)
            self._file_list_layout.insertWidget(
                self._file_list_layout.count() - 1, card
            )
        if dup_names:
            names = "\n".join(f"  • {n}" for n in dup_names[:10])
            suffix = f"\n  ...等共 {len(dup_names)} 张" if len(dup_names) > 10 else ""
            QMessageBox.information(
                self, "重复图片",
                f"以下图片已存在于灵感库中，已自动跳过：\n{names}{suffix}"
            )
        self._update_count()

    def _remove_file(self, index: int):
        for i, card in enumerate(self._file_cards):
            if card.index == index:
                self._file_list_layout.removeWidget(card)
                card.deleteLater()
                self._file_cards.pop(i)
                self._file_paths[index] = None
                break
        self._update_count()

    def _clear_files(self):
        for card in self._file_cards:
            self._file_list_layout.removeWidget(card)
            card.deleteLater()
        self._file_cards.clear()
        self._file_paths.clear()
        self._update_count()

    def _update_count(self):
        valid = [p for p in self._file_paths if p is not None]
        has_files = bool(valid)
        self._empty_zone.setVisible(not has_files)
        self._files_zone.setVisible(has_files)
        if valid:
            self._file_count_lbl.setText(f"已选择 {len(valid)} 张图片")
        else:
            self._file_count_lbl.setText("")
        self._refresh_first_preview()

    # ── First image preview ──

    def _refresh_first_preview(self):
        valid = [(i, p) for i, p in enumerate(self._file_paths) if p is not None]
        if not valid:
            self._first_valid_idx = None
            self._first_preview_pix = None
            self._preview_container.hide()
            self._file_scroll.show()
            return

        first_idx, first_path = valid[0]
        old_first = self._first_valid_idx
        self._first_valid_idx = first_idx

        pix = QPixmap(first_path)
        if not pix.isNull():
            self._first_preview_pix = pix
            self._rescale_first_preview()

        name = os.path.basename(first_path)
        self._first_name_lbl.setText(name if len(name) <= 40 else name[:37] + "...")
        self._first_status_lbl.setText("等待中")
        self._preview_container.show()

        if old_first is not None and old_first != first_idx:
            for card in self._file_cards:
                if card.index == old_first:
                    card.show()
                    break

        for card in self._file_cards:
            if card.index == first_idx:
                card.hide()
                break

        has_more = len(valid) > 1
        self._file_scroll.setVisible(has_more)

    def _rescale_first_preview(self):
        if not self._first_preview_pix or self._first_preview_pix.isNull():
            return
        w = max(self._first_preview.width() - 4, 200)
        h = max(self._first_preview.height() - 4, 200)
        scaled = self._first_preview_pix.scaled(
            w, h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._first_preview.setPixmap(scaled)

    def _remove_first_image(self):
        if self._first_valid_idx is not None:
            self._remove_file(self._first_valid_idx)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 右侧高度锁为左侧，避免选 tag 时右侧变高带动整页变高、左侧预览缩放
        if self._left_stack.height() > 0:
            self._right_scroll.setFixedHeight(self._left_stack.height())
        if self._first_preview_pix:
            self._preview_resize_timer.start()

    # ── AI Analyze ──

    def _on_ai_analyze(self):
        valid_paths = [(i, p) for i, p in enumerate(self._file_paths) if p is not None]
        if not valid_paths:
            QMessageBox.information(self, "提示", "请先选择至少一张图片。")
            return

        cfg = load_ai_config(self.db)
        system_prompt = self.db.get_setting("system_prompt") or ""
        if cfg is None:
            QMessageBox.information(self, "提示", MISSING_CONFIG_HINT)
            return

        if self._ai_thread and self._ai_thread.isRunning():
            QMessageBox.warning(self, "提示", "AI 分析正在进行中，请稍候。")
            return

        self._ai_btn.setEnabled(False)
        self._ai_btn.setText("正在分析...")
        self._ai_prompts.clear()
        self._ai_done_count = 0
        self._ai_total = len(valid_paths)

        self._progress_bar.setMaximum(self._ai_total)
        self._progress_bar.setValue(0)
        self._progress_bar.show()
        self._progress_lbl.setText(f"AI 分析中 0/{self._ai_total}")
        self._progress_lbl.show()

        items = [
            {
                "index": i, "path": p,
                "api_key": cfg.api_key, "endpoint_id": cfg.model,
                "base_url": cfg.base_url,
                "system_prompt": system_prompt,
            }
            for i, p in valid_paths
        ]

        self._ai_thread = QThread()
        self._ai_analyze_worker = _BatchAnalyzeWorker(items)
        self._ai_analyze_worker.moveToThread(self._ai_thread)
        self._ai_thread.started.connect(self._ai_analyze_worker.run)
        self._ai_analyze_worker.progress.connect(self._on_ai_item_done)
        self._ai_analyze_worker.error.connect(self._on_ai_item_error)
        self._ai_analyze_worker.all_done.connect(self._on_ai_all_done)
        self._ai_thread.start()

    def _on_ai_item_done(self, file_index: int, prompt: str):
        self._ai_prompts[file_index] = prompt
        self._ai_done_count += 1
        self._progress_bar.setValue(self._ai_done_count)
        self._progress_lbl.setText(f"AI 分析中 {self._ai_done_count}/{self._ai_total}")

        if file_index == self._first_valid_idx:
            self._first_status_lbl.setText("已分析")
        for card in self._file_cards:
            if card.index == file_index:
                card.set_status("已分析")
                break

    def _on_ai_item_error(self, file_index: int, error_msg: str):
        self._ai_done_count += 1
        self._progress_bar.setValue(self._ai_done_count)
        self._progress_lbl.setText(f"AI 分析中 {self._ai_done_count}/{self._ai_total}")

        if file_index == self._first_valid_idx:
            self._first_status_lbl.setText("分析失败")
        for card in self._file_cards:
            if card.index == file_index:
                card.set_status("分析失败")
                break

    def _on_ai_all_done(self):
        self._ai_thread.quit()
        self._ai_thread.wait()
        self._ai_analyze_worker.deleteLater()
        self._ai_analyze_worker = None
        self._ai_thread.deleteLater()
        self._ai_thread = None
        self._ai_btn.setEnabled(True)
        self._ai_btn.setText("AI 反推 Prompt")

        ok = len(self._ai_prompts)
        fail = self._ai_total - ok
        if fail:
            self._progress_lbl.setText(f"分析完成！成功 {ok} 张，失败 {fail} 张")
        else:
            self._progress_lbl.setText(f"分析完成！共 {ok} 张")

        valid_paths = [p for p in self._file_paths if p is not None]
        if len(valid_paths) == 1 and self._ai_prompts:
            only_prompt = next(iter(self._ai_prompts.values()))
            self._prompt_edit.setPlainText(only_prompt)

    # ── Save ──

    def _save(self):
        valid_paths = [(i, p) for i, p in enumerate(self._file_paths) if p is not None]
        if not valid_paths:
            QMessageBox.information(self, "提示", "请先选择至少一张图片。")
            return

        if self._ai_thread and self._ai_thread.isRunning():
            QMessageBox.warning(self, "提示", "AI 分析尚未完成，请等待分析结束后再保存。")
            return

        self._save_btn.setEnabled(False)
        self._save_btn.setText("正在保存...")
        self._progress_bar.setMaximum(len(valid_paths))
        self._progress_bar.setValue(0)
        self._progress_bar.show()
        self._progress_lbl.show()

        shared_prompt = self._prompt_edit.toPlainText().strip()
        shared_tags = self._tag_input.get_tags()

        items = []
        for orig_idx, src in valid_paths:
            ext = os.path.splitext(src)[1]
            dst = os.path.join(self.images_dir, f"{uuid.uuid4().hex}{ext}")
            per_image_prompt = shared_prompt or self._ai_prompts.get(orig_idx, "")
            items.append({
                "src": src, "dst": dst,
                "orig_idx": orig_idx,
                "filename": os.path.basename(src),
                "shared_prompt": per_image_prompt,
                "shared_tags": shared_tags,
                "ai": False,
            })

        self._save_items = items
        self._save_done_count = 0

        self._worker_thread = QThread()
        self._batch_worker = _BatchSaveWorker(items)
        self._batch_worker.moveToThread(self._worker_thread)
        self._worker_thread.started.connect(self._batch_worker.run)
        self._batch_worker.progress.connect(self._on_item_done)
        self._batch_worker.error.connect(self._on_item_error)
        self._batch_worker.all_done.connect(self._on_all_done)
        self._worker_thread.start()

    def _on_item_done(self, index: int, dst_path: str, colors: list, ai_prompt: str, file_hash: str = ""):
        item = self._save_items[index]
        prompt = ai_prompt if ai_prompt else item["shared_prompt"]
        try:
            image_id = self.db.add_image(
                filename=item["filename"],
                stored_path=dst_path,
                prompt=prompt,
                colors=colors,
                file_hash=file_hash,
            )
            if item["shared_tags"]:
                self.db.set_image_tags(image_id, item["shared_tags"])
        except Exception:
            try:
                os.remove(dst_path)
            except OSError:
                pass

        self._save_done_count += 1
        self._progress_bar.setValue(self._save_done_count)
        total = len(self._save_items)
        self._progress_lbl.setText(f"保存中 {self._save_done_count}/{total}")

        orig = item["orig_idx"]
        if orig == self._first_valid_idx:
            self._first_status_lbl.setText("\u2713 完成")
        for card in self._file_cards:
            if card.index == orig:
                card.set_status("\u2713 完成")
                break

    def _on_item_error(self, index: int, error_msg: str):
        item = self._save_items[index]
        self._save_done_count += 1
        self._progress_bar.setValue(self._save_done_count)

        orig = item["orig_idx"]
        if orig == self._first_valid_idx:
            self._first_status_lbl.setText("\u2717 失败")
        for card in self._file_cards:
            if card.index == orig:
                card.set_status("\u2717 失败")
                break

    def _on_all_done(self):
        self._worker_thread.quit()
        self._worker_thread.wait()
        self._batch_worker.deleteLater()
        self._batch_worker = None
        self._worker_thread.deleteLater()
        self._worker_thread = None
        self._save_btn.setEnabled(True)
        self._save_btn.setText("保存到灵感库")
        self._progress_lbl.setText(f"全部完成！共处理 {len(self._save_items)} 张图片")

        self._refresh_tag_suggestions()
        self.image_saved.emit()
