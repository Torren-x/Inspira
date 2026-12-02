import os
import json
import shutil
import zipfile

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QMessageBox, QProgressBar,
)
from PySide6.QtGui import QCursor
from PySide6.QtCore import Qt, QThread, QObject, Signal

from app.database import Database


class _ZipExportWorker(QObject):
    progress = Signal(int)
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, db: Database, output_path: str):
        super().__init__()
        self._db = db
        self._output_path = output_path

    def run(self):
        try:
            images = self._db.search_images()
            total = len(images)
            with zipfile.ZipFile(self._output_path, "w", zipfile.ZIP_DEFLATED) as zf:
                metadata = []
                for i, img in enumerate(images):
                    tags = self._db.get_image_tags(img["id"])
                    stored = img.get("stored_path", "")
                    arc_name = ""
                    if stored and os.path.exists(stored):
                        arc_name = f"images/{os.path.basename(stored)}"
                        zf.write(stored, arc_name)
                    metadata.append({
                        "filename": img["filename"],
                        "arc_name": arc_name,
                        "prompt": img.get("prompt", ""),
                        "color1": img.get("color1", ""),
                        "color2": img.get("color2", ""),
                        "color3": img.get("color3", ""),
                        "favorite": bool(img.get("favorite")),
                        "file_hash": img.get("file_hash", ""),
                        "created_at": str(img.get("created_at", "")),
                        "tags": tags,
                    })
                    self.progress.emit(int((i + 1) / total * 100) if total else 100)
                zf.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
            self.finished.emit(self._output_path)
        except Exception as e:
            self.error.emit(str(e))


class _ZipImportWorker(QObject):
    progress = Signal(int)
    finished = Signal(int, int)
    error = Signal(str)

    def __init__(self, db: Database, zip_path: str, images_dir: str):
        super().__init__()
        self._db = db
        self._zip_path = zip_path
        self._images_dir = images_dir

    def run(self):
        try:
            imported, skipped = 0, 0
            with zipfile.ZipFile(self._zip_path, "r") as zf:
                raw = zf.read("metadata.json").decode("utf-8")
                data = json.loads(raw)
                total = len(data)
                for i, item in enumerate(data):
                    file_hash = item.get("file_hash", "")
                    if file_hash and self._db.find_by_hash(file_hash):
                        skipped += 1
                        self.progress.emit(int((i + 1) / total * 100) if total else 100)
                        continue
                    arc_name = item.get("arc_name", "")
                    if not arc_name or arc_name not in zf.namelist():
                        skipped += 1
                        self.progress.emit(int((i + 1) / total * 100) if total else 100)
                        continue
                    ext = os.path.splitext(arc_name)[1]
                    import uuid
                    dst = os.path.join(self._images_dir, f"{uuid.uuid4().hex}{ext}")
                    with zf.open(arc_name) as src, open(dst, "wb") as out:
                        shutil.copyfileobj(src, out)
                    colors = [item.get("color1"), item.get("color2"), item.get("color3")]
                    colors = [c for c in colors if c] or None
                    if not file_hash and os.path.exists(dst):
                        file_hash = Database.compute_file_hash(dst)
                    image_id = self._db.add_image(
                        filename=item.get("filename", os.path.basename(arc_name)),
                        stored_path=dst,
                        prompt=item.get("prompt", ""),
                        colors=colors,
                        file_hash=file_hash,
                    )
                    if item.get("favorite"):
                        self._db.update_image(image_id, favorite=1)
                    tags = item.get("tags", [])
                    if tags:
                        self._db.set_image_tags(image_id, tags)
                    imported += 1
                    self.progress.emit(int((i + 1) / total * 100) if total else 100)
            self.finished.emit(imported, skipped)
        except Exception as e:
            self.error.emit(str(e))


