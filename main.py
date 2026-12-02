import sys
import os
import ctypes

from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle
from PySide6.QtGui import QIcon

from app.database import Database
from app.ui.main_window import MainWindow
from app.ui.gallery_widget import set_thumb_dir
from app.ui.theme import app_font


class _NoFocusRectStyle(QProxyStyle):
    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            return
        super().drawPrimitive(element, option, painter, widget)

if getattr(sys, "frozen", False):
    _EXE_DIR = os.path.dirname(sys.executable)
    _BUNDLE_DIR = sys._MEIPASS
else:
    _EXE_DIR = os.path.dirname(os.path.abspath(__file__))
    _BUNDLE_DIR = _EXE_DIR

DATA_DIR = os.path.join(_EXE_DIR, "data")
IMAGES_DIR = os.path.join(DATA_DIR, "images")
THUMBS_DIR = os.path.join(DATA_DIR, "thumbs")
DB_PATH = os.path.join(DATA_DIR, "app.db")


def main():
    os.makedirs(IMAGES_DIR, exist_ok=True)
    os.makedirs(THUMBS_DIR, exist_ok=True)
    set_thumb_dir(THUMBS_DIR)

    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "prompt.inspiration.app"
        )

    db = Database(DB_PATH)
    db.init_tables()
    db.backfill_hashes()

    app = QApplication(sys.argv)
    app.setFont(app_font())
    app.setStyle(_NoFocusRectStyle("Fusion"))

    icon_path = os.path.join(_BUNDLE_DIR, "assets", "icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    window = MainWindow(db, IMAGES_DIR)
    window.show()

    exit_code = app.exec()
    db.close()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
