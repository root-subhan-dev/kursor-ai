"""Local SQLite persistent memory and custom multi-step voice macros for KursorAI."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "kursor_memory.db"


class MemoryMacroStore:
    """Thread-safe local SQLite store for user preferences/facts and voice macros."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS macros (
                    name TEXT PRIMARY KEY,
                    steps_json TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    # --- Memory API ---
    def remember(self, key: str, value: str) -> dict[str, Any]:
        k = key.strip()
        v = value.strip()
        if not k:
            return {"ok": False, "error": "Memory key cannot be empty."}
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memories (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (k, v, time.time()),
            )
            conn.commit()
        return {"ok": True, "key": k, "value": v}

    def recall(self, query: str = "") -> list[dict[str, str]]:
        q = query.strip().lower()
        with self._lock, self._connect() as conn:
            if not q:
                rows = conn.execute(
                    "SELECT key, value FROM memories ORDER BY updated_at DESC LIMIT 50"
                ).fetchall()
            else:
                like = f"%{q}%"
                rows = conn.execute(
                    "SELECT key, value FROM memories WHERE LOWER(key) LIKE ? OR LOWER(value) LIKE ? ORDER BY updated_at DESC LIMIT 50",
                    (like, like),
                ).fetchall()
        return [{"key": str(r["key"]), "value": str(r["value"])} for r in rows]

    def forget(self, key: str) -> bool:
        k = key.strip()
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE LOWER(key) = LOWER(?)", (k,))
            conn.commit()
            return cur.rowcount > 0

    def clear_memories(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories")
            conn.commit()
            return cur.rowcount

    # --- Macros API ---
    def save_macro(
        self,
        name: str,
        steps: list[dict[str, Any]],
        description: str = "",
    ) -> dict[str, Any]:
        clean_name = " ".join(name.strip().split())
        if not clean_name:
            return {"ok": False, "error": "Macro name cannot be empty."}
        if not isinstance(steps, list) or not steps:
            return {"ok": False, "error": "Macro requires a non-empty list of steps."}
        normalized: list[dict[str, Any]] = []
        for idx, step in enumerate(steps):
            if not isinstance(step, dict) or not step.get("tool"):
                return {
                    "ok": False,
                    "error": f"Step {idx + 1} must be an object containing a 'tool' name.",
                }
            normalized.append(
                {
                    "tool": str(step["tool"]).strip(),
                    "args": dict(step.get("args") or {}),
                }
            )
        payload = json.dumps(normalized, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO macros (name, steps_json, description, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    steps_json=excluded.steps_json,
                    description=excluded.description,
                    updated_at=excluded.updated_at
                """,
                (clean_name, payload, description.strip(), time.time()),
            )
            conn.commit()
        return {
            "ok": True,
            "name": clean_name,
            "step_count": len(normalized),
            "description": description.strip(),
        }

    def get_macro(self, name: str) -> dict[str, Any] | None:
        clean_name = " ".join(name.strip().split()).lower()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT name, steps_json, description FROM macros WHERE LOWER(name) = ?",
                (clean_name,),
            ).fetchone()
        if row is None:
            return None
        return {
            "name": str(row["name"]),
            "steps": json.loads(str(row["steps_json"])),
            "description": str(row["description"]),
        }

    def list_macros(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT name, steps_json, description FROM macros ORDER BY name ASC"
            ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                steps = json.loads(str(row["steps_json"]))
            except json.JSONDecodeError:
                steps = []
            out.append(
                {
                    "name": str(row["name"]),
                    "step_count": len(steps),
                    "description": str(row["description"]),
                }
            )
        return out

    def delete_macro(self, name: str) -> bool:
        clean_name = " ".join(name.strip().split()).lower()
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM macros WHERE LOWER(name) = ?", (clean_name,))
            conn.commit()
            return cur.rowcount > 0