class BackupDialog(QDialog):
    data_changed = Signal()

    def __init__(self, db: Database, images_dir: str, palette: dict, parent=None):
        super().__init__(parent)
        self.db = db
        self.images_dir = images_dir
        self._pal = palette
        self._thread: QThread | None = None

        self.setWindowTitle("数据备份与恢复")
        self.setFixedSize(480, 380)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowCloseButtonHint
        )

        p = palette
        self.setStyleSheet(f"QDialog {{ background: {p['dialog_bg']}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        title = QLabel("数据备份与恢复")
        title.setStyleSheet(
            f"color: {p['text']}; font-size: 18px; font-weight: 700; background: transparent;"
        )
        layout.addWidget(title)

        desc = QLabel(
            "导出你的灵感库数据，包括图片、标签、Prompt 和颜色信息。\n"
            "也可以从之前的备份文件恢复数据。"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(
            f"color: {p['text_sec']}; font-size: 13px; background: transparent;"
        )
        layout.addWidget(desc)
        layout.addSpacing(4)

        btn_style = (
            f"QPushButton {{ background: {p['surface']}; color: {p['text']};"
            f"  border: 1px solid {p['border']}; border-radius: 8px;"
            f"  font-size: 13px; font-weight: 600; padding: 8px 0; }}"
            f"QPushButton:hover {{ background: {p['surface_hover']};"
            f"  border-color: {p['border_hover']}; }}"
            f"QPushButton:disabled {{ color: {p['text_dim']}; }}"
        )
        accent_btn_style = (
            f"QPushButton {{ background: {p['accent_grad']}; color: #fff;"
            f"  border: none; border-radius: 8px;"
            f"  font-size: 13px; font-weight: 600; padding: 8px 0; }}"
            f"QPushButton:hover {{ background: {p['accent_grad_h']}; }}"
            f"QPushButton:disabled {{ background: {p['surface']}; color: {p['text_dim']}; }}"
        )

        self._export_json_btn = QPushButton("导出为 JSON")
        self._export_json_btn.setFixedHeight(38)
        self._export_json_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._export_json_btn.setStyleSheet(btn_style)
        self._export_json_btn.clicked.connect(self._export_json)
        layout.addWidget(self._export_json_btn)

        self._export_csv_btn = QPushButton("导出为 CSV")
        self._export_csv_btn.setFixedHeight(38)
        self._export_csv_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._export_csv_btn.setStyleSheet(btn_style)
        self._export_csv_btn.clicked.connect(self._export_csv)
        layout.addWidget(self._export_csv_btn)

        self._export_zip_btn = QPushButton("打包导出（图片 + 元数据 ZIP）")
        self._export_zip_btn.setFixedHeight(38)
        self._export_zip_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._export_zip_btn.setStyleSheet(accent_btn_style)
        self._export_zip_btn.clicked.connect(self._export_zip)
        layout.addWidget(self._export_zip_btn)

        self._import_zip_btn = QPushButton("从备份恢复（ZIP）")
        self._import_zip_btn.setFixedHeight(38)
        self._import_zip_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._import_zip_btn.setStyleSheet(btn_style)
        self._import_zip_btn.clicked.connect(self._import_zip)
        layout.addWidget(self._import_zip_btn)

        self._progress = QProgressBar()
        self._progress.setFixedHeight(6)
        self._progress.setTextVisible(False)
        self._progress.setStyleSheet(
            f"QProgressBar {{ background: {p['progress_bg']}; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background: {p['accent']}; border-radius: 3px; }}"
        )
        self._progress.hide()
        layout.addWidget(self._progress)

        self._status = QLabel("")
        self._status.setStyleSheet(
            f"color: {p['text_dim']}; font-size: 12px; background: transparent;"
        )
        layout.addWidget(self._status)
        layout.addStretch()

    def _set_busy(self, busy: bool):
        self._export_json_btn.setEnabled(not busy)
        self._export_csv_btn.setEnabled(not busy)
        self._export_zip_btn.setEnabled(not busy)
        self._import_zip_btn.setEnabled(not busy)
        if busy:
            self._progress.setValue(0)
            self._progress.show()
        else:
            self._progress.hide()

    def _export_json(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 JSON", "inspira_backup.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            data = self.db.export_json()
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
            self._status.setText(f"JSON 已导出到：{path}")
        except Exception as e:
            QMessageBox.warning(self, "导出失败", str(e))

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 CSV", "inspira_backup.csv", "CSV (*.csv)"
        )
        if not path:
            return
        try:
            data = self.db.export_csv()
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(data)
            self._status.setText(f"CSV 已导出到：{path}")
        except Exception as e:
            QMessageBox.warning(self, "导出失败", str(e))

    def _export_zip(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "打包导出", "inspira_backup.zip", "ZIP (*.zip)"
        )
        if not path:
            return
        self._set_busy(True)
        self._status.setText("正在打包导出...")
        self._thread = QThread()
        worker = _ZipExportWorker(self.db, path)
        worker.moveToThread(self._thread)
        self._thread.started.connect(worker.run)
        worker.progress.connect(self._progress.setValue)
        worker.finished.connect(lambda p: self._on_zip_exported(p))
        worker.error.connect(lambda e: self._on_worker_error(e))
        self._thread.finished.connect(self._thread.deleteLater)
        self._worker = worker
        self._thread.start()

    def _on_zip_exported(self, path: str):
        self._thread.quit()
        self._thread = None
        self._set_busy(False)
        self._status.setText(f"ZIP 已导出到：{path}")

    def _import_zip(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择备份文件", "", "ZIP (*.zip)"
        )
        if not path:
            return
        self._set_busy(True)
        self._status.setText("正在恢复数据...")
        self._thread = QThread()
        worker = _ZipImportWorker(self.db, path, self.images_dir)
        worker.moveToThread(self._thread)
        self._thread.started.connect(worker.run)
        worker.progress.connect(self._progress.setValue)
        worker.finished.connect(lambda i, s: self._on_zip_imported(i, s))
        worker.error.connect(lambda e: self._on_worker_error(e))
        self._thread.finished.connect(self._thread.deleteLater)
        self._worker = worker
        self._thread.start()

    def _on_zip_imported(self, imported: int, skipped: int):
        self._thread.quit()
        self._thread = None
        self._set_busy(False)
        self._status.setText(f"恢复完成：导入 {imported} 张，跳过 {skipped} 张（重复或缺失）")
        if imported > 0:
            self.data_changed.emit()

    def _on_worker_error(self, msg: str):
        if self._thread:
            self._thread.quit()
            self._thread = None
        self._set_busy(False)
        self._status.setText("")
        QMessageBox.warning(self, "操作失败", msg)
