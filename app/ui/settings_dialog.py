from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLineEdit,
    QPushButton, QLabel, QTextEdit, QTabWidget, QWidget, QComboBox, QStackedWidget,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor

from app.database import Database
from app.api_client import (
    DEFAULT_SYSTEM_PROMPT, PROVIDERS, PROVIDER_ARK, PROVIDER_DEEPSEEK, DEEPSEEK_DEFAULT_MODEL,
)
from app.ui.theme import DARK


class SettingsDialog(QDialog):
    def __init__(self, db: Database, palette: dict | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self._pal = palette or DARK
        self.setWindowTitle("设置")
        self.setFixedSize(580, 560)
        self._build_ui()
        self._load()
        self.apply_theme(self._pal)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(0)

        self._title = QLabel("设置")
        layout.addWidget(self._title)
        layout.addSpacing(16)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_api_tab(), "API 配置")
        self._tabs.addTab(self._build_prompt_tab(), "系统提示词")
        layout.addWidget(self._tabs, stretch=1)
        layout.addSpacing(20)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self._cancel_btn = QPushButton("取消")
        self._cancel_btn.setFixedHeight(38)
        self._cancel_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self._cancel_btn)

        self._save_btn = QPushButton("保存")
        self._save_btn.setFixedHeight(38)
        self._save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._save_btn.clicked.connect(self._save)
        btn_row.addWidget(self._save_btn)

        layout.addLayout(btn_row)

    def _build_api_tab(self) -> QWidget:
        tab = QWidget()
        vl = QVBoxLayout(tab)
        vl.setContentsMargins(4, 16, 4, 4)
        vl.setSpacing(0)

        self._lbl_provider = QLabel("服务商")
        vl.addWidget(self._lbl_provider)
        vl.addSpacing(6)
        self.provider_combo = QComboBox()
        for key, name in PROVIDERS.items():
            self.provider_combo.addItem(name, key)
        vl.addWidget(self.provider_combo)
        vl.addSpacing(16)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_ark_page())
        self._stack.addWidget(self._build_deepseek_page())
        self.provider_combo.currentIndexChanged.connect(self._stack.setCurrentIndex)
        vl.addWidget(self._stack, stretch=1)
        return tab

    def _build_ark_page(self) -> QWidget:
        page = QWidget()
        vl = QVBoxLayout(page)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        self._api_hint = QLabel(
            "在火山方舟控制台为 Doubao-Seed-2.0-mini 创建接入点（Endpoint），"
            "将 API Key 和 Endpoint ID 填入下方即可。"
        )
        self._api_hint.setWordWrap(True)
        vl.addWidget(self._api_hint)
        vl.addSpacing(16)

        self._lbl_key = QLabel("API KEY")
        vl.addWidget(self._lbl_key)
        vl.addSpacing(6)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("输入你的火山方舟 API Key")
        vl.addWidget(self.api_key_edit)
        vl.addSpacing(16)

        self._lbl_ep = QLabel("ENDPOINT ID")
        vl.addWidget(self._lbl_ep)
        vl.addSpacing(6)
        self.endpoint_edit = QLineEdit()
        self.endpoint_edit.setPlaceholderText("例如 ep-20260313xxxxx-xxxxx")
        vl.addWidget(self.endpoint_edit)
        vl.addStretch()
        return page

    def _build_deepseek_page(self) -> QWidget:
        page = QWidget()
        vl = QVBoxLayout(page)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        self._ds_hint = QLabel(
            "在 DeepSeek 开放平台申请 API Key（接口地址 https://api.deepseek.com）。"
            "模型需支持图片输入，默认 deepseek-flash，也可填 deepseek-v4-pro。"
        )
        self._ds_hint.setWordWrap(True)
        vl.addWidget(self._ds_hint)
        vl.addSpacing(16)

        self._lbl_ds_key = QLabel("API KEY")
        vl.addWidget(self._lbl_ds_key)
        vl.addSpacing(6)
        self.ds_key_edit = QLineEdit()
        self.ds_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.ds_key_edit.setPlaceholderText("输入你的 DeepSeek API Key")
        vl.addWidget(self.ds_key_edit)
        vl.addSpacing(16)

        self._lbl_ds_model = QLabel("MODEL")
        vl.addWidget(self._lbl_ds_model)
        vl.addSpacing(6)
        self.ds_model_edit = QLineEdit()
        self.ds_model_edit.setPlaceholderText(DEEPSEEK_DEFAULT_MODEL)
        vl.addWidget(self.ds_model_edit)
        vl.addStretch()
        return page

    def _build_prompt_tab(self) -> QWidget:
        tab = QWidget()
        vl = QVBoxLayout(tab)
        vl.setContentsMargins(4, 16, 4, 4)
        vl.setSpacing(0)

        self._prompt_hint = QLabel(
            "自定义发送给 AI 模型的系统提示词。你可以控制反推 prompt 的语言、风格、详细程度等。\n"
            "提示词中应要求模型返回 JSON 格式：{\"prompt\": \"...\"}。"
            "留空则使用默认提示词。"
        )
        self._prompt_hint.setWordWrap(True)
        vl.addWidget(self._prompt_hint)
        vl.addSpacing(12)

        self._lbl_sp = QLabel("SYSTEM PROMPT")
        vl.addWidget(self._lbl_sp)
        vl.addSpacing(6)

        self.prompt_edit = QTextEdit()
        self.prompt_edit.setObjectName("promptEditor")
        self.prompt_edit.setPlaceholderText("留空使用默认提示词...")
        vl.addWidget(self.prompt_edit, stretch=1)
        vl.addSpacing(8)

        reset_row = QHBoxLayout()
        reset_row.addStretch()
        self._reset_btn = QPushButton("恢复默认")
        self._reset_btn.setFixedHeight(30)
        self._reset_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._reset_btn.clicked.connect(self._reset_prompt)
        reset_row.addWidget(self._reset_btn)
        vl.addLayout(reset_row)

        return tab

    def apply_theme(self, p: dict):
        self._pal = p
        self.setStyleSheet(f"QDialog {{ background: {p['dialog_bg']}; }}")
        self._title.setStyleSheet(
            f"color: {p['text']}; font-size: 18px; font-weight: 700; background: transparent;"
        )
        tab_style = (
            f"QTabWidget::pane {{ border: none; background: transparent; }}"
            f"QTabBar::tab {{ background: {p['surface_hover']}; color: {p['text_sec']};"
            f"  border: none; padding: 8px 20px; font-size: 13px;"
            f"  border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 2px; }}"
            f"QTabBar::tab:selected {{ background: {p['accent_bg']}; color: {p['text']}; }}"
            f"QTabBar::tab:hover:!selected {{ background: {p['surface_hover']}; color: {p['text']}; }}"
        )
        self._tabs.setStyleSheet(tab_style)

        hint_style = f"color: {p['text_dim']}; font-size: 12px; background: transparent;"
        self._api_hint.setStyleSheet(hint_style)
        self._prompt_hint.setStyleSheet(hint_style)
        self._ds_hint.setStyleSheet(hint_style)

        field_label_style = (
            f"color: {p['text_sec']}; font-size: 11px; font-weight: 600;"
            f"letter-spacing: 1px; background: transparent;"
        )
        self._lbl_key.setStyleSheet(field_label_style)
        self._lbl_ep.setStyleSheet(field_label_style)
        self._lbl_sp.setStyleSheet(field_label_style)
        self._lbl_provider.setStyleSheet(field_label_style)
        self._lbl_ds_key.setStyleSheet(field_label_style)
        self._lbl_ds_model.setStyleSheet(field_label_style)

        input_style = (
            f"QLineEdit {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  padding: 10px 14px; font-size: 13px; }}"
            f"QLineEdit:focus {{ border: 1px solid {p['input_focus_border']};"
            f"  background: {p['input_focus_bg']}; }}"
            f"QLineEdit::placeholder {{ color: {p['placeholder']}; }}"
        )
        self.api_key_edit.setStyleSheet(input_style)
        self.endpoint_edit.setStyleSheet(input_style)
        self.ds_key_edit.setStyleSheet(input_style)
        self.ds_model_edit.setStyleSheet(input_style)
        self.provider_combo.setStyleSheet(
            f"QComboBox {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  padding: 8px 14px; font-size: 13px; }}"
            f"QComboBox QAbstractItemView {{ background: {p['input_bg']}; color: {p['text']}; }}"
        )

        self.prompt_edit.setStyleSheet(
            f"QTextEdit {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  padding: 10px 12px; font-size: 13px; }}"
            f"QTextEdit:focus {{ border: 1px solid {p['input_focus_border']};"
            f"  background: {p['input_focus_bg']}; }}"
        )
        self._cancel_btn.setStyleSheet(
            f"QPushButton {{ background: {p['surface_hover']}; color: {p['text_sec']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  font-size: 13px; padding: 0 24px; }}"
            f"QPushButton:hover {{ background: {p['input_bg']}; color: {p['text']}; }}"
        )
        self._save_btn.setStyleSheet(
            f"QPushButton {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: none; border-radius: 8px;"
            f"  font-size: 13px; font-weight: 600; padding: 0 32px; }}"
            f"QPushButton:hover {{ background: {p['accent_grad_h']}; }}"
        )
        self._reset_btn.setStyleSheet(
            f"QPushButton {{ background: {p['surface_hover']}; color: {p['text_dim']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  font-size: 12px; padding: 0 14px; }}"
            f"QPushButton:hover {{ background: {p['input_bg']}; color: {p['text_sec']}; }}"
        )

    def _load(self):
        self.api_key_edit.setText(self.db.get_setting("api_key") or "")
        self.endpoint_edit.setText(self.db.get_setting("endpoint_id") or "")
        self.ds_key_edit.setText(self.db.get_setting("deepseek_api_key") or "")
        self.ds_model_edit.setText(self.db.get_setting("deepseek_model") or "")
        idx = self.provider_combo.findData(self.db.get_setting("provider") or PROVIDER_ARK)
        self.provider_combo.setCurrentIndex(max(idx, 0))
        self._stack.setCurrentIndex(self.provider_combo.currentIndex())
        saved_prompt = self.db.get_setting("system_prompt") or ""
        self.prompt_edit.setPlainText(saved_prompt)

    def _save(self):
        self.db.set_setting("api_key", self.api_key_edit.text().strip())
        self.db.set_setting("endpoint_id", self.endpoint_edit.text().strip())
        self.db.set_setting("provider", self.provider_combo.currentData())
        self.db.set_setting("deepseek_api_key", self.ds_key_edit.text().strip())
        self.db.set_setting("deepseek_model", self.ds_model_edit.text().strip())
        self.db.set_setting("system_prompt", self.prompt_edit.toPlainText().strip())
        self.accept()

    def _reset_prompt(self):
        self.prompt_edit.setPlainText(DEFAULT_SYSTEM_PROMPT)
