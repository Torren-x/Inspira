"""扫描 E:\\Inspira\\data\\images 文件夹，重建 app.db（仅 images 表，不含 prompt/tags）。

使用方法：
  1. 先关闭 Inspira 软件
  2. 把 E:\\Inspira\\data\\app.db 重命名备份成 app.db.empty.bak
  3. 运行: .venv/Scripts/python.exe rebuild_db.py
  4. 启动 Inspira，应该能看到所有图片
"""
import os
import sys

# 确保能导入项目模块
sys.path.insert(0, os.path.dirname(__file__))

from app.database import Database
from app.color_extractor import extract_top_colors

INSPIRA_DIR = r"E:\Inspira"
IMAGES_DIR = os.path.join(INSPIRA_DIR, "data", "images")
DB_PATH = os.path.join(INSPIRA_DIR, "data", "app.db")


def main():
    if not os.path.isdir(IMAGES_DIR):
        print(f"图片目录不存在: {IMAGES_DIR}")
        return

    files = sorted(
        f for f in os.listdir(IMAGES_DIR)
        if os.path.isfile(os.path.join(IMAGES_DIR, f))
        and f.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"))
    )
    print(f"发现 {len(files)} 张图片，开始重建数据库...")

    db = Database(DB_PATH)
    db.init_tables()

    # 跳过已存在的（按 stored_path）
    existing = {
        row["stored_path"]
        for row in db.conn.execute("SELECT stored_path FROM images").fetchall()
    }

    added = 0
    skipped = 0
    failed = 0
    for i, name in enumerate(files, 1):
        stored = os.path.join(IMAGES_DIR, name)
        if stored in existing:
            skipped += 1
            continue
        try:
            file_hash = Database.compute_file_hash(stored)
            if db.find_by_hash(file_hash):
                skipped += 1
                continue
            colors = extract_top_colors(stored) or None
            db.add_image(
                filename=name,
                stored_path=stored,
                prompt="",
                colors=colors,
                file_hash=file_hash,
            )
            added += 1
        except Exception as e:
            print(f"  失败 [{name}]: {e}")
            failed += 1
        if i % 50 == 0:
            print(f"  进度 {i}/{len(files)}  新增 {added}  跳过 {skipped}  失败 {failed}")

    db.close()
    print(f"\n完成。新增 {added}  跳过 {skipped}  失败 {failed}")


if __name__ == "__main__":
    main()
