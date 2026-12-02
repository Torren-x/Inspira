from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor

from app.ui.theme import DARK


class ConfirmDialog(QDialog):
    """Themed confirmation dialog replacing the ugly native QMessageBox."""

    def __init__(self, title: str, message: str, palette: dict | None = None,
                 confirm_text: str = "确认删除", cancel_text: str = "取消",
                 danger: bool = True, parent=None):
        super().__init__(parent)
        self._pal = palette or DARK
        self.setWindowTitle(title)
        self.setFixedSize(420, 200)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(0)

        self._title_lbl = QLabel(title)
        layout.addWidget(self._title_lbl)
        layout.addSpacing(14)

        self._msg_lbl = QLabel(message)
        self._msg_lbl.setWordWrap(True)
        layout.addWidget(self._msg_lbl)
        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        self._cancel_btn = QPushButton(cancel_text)
        self._cancel_btn.setFixedSize(100, 36)
        self._cancel_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self._cancel_btn)

        self._confirm_btn = QPushButton(confirm_text)
        self._confirm_btn.setFixedSize(120, 36)
        self._confirm_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._confirm_btn.clicked.connect(self.accept)
        self._danger = danger
        btn_row.addWidget(self._confirm_btn)

        layout.addLayout(btn_row)
        self._apply_theme()

    def _apply_theme(self):
        p = self._pal
        self.setStyleSheet(f"QDialog {{ background: {p['dialog_bg']}; border-radius: 12px; }}")
        self._title_lbl.setStyleSheet(
            f"color: {p['text']}; font-size: 16px; font-weight: 700; background: transparent;"
        )
        self._msg_lbl.setStyleSheet(
            f"color: {p['text_sec']}; font-size: 13px; line-height: 1.5; background: transparent;"
        )
        self._cancel_btn.setStyleSheet(
            f"QPushButton {{ background: {p['surface_hover']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {p['input_bg']}; color: {p['text']}; }}"
        )
        if self._danger:
            self._confirm_btn.setStyleSheet(
                f"QPushButton {{ background: {p['danger_bg']}; color: {p['danger_text']};"
                f"  border: 1px solid {p['danger_border']}; border-radius: 8px;"
                f"  font-size: 13px; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {p['danger_hover_bg']};"
                f"  color: {p['danger_hover_text']};"
                f"  border: 1px solid {p['danger_hover_border']}; }}"
            )
        else:
            self._confirm_btn.setStyleSheet(
                f"QPushButton {{ background: {p['accent_grad']}; color: #fff;"
                f"  border: none; border-radius: 8px; font-size: 13px; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {p['accent_grad_h']}; }}"
            )
