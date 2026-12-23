"""Portable SQLite + local semantic vector memory store for HAL 9000.

Stored inside HAL_ROOT/data/hal_memory.db so the user's profile, memories,
conversation summaries, timers, and local face template travel cleanly with
the portable folder. Also powers the interactive MEM console screen.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_local_embedding(text: str, dim: int = 256) -> list[float]:
    """Deterministic, zero-dependency portable local semantic embedding.

    Combines word unigrams, bigrams, and character trigrams via signed feature
    hashing into an L2-normalized vector. Fast on CPU, requires zero downloads,
    and travels seamlessly across machines.
    """
    vec = np.zeros(dim, dtype=np.float32)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower()).strip()
    if not cleaned:
        return vec.tolist()

    tokens = [t for t in cleaned.split() if len(t) > 1]
    features: list[tuple[str, float]] = []

    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                features.append((f"c:{tok[i:i+3]}", 0.5))

    for i in range(len(tokens) - 1):
        features.append((f"b:{tokens[i]}_{tokens[i+1]}", 1.5))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest[:4], "little")
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        idx = h % dim
        vec[idx] += sign * weight

    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return [round(float(x), 5) for x in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom < 1e-8:
        return 0.0
    return float(np.dot(va, vb) / denom)


@dataclass
class MemoryRecord:
    id: str
    category: str
    content: str
    importance: float
    tags: list[str]
    created_at: str
    updated_at: str
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "content": self.content,
            "importance": self.importance,
            "tags": self.tags,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "score": round(self.score, 4),
        }


class MemoryStore:
    def __init__(self, db_path: Path, embedding_dim: int = 256, default_user_name: str = "Operator") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.embedding_dim = embedding_dim
        self._lock = threading.RLock()
        self._init_schema(default_user_name)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self, default_user_name: str) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS profile (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL DEFAULT 'fact',
                    content TEXT NOT NULL,
                    importance REAL NOT NULL DEFAULT 0.6,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    embedding_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL DEFAULT 'CHAT-PRIMARY',
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'standard',
                    degraded INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS face_templates (
                    user_name TEXT PRIMARY KEY,
                    template_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS timers (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'timer',
                    trigger_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL
                );
                """
            )
            now = _utc_now()
            # Non-destructive migration for existing hal_memory.db databases
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(conversations)").fetchall()}
            if "session_id" not in cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN session_id TEXT NOT NULL DEFAULT 'CHAT-PRIMARY'")

            # Ensure at least one saved session exists and preserves any prior messages
            existing_sessions = conn.execute("SELECT COUNT(*) FROM chat_sessions").fetchone()[0]
            if existing_sessions == 0:
                conn.execute(
                    "INSERT INTO chat_sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    ("CHAT-PRIMARY", "Primary Mission Log", now, now),
                )

            conn.execute(
                "INSERT OR IGNORE INTO profile(key, value, updated_at) VALUES (?, ?, ?)",
                ("user_name", default_user_name, now),
            )
            conn.execute(
                "INSERT OR IGNORE INTO profile(key, value, updated_at) VALUES (?, ?, ?)",
                ("active_session_id", "CHAT-PRIMARY", now),
            )
            conn.commit()

    # --- Profile ---

    def get_profile(self) -> dict[str, str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM profile").fetchall()
            return {r["key"]: r["value"] for r in rows}

    def set_profile_value(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO profile(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, value, _utc_now()),
            )
            conn.commit()

    # --- Memories CRUD + Semantic Recall ---

    def add_memory(
        self,
        content: str,
        category: str = "fact",
        importance: float = 0.6,
        tags: list[str] | None = None,
    ) -> MemoryRecord:
        mem_id = f"MEM-{uuid.uuid4().hex[:8].upper()}"
        now = _utc_now()
        tags_list = tags or []
        emb = compute_local_embedding(content, self.embedding_dim)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memories(id, category, content, importance, tags_json, embedding_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mem_id,
                    category,
                    content.strip(),
                    float(max(0.0, min(1.0, importance))),
                    json.dumps(tags_list),
                    json.dumps(emb),
                    now,
                    now,
                ),
            )
            conn.commit()
        return MemoryRecord(
            id=mem_id,
            category=category,
            content=content.strip(),
            importance=float(importance),
            tags=tags_list,
            created_at=now,
            updated_at=now,
        )

    def update_memory(
        self,
        mem_id: str,
        content: str | None = None,
        category: str | None = None,
        importance: float | None = None,
        tags: list[str] | None = None,
    ) -> MemoryRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,)).fetchone()
            if not row:
                return None
            new_content = content.strip() if content is not None else row["content"]
            new_cat = category if category is not None else row["category"]
            new_imp = float(importance) if importance is not None else float(row["importance"])
            new_tags = tags if tags is not None else json.loads(row["tags_json"])
            new_emb = compute_local_embedding(new_content, self.embedding_dim)
            now = _utc_now()
            conn.execute(
                """
                UPDATE memories
                SET category = ?, content = ?, importance = ?, tags_json = ?, embedding_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_cat, new_content, new_imp, json.dumps(new_tags), json.dumps(new_emb), now, mem_id),
            )
            conn.commit()
            return MemoryRecord(
                id=mem_id,
                category=new_cat,
                content=new_content,
                importance=new_imp,
                tags=new_tags,
                created_at=row["created_at"],
                updated_at=now,
            )

    def delete_memory(self, mem_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (mem_id,))
            conn.commit()
            return cur.rowcount > 0

    def list_memories(self, category: str | None = None, limit: int = 200) -> list[MemoryRecord]:
        with self._lock, self._connect() as conn:
            if category:
                rows = conn.execute(
                    "SELECT * FROM memories WHERE category = ? ORDER BY updated_at DESC LIMIT ?",
                    (category, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                MemoryRecord(
                    id=r["id"],
                    category=r["category"],
                    content=r["content"],
                    importance=float(r["importance"]),
                    tags=json.loads(r["tags_json"]),
                    created_at=r["created_at"],
                    updated_at=r["updated_at"],
                )
                for r in rows
            ]

    def count_memories(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM memories").fetchone()
            return int(row["c"]) if row else 0

    def search_memories(self, query: str, limit: int = 6, min_score: float = 0.08) -> list[MemoryRecord]:
        q_emb = compute_local_embedding(query, self.embedding_dim)
        q_lower = query.lower().strip()
        q_words = set(re.findall(r"[a-z0-9]{3,}", q_lower))

        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM memories").fetchall()

        scored: list[MemoryRecord] = []
        for r in rows:
            emb = json.loads(r["embedding_json"])
            sim = _cosine(q_emb, emb)
            content_lower = r["content"].lower()
            # Lexical boost for exact mentions so proper nouns always hit cleanly.
            lex = 0.0
            if q_lower and q_lower in content_lower:
                lex += 0.35
            elif q_words:
                hits = sum(1 for w in q_words if w in content_lower)
                lex += 0.25 * (hits / max(1, len(q_words)))
            imp_boost = 0.1 * float(r["importance"])
            total = sim + lex + imp_boost
            if total >= min_score or not q_lower:
                scored.append(
                    MemoryRecord(
                        id=r["id"],
                        category=r["category"],
                        content=r["content"],
                        importance=float(r["importance"]),
                        tags=json.loads(r["tags_json"]),
                        created_at=r["created_at"],
                        updated_at=r["updated_at"],
                        score=total,
                    )
                )
        scored.sort(key=lambda m: m.score, reverse=True)
        return scored[:limit]

    # --- Multi-Chat Sessions & Conversation History ---

    def create_session(self, title: str = "New Chat") -> dict[str, Any]:
        sid = f"CHAT-{uuid.uuid4().hex[:8].upper()}"
        now = _utc_now()
        clean_title = (title or "New Chat").strip()[:80] or "New Chat"
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO chat_sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (sid, clean_title, now, now),
            )
            conn.commit()
        return {
            "id": sid,
            "title": clean_title,
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
            "preview": "",
        }

    def list_sessions(self, limit: int = 60) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.id, s.title, s.created_at, s.updated_at,
                       (SELECT COUNT(*) FROM conversations c WHERE c.session_id = s.id) AS message_count,
                       (SELECT c.content FROM conversations c WHERE c.session_id = s.id ORDER BY c.created_at DESC LIMIT 1) AS preview
                FROM chat_sessions s
                ORDER BY s.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            prev = str(r["preview"] or "").strip()
            out.append(
                {
                    "id": r["id"],
                    "title": r["title"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "message_count": int(r["message_count"] or 0),
                    "preview": (prev[:70] + "...") if len(prev) > 70 else prev,
                }
            )
        return out

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
            return dict(r) if r else None

    def rename_session(self, session_id: str, title: str) -> dict[str, Any] | None:
        clean = title.strip()[:80]
        if not clean:
            return None
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
                (clean, now, session_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            r = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
            return dict(r) if r else None

    def delete_session(self, session_id: str) -> bool:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))
            cur = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
            remaining = conn.execute("SELECT COUNT(*) FROM chat_sessions").fetchone()[0]
            if remaining == 0:
                now = _utc_now()
                conn.execute(
                    "INSERT INTO chat_sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    ("CHAT-PRIMARY", "New Chat", now, now),
                )
            conn.commit()
            return cur.rowcount > 0

    def get_or_init_active_session_id(self) -> str:
        prof = self.get_profile()
        saved = prof.get("active_session_id")
        if saved and self.get_session(saved):
            return saved
        sessions = self.list_sessions(limit=1)
        if sessions:
            sid = sessions[0]["id"]
            self.set_profile_value("active_session_id", sid)
            return sid
        created = self.create_session("Primary Mission Log")
        self.set_profile_value("active_session_id", created["id"])
        return created["id"]

    def log_message(
        self,
        role: str,
        content: str,
        mode: str = "standard",
        degraded: bool = False,
        session_id: str | None = None,
    ) -> str:
        msg_id = uuid.uuid4().hex[:12]
        sid = session_id or self.get_or_init_active_session_id()
        now = _utc_now()
        with self._lock, self._connect() as conn:
            # Ensure session row exists
            sess = conn.execute("SELECT title FROM chat_sessions WHERE id = ?", (sid,)).fetchone()
            if not sess:
                conn.execute(
                    "INSERT INTO chat_sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (sid, "New Chat", now, now),
                )
                cur_title = "New Chat"
            else:
                cur_title = str(sess["title"])

            conn.execute(
                "INSERT INTO conversations(id, session_id, role, content, mode, degraded, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (msg_id, sid, role, content, mode, 1 if degraded else 0, now),
            )

            # Auto-title "New Chat" from the first user message
            new_title = cur_title
            if role == "user" and cur_title in ("New Chat", "Primary Mission Log"):
                snippet = " ".join(content.strip().split())
                if snippet:
                    new_title = (snippet[:44] + "…") if len(snippet) > 44 else snippet

            conn.execute(
                "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
                (new_title, now, sid),
            )
            conn.commit()
        return msg_id

    def recent_messages(self, limit: int = 50, session_id: str | None = None) -> list[dict[str, Any]]:
        sid = session_id or self.get_or_init_active_session_id()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, mode, degraded, created_at
                FROM conversations
                WHERE session_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (sid, limit),
            ).fetchall()
        items = [dict(r) for r in reversed(rows)]
        for item in items:
            item["degraded"] = bool(item["degraded"])
        return items

    # --- Face Templates (Privacy-first: compact numeric vector only, never raw frames) ---

    def save_face_template(self, user_name: str, vector: list[float]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO face_templates(user_name, template_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(user_name) DO UPDATE SET template_json=excluded.template_json, updated_at=excluded.updated_at
                """,
                (user_name, json.dumps(vector), _utc_now()),
            )
            conn.commit()

    def get_face_templates(self) -> dict[str, list[float]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT user_name, template_json FROM face_templates").fetchall()
            return {r["user_name"]: json.loads(r["template_json"]) for r in rows}

    def delete_face_template(self, user_name: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM face_templates WHERE user_name = ?", (user_name,))
            conn.commit()
            return cur.rowcount > 0

    # --- Persistent Timers & Reminders ---

    def save_timer(self, timer_id: str, label: str, kind: str, trigger_at: str, status: str = "active") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO timers(id, label, kind, trigger_at, status, created_at) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET label=excluded.label, trigger_at=excluded.trigger_at, status=excluded.status
                """,
                (timer_id, label, kind, trigger_at, status, _utc_now()),
            )
            conn.commit()

    def list_timers(self, status: str | None = "active") -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM timers WHERE status = ? ORDER BY trigger_at ASC", (status,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM timers ORDER BY trigger_at ASC").fetchall()
            return [dict(r) for r in rows]

    def update_timer_status(self, timer_id: str, status: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("UPDATE timers SET status = ? WHERE id = ?", (status, timer_id))
            conn.commit()
            return cur.rowcount > 0

    def stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            mem_count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            conv_count = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            face_count = conn.execute("SELECT COUNT(*) FROM face_templates").fetchone()[0]
            timer_count = conn.execute("SELECT COUNT(*) FROM timers WHERE status = 'active'").fetchone()[0]
        size_kb = round(self.db_path.stat().st_size / 1024, 1) if self.db_path.exists() else 0.0
        return {
            "memories": int(mem_count),
            "conversations": int(conv_count),
            "face_templates": int(face_count),
            "active_timers": int(timer_count),
            "db_size_kb": size_kb,
            "db_path": str(self.db_path),
        }
