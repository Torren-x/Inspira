from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QLineEdit, QLayout, QSizePolicy, QCompleter,
)
from PySide6.QtCore import Signal, Qt, QRect, QSize, QPoint, QStringListModel
from PySide6.QtGui import QCursor


class FlowLayout(QLayout):
    """Simple flow layout that wraps widgets to the next row."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._spacing = spacing
        self._items = []

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def spacing(self):
        return self._spacing

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        sp = self._spacing

        for item in self._items:
            w = item.sizeHint().width()
            h = item.sizeHint().height()
            if x + w > effective.right() + 1 and line_height > 0:
                x = effective.x()
                y += line_height + sp
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item.sizeHint()))
            x += w + sp
            line_height = max(line_height, h)
        return y + line_height - rect.y() + m.bottom()


class TagChip(QWidget):
    removed = Signal(str)

    def __init__(self, text: str, palette: dict, parent=None):
        super().__init__(parent)
        self.tag_text = text
        self._pal = palette
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 4, 3)
        layout.setSpacing(4)

        self.label = QLabel(text)
        layout.addWidget(self.label)

        self.close_btn = QPushButton("\u00d7")
        self.close_btn.setFixedSize(18, 18)
        self.close_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.close_btn.clicked.connect(lambda: self.removed.emit(self.tag_text))
        layout.addWidget(self.close_btn)

        self.apply_theme(palette)

    def apply_theme(self, p: dict):
        self._pal = p
        self.setStyleSheet(
            f"TagChip {{ background: {p['tag_bg']}; border-radius: 10px; }}"
        )
        self.label.setStyleSheet(
            f"color: {p['tag_text']}; font-size: 12px; background: transparent;"
        )
        self.close_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {p['tag_close']};"
            f"  border: none; font-size: 14px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {p['tag_close_hover']}; }}"
        )


class TagInput(QWidget):
    tags_changed = Signal(list)

    def __init__(self, palette: dict, parent=None):
        super().__init__(parent)
        self._pal = palette
        self._tags: list[str] = []

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        self._flow_container = QWidget()
        self._flow_container.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self._flow_layout = FlowLayout(self._flow_container, spacing=6)
        self._flow_layout.setContentsMargins(0, 0, 0, 0)
        self._flow_container.setVisible(False)
        main_layout.addWidget(self._flow_container)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(4)

        self._input = QLineEdit()
        self._input.setPlaceholderText("输入标签后按回车添加，或点击 ▼ 选择已有标签")
        self._input.setFixedHeight(32)
        self._input.returnPressed.connect(self._add_from_input)
        input_row.addWidget(self._input)

        self._dropdown_btn = QPushButton("▼")
        self._dropdown_btn.setFixedSize(32, 32)
        self._dropdown_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._dropdown_btn.setToolTip("选择已有标签")
        self._dropdown_btn.clicked.connect(self._show_suggestions)
        input_row.addWidget(self._dropdown_btn)

        main_layout.addLayout(input_row)

        self._suggestions: list[str] = []
        self._completer_model = QStringListModel()
        self._completer = QCompleter()
        self._completer.setModel(self._completer_model)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.activated.connect(self._on_completer_activated)
        self._input.setCompleter(self._completer)

        self.apply_theme(palette)

    def apply_theme(self, p: dict):
        self._pal = p
        self._input.setStyleSheet(
            f"QLineEdit {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  padding: 4px 10px; font-size: 12px; }}"
            f"QLineEdit:focus {{ border: 1px solid {p['input_focus_border']}; }}"
            f"QLineEdit::placeholder {{ color: {p['placeholder']}; }}"
        )
        self._dropdown_btn.setStyleSheet(
            f"QPushButton {{ background: {p['input_bg']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 6px;"
            f"  font-size: 11px; }}"
            f"QPushButton:hover {{ background: {p['accent_bg']}; color: {p['accent']};"
            f"  border: 1px solid {p['accent_border']}; }}"
        )
        popup = self._completer.popup()
        if popup:
            popup.setStyleSheet(
                f"QListView {{ background: {p['input_bg']}; color: {p['text']};"
                f"  border: 1px solid {p['border']}; border-radius: 6px;"
                f"  padding: 4px; font-size: 12px; outline: none; }}"
                f"QListView::item {{ padding: 4px 8px; border-radius: 4px; }}"
                f"QListView::item:hover {{ background: {p['accent_bg']}; }}"
                f"QListView::item:selected {{ background: {p['accent_bg']};"
                f"  color: {p['accent']}; }}"
            )
        for i in range(self._flow_layout.count()):
            w = self._flow_layout.itemAt(i).widget()
            if isinstance(w, TagChip):
                w.apply_theme(p)

    def set_suggestions(self, tags: list[str]):
        """Set the list of existing tags available for dropdown selection."""
        self._suggestions = list(tags)
        self._update_completer()

    def _update_completer(self):
        available = [t for t in self._suggestions if t not in self._tags]
        self._completer_model.setStringList(available)

    def _show_suggestions(self):
        self._update_completer()
        self._input.setFocus()
        self._input.clear()
        self._completer.setCompletionPrefix("")
        self._completer.complete()

    def _on_completer_activated(self, text: str):
        if text and text not in self._tags:
            self._tags.append(text)
            self._rebuild_chips()
            self._update_completer()
            self.tags_changed.emit(self._tags)
        self._input.clear()

    def set_tags(self, tags: list[str]):
        self._tags = list(tags)
        self._input.clear()
        self._rebuild_chips()
        self._update_completer()

    def get_tags(self) -> list[str]:
        self._flush_pending()
        return list(self._tags)

    def _flush_pending(self):
        """Auto-commit any text sitting in the input field."""
        text = self._input.text().strip()
        if text and text not in self._tags:
            self._tags.append(text)
            self._input.clear()
            self._rebuild_chips()
            self._update_completer()
            self.tags_changed.emit(self._tags)

    def clear_tags(self):
        self._tags.clear()
        self._input.clear()
        self._rebuild_chips()
        self._update_completer()

    def _add_from_input(self):
        text = self._input.text().strip()
        if text and text not in self._tags:
            self._tags.append(text)
            self._input.clear()
            self._rebuild_chips()
            self._update_completer()
            self.tags_changed.emit(self._tags)

    def _remove_tag(self, text: str):
        if text in self._tags:
            self._tags.remove(text)
            self._rebuild_chips()
            self._update_completer()
            self.tags_changed.emit(self._tags)

    def _rebuild_chips(self):
        while self._flow_layout.count():
            item = self._flow_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for tag in self._tags:
            chip = TagChip(tag, self._pal, self._flow_container)
            chip.removed.connect(self._remove_tag)
            self._flow_layout.addWidget(chip)
        self._flow_container.setVisible(bool(self._tags))
        self._flow_container.updateGeometry()
