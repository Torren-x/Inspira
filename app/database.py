import sqlite3
import hashlib
import os
import json
import csv
import io
from typing import Optional

COLOR_DISTANCE_THRESHOLD = 120


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _color_distance(c1: str, c2: str) -> float:
    """Compute perceptual colour distance using the redmean formula."""
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    rmean = (r1 + r2) / 2
    dr, dg, db = r1 - r2, g1 - g2, b1 - b2
    return ((2 + rmean / 256) * dr * dr
            + 4 * dg * dg
            + (2 + (255 - rmean) / 256) * db * db) ** 0.5


def _image_matches_color(row: dict, target: str, threshold: float) -> bool:
    for key in ("color1", "color2", "color3"):
        c = row.get(key)
        if c and len(c.lstrip("#")) == 6:
            if _color_distance(target, c) <= threshold:
                return True
    return False


class Database:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
        return self._conn

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def init_tables(self):
        cur = self.conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS images (
                id          INTEGER   PRIMARY KEY AUTOINCREMENT,
                filename    TEXT      NOT NULL,
                stored_path TEXT      NOT NULL,
                prompt      TEXT      DEFAULT '',
                color1      TEXT,
                color2      TEXT,
                color3      TEXT,
                created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS tags (
                id   INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT    NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS image_tags (
                image_id INTEGER NOT NULL,
                tag_id   INTEGER NOT NULL,
                PRIMARY KEY (image_id, tag_id),
                FOREIGN KEY (image_id) REFERENCES images(id) ON DELETE CASCADE,
                FOREIGN KEY (tag_id)   REFERENCES tags(id)   ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_images_created_at
                ON images(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_image_tags_image_id
                ON image_tags(image_id);
            CREATE INDEX IF NOT EXISTS idx_image_tags_tag_id
                ON image_tags(tag_id);
        """)
        self._migrate()
        self.conn.commit()

    def _migrate(self):
        cols = {
            r[1] for r in self.conn.execute("PRAGMA table_info(images)").fetchall()
        }
        if "favorite" not in cols:
            self.conn.execute(
                "ALTER TABLE images ADD COLUMN favorite INTEGER DEFAULT 0"
            )
        if "file_hash" not in cols:
            self.conn.execute(
                "ALTER TABLE images ADD COLUMN file_hash TEXT DEFAULT ''"
            )

    # ── Settings ──────────────────────────────────────────

    def get_setting(self, key: str) -> Optional[str]:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def set_setting(self, key: str, value: str):
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    # ── Images ────────────────────────────────────────────

    def add_image(
        self,
        filename: str,
        stored_path: str,
        prompt: str = "",
        colors: Optional[list[str]] = None,
        file_hash: str = "",
    ) -> int:
        c1, c2, c3 = (colors + [None, None, None])[:3] if colors else (None, None, None)
        cur = self.conn.execute(
            "INSERT INTO images (filename, stored_path, prompt, color1, color2, color3, file_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (filename, stored_path, prompt, c1, c2, c3, file_hash),
        )
        self.conn.commit()
        return cur.lastrowid

    def toggle_favorite(self, image_id: int) -> bool:
        """Toggle favorite status. Returns the new state."""
        row = self.conn.execute(
            "SELECT favorite FROM images WHERE id = ?", (image_id,)
        ).fetchone()
        if not row:
            return False
        new_val = 0 if row["favorite"] else 1
        self.conn.execute(
            "UPDATE images SET favorite = ? WHERE id = ?", (new_val, image_id)
        )
        self.conn.commit()
        return bool(new_val)

    def update_image(self, image_id: int, **kwargs):
        allowed = {"prompt", "color1", "color2", "color3", "filename", "favorite", "file_hash"}
        parts, values = [], []
        for k, v in kwargs.items():
            if k in allowed:
                parts.append(f"{k} = ?")
                values.append(v)
        if not parts:
            return
        values.append(image_id)
        self.conn.execute(
            f"UPDATE images SET {', '.join(parts)} WHERE id = ?", values
        )
        self.conn.commit()

    def delete_image(self, image_id: int):
        self.conn.execute("DELETE FROM images WHERE id = ?", (image_id,))
        self.conn.commit()

    def delete_images(self, ids: list[int]):
        """Delete multiple images in a single transaction."""
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        self.conn.execute(
            f"DELETE FROM images WHERE id IN ({placeholders})", list(ids)
        )
        self.conn.commit()

    def get_image(self, image_id: int) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT i.*, GROUP_CONCAT(DISTINCT t.name) AS tag_names "
            "FROM images i "
            "LEFT JOIN image_tags it ON i.id = it.image_id "
            "LEFT JOIN tags t ON it.tag_id = t.id "
            "WHERE i.id = ? "
            "GROUP BY i.id",
            (image_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_all_images(self) -> list[dict]:
        return self.search_images()

    # ── Tags ──────────────────────────────────────────────

    def add_tag(self, name: str) -> int:
        name = name.strip()
        self.conn.execute(
            "INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,)
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id FROM tags WHERE name = ?", (name,)
        ).fetchone()
        return row["id"]

    def get_all_tags(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, name FROM tags ORDER BY name"
        ).fetchall()
        return [dict(r) for r in rows]

    def get_used_tags(self) -> list[dict]:
        """Return tags that are actually assigned to at least one image."""
        rows = self.conn.execute(
            "SELECT DISTINCT t.id, t.name FROM tags t "
            "JOIN image_tags it ON t.id = it.tag_id "
            "ORDER BY t.name"
        ).fetchall()
        return [dict(r) for r in rows]

    def set_image_tags(self, image_id: int, tag_names: list[str]):
        cleaned = [n.strip() for n in tag_names if n.strip()]
        self.conn.execute(
            "DELETE FROM image_tags WHERE image_id = ?", (image_id,)
        )
        if not cleaned:
            self.conn.commit()
            return
        for name in cleaned:
            self.conn.execute(
                "INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,)
            )
        placeholders = ",".join("?" for _ in cleaned)
        rows = self.conn.execute(
            f"SELECT id, name FROM tags WHERE name IN ({placeholders})",
            cleaned,
        ).fetchall()
        tag_map = {r["name"]: r["id"] for r in rows}
        self.conn.executemany(
            "INSERT OR IGNORE INTO image_tags (image_id, tag_id) VALUES (?, ?)",
            [(image_id, tag_map[n]) for n in cleaned if n in tag_map],
        )
        self.conn.commit()

    def get_image_tags(self, image_id: int) -> list[str]:
        rows = self.conn.execute(
            "SELECT t.name FROM tags t "
            "JOIN image_tags it ON t.id = it.tag_id "
            "WHERE it.image_id = ? ORDER BY t.name",
            (image_id,),
        ).fetchall()
        return [r["name"] for r in rows]

    SORT_OPTIONS = [
        ("time_desc", "上传时间 ↓"),
        ("time_asc", "上传时间 ↑"),
        ("name_asc", "文件名 A→Z"),
        ("name_desc", "文件名 Z→A"),
        ("tags_desc", "标签数量 ↓"),
        ("tags_asc", "标签数量 ↑"),
    ]

    def search_images(
        self,
        keyword: str = "",
        tag: str = "",
        color: str = "",
        favorite_only: bool = False,
        color_threshold: float = COLOR_DISTANCE_THRESHOLD,
        sort_key: str = "time_desc",
    ) -> list[dict]:
        query = (
            "SELECT i.*, GROUP_CONCAT(DISTINCT t.name) AS tag_names,"
            " COUNT(DISTINCT it.tag_id) AS tag_count "
            "FROM images i "
            "LEFT JOIN image_tags it ON i.id = it.image_id "
            "LEFT JOIN tags t ON it.tag_id = t.id "
            "WHERE 1=1"
        )
        params: list = []
        if keyword:
            query += (
                " AND (i.prompt LIKE ? OR i.filename LIKE ?"
                " OR i.id IN ("
                "   SELECT it3.image_id FROM image_tags it3"
                "   JOIN tags t3 ON it3.tag_id = t3.id"
                "   WHERE t3.name LIKE ?))"
            )
            like = f"%{keyword}%"
            params.extend([like, like, like])
        if tag:
            query += (
                " AND i.id IN ("
                "SELECT it2.image_id FROM image_tags it2 "
                "JOIN tags t2 ON it2.tag_id = t2.id WHERE t2.name = ?)"
            )
            params.append(tag)
        if favorite_only:
            query += " AND i.favorite = 1"
        if color:
            query += (
                " AND (i.color1 IS NOT NULL"
                " OR i.color2 IS NOT NULL"
                " OR i.color3 IS NOT NULL)"
            )
        query += " GROUP BY i.id"

        order_map = {
            "time_desc": " ORDER BY i.created_at DESC",
            "time_asc": " ORDER BY i.created_at ASC",
            "name_asc": " ORDER BY i.filename ASC",
            "name_desc": " ORDER BY i.filename DESC",
            "tags_desc": " ORDER BY tag_count DESC, i.created_at DESC",
            "tags_asc": " ORDER BY tag_count ASC, i.created_at DESC",
        }
        query += order_map.get(sort_key, " ORDER BY i.created_at DESC")

        rows = self.conn.execute(query, params).fetchall()
        results = [dict(r) for r in rows]

        if color:
            results = [
                r for r in results
                if _image_matches_color(r, color, color_threshold)
            ]
        return results

    def cleanup_unused_tags(self):
        """Delete tags that have no images assigned."""
        self.conn.execute(
            "DELETE FROM tags WHERE id NOT IN "
            "(SELECT DISTINCT tag_id FROM image_tags)"
        )
        self.conn.commit()

    def delete_tag(self, name: str) -> int:
        """Delete a tag by name. Cascades to image_tags. Returns rows deleted."""
        name = name.strip()
        if not name:
            return 0
        cur = self.conn.execute("DELETE FROM tags WHERE name = ?", (name,))
        self.conn.commit()
        return cur.rowcount

    def rename_tag(self, old_name: str, new_name: str) -> str:
        """Rename a tag. If new_name already exists, merge the old tag into it
        (images keep the existing tag, the old tag is removed).

        Returns one of: "ok", "merged", "noop", "not_found", "invalid".
        """
        old_name = old_name.strip()
        new_name = new_name.strip()
        if not old_name or not new_name:
            return "invalid"
        if old_name == new_name:
            return "noop"

        old_row = self.conn.execute(
            "SELECT id FROM tags WHERE name = ?", (old_name,)
        ).fetchone()
        if not old_row:
            return "not_found"
        old_id = old_row["id"]

        existing = self.conn.execute(
            "SELECT id FROM tags WHERE name = ?", (new_name,)
        ).fetchone()
        if existing:
            # Merge: move image links to the existing tag, skipping rows that
            # would collide (image already has the target tag), then drop old.
            new_id = existing["id"]
            self.conn.execute(
                "UPDATE OR IGNORE image_tags SET tag_id = ? WHERE tag_id = ?",
                (new_id, old_id),
            )
            self.conn.execute("DELETE FROM image_tags WHERE tag_id = ?", (old_id,))
            self.conn.execute("DELETE FROM tags WHERE id = ?", (old_id,))
            self.conn.commit()
            return "merged"

        self.conn.execute(
            "UPDATE tags SET name = ? WHERE id = ?", (new_name, old_id)
        )
        self.conn.commit()
        return "ok"

    # ── File hash / duplicate detection ────────────────

    @staticmethod
    def compute_file_hash(filepath: str) -> str:
        h = hashlib.md5()
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()

    def find_by_hash(self, file_hash: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM images WHERE file_hash = ? LIMIT 1", (file_hash,)
        ).fetchone()
        return dict(row) if row else None

    def backfill_hashes(self):
        """Fill in file_hash for old records that have none."""
        rows = self.conn.execute(
            "SELECT id, stored_path FROM images WHERE file_hash = '' OR file_hash IS NULL"
        ).fetchall()
        for r in rows:
            path = r["stored_path"]
            if os.path.exists(path):
                h = self.compute_file_hash(path)
                self.conn.execute(
                    "UPDATE images SET file_hash = ? WHERE id = ?", (h, r["id"])
                )
        self.conn.commit()

    # ── Export / Import ────────────────────────────────

    def export_json(self) -> str:
        images = self.search_images()
        result = []
        for img in images:
            tags = self.get_image_tags(img["id"])
            result.append({
                "id": img["id"],
                "filename": img["filename"],
                "stored_path": img["stored_path"],
                "prompt": img.get("prompt", ""),
                "color1": img.get("color1", ""),
                "color2": img.get("color2", ""),
                "color3": img.get("color3", ""),
                "favorite": bool(img.get("favorite")),
                "file_hash": img.get("file_hash", ""),
                "created_at": str(img.get("created_at", "")),
                "tags": tags,
            })
        return json.dumps(result, ensure_ascii=False, indent=2)

    def export_csv(self) -> str:
        images = self.search_images()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "id", "filename", "stored_path", "prompt",
            "color1", "color2", "color3", "favorite",
            "file_hash", "created_at", "tags",
        ])
        for img in images:
            tags = self.get_image_tags(img["id"])
            writer.writerow([
                img["id"], img["filename"], img["stored_path"],
                img.get("prompt", ""), img.get("color1", ""),
                img.get("color2", ""), img.get("color3", ""),
                int(bool(img.get("favorite"))),
                img.get("file_hash", ""), str(img.get("created_at", "")),
                ",".join(tags),
            ])
        return output.getvalue()

    def import_from_json(self, json_str: str, images_dir: str) -> tuple[int, int]:
        """Import images from JSON. Returns (imported, skipped)."""
        data = json.loads(json_str)
        imported, skipped = 0, 0
        for item in data:
            file_hash = item.get("file_hash", "")
            if file_hash and self.find_by_hash(file_hash):
                skipped += 1
                continue
            stored = item.get("stored_path", "")
            if not stored or not os.path.exists(stored):
                skipped += 1
                continue
            colors = [item.get("color1"), item.get("color2"), item.get("color3")]
            colors = [c for c in colors if c] or None
            image_id = self.add_image(
                filename=item.get("filename", ""),
                stored_path=stored,
                prompt=item.get("prompt", ""),
                colors=colors,
                file_hash=file_hash,
            )
            if item.get("favorite"):
                self.update_image(image_id, favorite=1)
            tags = item.get("tags", [])
            if tags:
                self.set_image_tags(image_id, tags)
            imported += 1
        return imported, skipped
