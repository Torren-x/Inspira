from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QFont

# Primary UI font stack. Segoe UI carries the Latin glyphs; Microsoft YaHei UI
# picks up CJK via Qt's per-character fallback. "Segoe UI Variable Text" is
# Windows 11 only and simply doesn't resolve on Win10, so it costs nothing to
# list first. The emoji/symbol families at the tail ensure glyphs like ★ ☆ ✓
# × ☀ ☾ 🎨 render consistently instead of via an arbitrary platform fallback.
FONT_FAMILIES = [
    "Segoe UI Variable Text",
    "Segoe UI",
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "Apple Color Emoji",
    "Segoe UI Emoji",
    "Segoe UI Symbol",
    "Noto Color Emoji",
]
# Base type size, matched to super-productivity's 14px body (14px = 10.5pt).
# Most widgets override this via QSS `font-size`; this value governs native
# dialogs, tooltips and any unstyled text.
FONT_SIZE_PT = 10.5

# For QSS `font-family:` declarations, which take a comma-separated string.
FONT_STACK_CSS = ", ".join(f"'{f}'" for f in FONT_FAMILIES)


def app_font(size_pt: float = FONT_SIZE_PT, weight: int = 0) -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPointSizeF(size_pt)
    if weight:
        f.setWeight(QFont.Weight(weight))
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return f


DARK = {
    "name": "dark",
    "bg": "#131316",
    "bg_alt": "#1a1a1f",
    "surface": "#1e1e23",
    "surface_hover": "#28282e",
    "text": "#e8e8ed",
    "text_sec": "#a0a0aa",
    "text_dim": "#6a6a74",
    "border": "#2e2e36",
    "border_hover": "#40404a",
    "accent": "#5b8def",
    "accent2": "#7c6cf0",
    "accent_bg": "#1c2640",
    "accent_border": "#4470c0",
    "accent_grad": "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #5b8def,stop:1 #7c6cf0)",
    "accent_grad_h": "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #4a7cde,stop:1 #6b5bdf)",
    "danger_bg": "#2a1418",
    "danger_text": "#e07070",
    "danger_border": "#4a2028",
    "danger_hover_bg": "#3a1820",
    "danger_hover_text": "#f06060",
    "danger_hover_border": "#6a2830",
    "input_bg": "#1c1c22",
    "input_focus_bg": "#181e2c",
    "input_focus_border": "#5b8def",
    "placeholder": "#5a5a64",
    "scrollbar": "#38383e",
    "scrollbar_hover": "#4e4e56",
    "card_bg": "#1a1a20",
    "card_border": "#2a2a32",
    "card_hover_bg": "#222228",
    "card_hover_border": "#3a3a44",
    "card_sel_bg": "#1c2640",
    "card_sel_border": "#5b8def",
    "thumb_bg": "#1c1c20",
    "tag_bg": "#1c2640",
    "tag_text": "#9cbcf5",
    "tag_close": "#888",
    "tag_close_hover": "#ffffff",
    "combo_popup_bg": "#28282e",
    "combo_popup_text": "#ddd",
    "combo_popup_sel": "#2a3550",
    "dropzone_border": "#4470c0",
    "dropzone_bg": "#161a24",
    "dropzone_hover_border": "#5b8def",
    "dropzone_hover_bg": "#1a2030",
    "progress_bg": "#28282e",
    "sidebar_item_sel": "#1c2640",
    "image_placeholder": "#1a1a20",
    "dialog_bg": "#1e1e24",
}

LIGHT = {
    "name": "light",
    "bg": "#f5f5f7",
    "bg_alt": "#eaeaec",
    "surface": "#ffffff",
    "surface_hover": "#e8e8ec",
    "text": "#1d1d1f",
    "text_sec": "#48484a",
    "text_dim": "#8e8e93",
    "border": "rgba(0,0,0,0.13)",
    "border_hover": "rgba(0,0,0,0.22)",
    "accent": "#4a7cde",
    "accent2": "#6b5bdf",
    "accent_bg": "rgba(91,141,239,0.12)",
    "accent_border": "rgba(91,141,239,0.55)",
    "accent_grad": "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #4a7cde,stop:1 #6b5bdf)",
    "accent_grad_h": "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #3a6cce,stop:1 #5a4bcf)",
    "danger_bg": "rgba(220,60,60,0.10)",
    "danger_text": "#c0392b",
    "danger_border": "rgba(220,60,60,0.25)",
    "danger_hover_bg": "rgba(220,60,60,0.18)",
    "danger_hover_text": "#a93226",
    "danger_hover_border": "rgba(220,60,60,0.40)",
    "input_bg": "#ffffff",
    "input_focus_bg": "rgba(91,141,239,0.06)",
    "input_focus_border": "rgba(91,141,239,0.6)",
    "placeholder": "rgba(0,0,0,0.32)",
    "scrollbar": "rgba(0,0,0,0.15)",
    "scrollbar_hover": "rgba(0,0,0,0.28)",
    "card_bg": "#ffffff",
    "card_border": "rgba(0,0,0,0.10)",
    "card_hover_bg": "#f0f0f4",
    "card_hover_border": "rgba(0,0,0,0.20)",
    "card_sel_bg": "rgba(91,141,239,0.14)",
    "card_sel_border": "rgba(91,141,239,0.65)",
    "thumb_bg": "#e4e4e8",
    "tag_bg": "rgba(91,141,239,0.14)",
    "tag_text": "#3a6cce",
    "tag_close": "rgba(0,0,0,0.4)",
    "tag_close_hover": "rgba(0,0,0,0.7)",
    "combo_popup_bg": "#ffffff",
    "combo_popup_text": "#333",
    "combo_popup_sel": "rgba(91,141,239,0.18)",
    "dropzone_border": "rgba(91,141,239,0.45)",
    "dropzone_bg": "rgba(91,141,239,0.05)",
    "dropzone_hover_border": "rgba(91,141,239,0.65)",
    "dropzone_hover_bg": "rgba(91,141,239,0.10)",
    "progress_bg": "rgba(0,0,0,0.08)",
    "sidebar_item_sel": "rgba(91,141,239,0.14)",
    "image_placeholder": "rgba(0,0,0,0.06)",
    "dialog_bg": "#eeeeef",
}


class ThemeManager(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pal = DARK

    @property
    def p(self) -> dict:
        return self._pal

    def is_dark(self) -> bool:
        return self._pal["name"] == "dark"

    def set_dark(self, dark: bool = True):
        target = DARK if dark else LIGHT
        if target is not self._pal:
            self._pal = target
            self.changed.emit()

    def toggle(self):
        self.set_dark(not self.is_dark())
