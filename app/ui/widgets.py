from PySide6.QtWidgets import QLabel


class SectionTitle(QLabel):
    """Reusable uppercase section header label."""

    def __init__(self, text: str, palette: dict, parent=None):
        super().__init__(text, parent)
        self._apply(palette)

    def _apply(self, p: dict):
        self.setStyleSheet(
            f"color: {p['text']}; font-size: 12px; font-weight: 700;"
            "letter-spacing: 2px; padding: 0; margin: 0; background: transparent;"
        )

    def apply_theme(self, p: dict):
        self._apply(p)
