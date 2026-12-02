from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QPushButton, QStackedWidget, QLabel,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor

from app.database import Database
from app.ui.theme import ThemeManager
from app.ui.upload_page import UploadPage
from app.ui.library_page import LibraryPage
from app.ui.settings_dialog import SettingsDialog
from app.ui.backup_dialog import BackupDialog


class MainWindow(QMainWindow):

    def __init__(self, db: Database, images_dir: str, parent=None):
        super().__init__(parent)
        self.db = db
        self.images_dir = images_dir

        self.theme = ThemeManager(self)
        saved = self.db.get_setting("theme")
        if saved == "light":
            self.theme.set_dark(False)
        self.theme.changed.connect(self._apply_theme)

        self.setWindowTitle("Inspira  —  图片灵感集")
        self.setMinimumSize(1200, 740)

        self._build_ui()
        self._apply_theme()
        self._go_to_library()

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ── Top bar ──
        self._top_bar = QWidget()
        self._top_bar.setObjectName("topBar")
        self._top_bar.setFixedHeight(56)
        tb = QHBoxLayout(self._top_bar)
        tb.setContentsMargins(20, 0, 20, 0)
        tb.setSpacing(12)

        self._brand_dot = QLabel()
        self._brand_dot.setFixedSize(10, 10)
        tb.addWidget(self._brand_dot, alignment=Qt.AlignmentFlag.AlignVCenter)
        tb.addSpacing(8)

        self._brand = QLabel("Inspira")
        tb.addWidget(self._brand)
        tb.addSpacing(24)

        self._nav_upload = QPushButton("上传图片")
        self._nav_upload.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._nav_upload.setFixedHeight(34)
        self._nav_upload.clicked.connect(self._go_to_upload)
        tb.addWidget(self._nav_upload)

        self._nav_library = QPushButton("图片灵感库")
        self._nav_library.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._nav_library.setFixedHeight(34)
        self._nav_library.clicked.connect(self._go_to_library)
        tb.addWidget(self._nav_library)

        tb.addStretch()

        self._backup_btn = QPushButton("备份")
        self._backup_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._backup_btn.setFixedHeight(34)
        self._backup_btn.clicked.connect(self._open_backup)
        tb.addWidget(self._backup_btn)

        self._theme_btn = QPushButton()
        self._theme_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._theme_btn.setFixedSize(36, 36)
        self._theme_btn.clicked.connect(self._toggle_theme)
        tb.addWidget(self._theme_btn)

        self._settings_btn = QPushButton("设置")
        self._settings_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._settings_btn.setFixedHeight(34)
        self._settings_btn.clicked.connect(self._open_settings)
        tb.addWidget(self._settings_btn)

        root_layout.addWidget(self._top_bar)

        # ── Pages ──
        self._stack = QStackedWidget()
        root_layout.addWidget(self._stack, stretch=1)

        self._upload_page = UploadPage(self.db, self.images_dir, self.theme.p)
        self._upload_page.image_saved.connect(self._on_image_saved)
        self._stack.addWidget(self._upload_page)

        self._library_page = LibraryPage(self.db, self.images_dir, self.theme.p)
        self._stack.addWidget(self._library_page)

    # ── Navigation ──

    def _go_to_upload(self):
        self._upload_page.reset()
        self._stack.setCurrentIndex(0)
        self._update_nav_style()

    def _go_to_library(self):
        self._library_page.refresh()
        self._stack.setCurrentIndex(1)
        self._update_nav_style()

    def _on_image_saved(self):
        self._stack.setCurrentIndex(1)
        self._update_nav_style()
        QTimer.singleShot(0, self._library_page.refresh)

    # ── Theme ──

    def _toggle_theme(self):
        self.theme.toggle()
        self.db.set_setting("theme", "dark" if self.theme.is_dark() else "light")

    def _apply_theme(self):
        p = self.theme.p
        self.setStyleSheet(f"QMainWindow {{ background: {p['bg']}; }}")

        self._top_bar.setStyleSheet(
            f"#topBar {{ background: {p['bg_alt']};"
            f"  border-bottom: 1px solid {p['border']}; }}"
        )
        self._brand.setStyleSheet(
            f"color: {p['text']}; font-size: 18px; font-weight: 700;"
            "letter-spacing: 1px; background: transparent;"
        )
        self._brand_dot.setStyleSheet(
            f"background: {p['accent_grad']}; border-radius: 5px;"
        )
        nav_sec_style = (
            f"QPushButton {{ background: {p['input_bg']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  font-size: 13px; padding: 0 16px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']};"
            f"  border: 1px solid {p['border_hover']}; }}"
        )
        self._backup_btn.setStyleSheet(nav_sec_style)
        self._settings_btn.setStyleSheet(nav_sec_style)
        icon = "\u263e" if self.theme.is_dark() else "\u2600"
        self._theme_btn.setText(icon)
        self._theme_btn.setStyleSheet(
            f"QPushButton {{ background: {p['input_bg']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 18px;"
            f"  font-size: 18px; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
        )
        self._update_nav_style()
        self._upload_page.apply_theme(p)
        self._library_page.apply_theme(p)

    def _update_nav_style(self):
        p = self.theme.p
        current = self._stack.currentIndex()
        for idx, btn in enumerate((self._nav_upload, self._nav_library)):
            if idx == current:
                btn.setStyleSheet(
                    f"QPushButton {{ background: {p['accent_bg']}; color: {p['text']};"
                    f"  border: none; border-radius: 8px; font-size: 13px;"
                    f"  font-weight: 600; padding: 0 18px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background: transparent; color: {p['text_sec']};"
                    f"  border: none; border-radius: 8px; font-size: 13px;"
                    f"  padding: 0 18px; }}"
                    f"QPushButton:hover {{ background: {p['surface_hover']}; color: {p['text']}; }}"
                )

    # ── Settings ──

    def _open_backup(self):
        dlg = BackupDialog(self.db, self.images_dir, self.theme.p, self)
        dlg.data_changed.connect(self._library_page.refresh)
        dlg.exec()

    def _open_settings(self):
        dlg = SettingsDialog(self.db, self.theme.p, self)
        dlg.exec()
