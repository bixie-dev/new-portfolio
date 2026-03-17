from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

import aiosqlite

OrderStatus = Literal["NEW", "PREVIEWED", "ORDERED", "CANCELLED", "FAILED"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class OrderRow:
    id: int
    guild_id: int
    channel_id: int
    created_by_id: int
    created_at: str
    status: OrderStatus
    group_link: str | None
    notes: str | None
    preview: dict[str, Any] | None
    updated_at: str


class Database:
    def __init__(self, sqlite_path: str) -> None:
        self.sqlite_path = sqlite_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.sqlite_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._conn.commit()
        await self._migrate()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected")
        return self._conn

    async def _migrate(self) -> None:
        await self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              guild_id INTEGER NOT NULL,
              channel_id INTEGER NOT NULL,
              created_by_id INTEGER NOT NULL,
              created_at TEXT NOT NULL,
              status TEXT NOT NULL,
              group_link TEXT,
              notes TEXT,
              preview_json TEXT,
              updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_orders_guild_status_created
              ON orders(guild_id, status, created_at DESC);

            CREATE TABLE IF NOT EXISTS order_artifacts (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
              created_by_id INTEGER NOT NULL,
              created_at TEXT NOT NULL,
              kind TEXT NOT NULL, -- 'ATTACHMENT' | 'TEXT'
              attachment_url TEXT,
              filename TEXT,
              content_text TEXT,
              notes TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_artifacts_order_created
              ON order_artifacts(order_id, created_at DESC);
            """
        )
        await self.conn.commit()

    async def create_order(
        self,
        *,
        guild_id: int,
        channel_id: int,
        created_by_id: int,
        group_link: str | None,
        notes: str | None,
    ) -> int:
        created_at = _now_iso()
        cur = await self.conn.execute(
            """
            INSERT INTO orders (
              guild_id, channel_id, created_by_id, created_at,
              status, group_link, notes, preview_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                channel_id,
                created_by_id,
                created_at,
                "NEW",
                group_link,
                notes,
                None,
                created_at,
            ),
        )
        await self.conn.commit()
        return int(cur.lastrowid)

    async def get_order(self, order_id: int) -> OrderRow | None:
        cur = await self.conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = await cur.fetchone()
        if row is None:
            return None
        preview = json.loads(row["preview_json"]) if row["preview_json"] else None
        return OrderRow(
            id=int(row["id"]),
            guild_id=int(row["guild_id"]),
            channel_id=int(row["channel_id"]),
            created_by_id=int(row["created_by_id"]),
            created_at=str(row["created_at"]),
            status=row["status"],
            group_link=row["group_link"],
            notes=row["notes"],
            preview=preview,
            updated_at=str(row["updated_at"]),
        )

    async def list_orders(
        self, *, guild_id: int, status: OrderStatus | None, limit: int
    ) -> list[OrderRow]:
        if status is None:
            cur = await self.conn.execute(
                """
                SELECT * FROM orders
                WHERE guild_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (guild_id, limit),
            )
        else:
            cur = await self.conn.execute(
                """
                SELECT * FROM orders
                WHERE guild_id = ? AND status = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (guild_id, status, limit),
            )
        rows = await cur.fetchall()
        out: list[OrderRow] = []
        for r in rows:
            preview = json.loads(r["preview_json"]) if r["preview_json"] else None
            out.append(
                OrderRow(
                    id=int(r["id"]),
                    guild_id=int(r["guild_id"]),
                    channel_id=int(r["channel_id"]),
                    created_by_id=int(r["created_by_id"]),
                    created_at=str(r["created_at"]),
                    status=r["status"],
                    group_link=r["group_link"],
                    notes=r["notes"],
                    preview=preview,
                    updated_at=str(r["updated_at"]),
                )
            )
        return out

    async def set_status(self, order_id: int, status: OrderStatus) -> None:
        updated_at = _now_iso()
        await self.conn.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
            (status, updated_at, order_id),
        )
        await self.conn.commit()

    async def set_preview(self, order_id: int, preview: dict[str, Any]) -> None:
        updated_at = _now_iso()
        await self.conn.execute(
            "UPDATE orders SET preview_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(preview, ensure_ascii=False), updated_at, order_id),
        )
        await self.conn.commit()

    async def add_text_artifact(
        self,
        *,
        order_id: int,
        created_by_id: int,
        text: str,
        notes: str | None,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO order_artifacts (
              order_id, created_by_id, created_at, kind,
              attachment_url, filename, content_text, notes
            ) VALUES (?, ?, ?, 'TEXT', NULL, NULL, ?, ?)
            """,
            (order_id, created_by_id, _now_iso(), text, notes),
        )
        await self.conn.commit()

    async def add_attachment_artifact(
        self,
        *,
        order_id: int,
        created_by_id: int,
        attachment_url: str,
        filename: str | None,
        notes: str | None,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO order_artifacts (
              order_id, created_by_id, created_at, kind,
              attachment_url, filename, content_text, notes
            ) VALUES (?, ?, ?, 'ATTACHMENT', ?, ?, NULL, ?)
            """,
            (order_id, created_by_id, _now_iso(), attachment_url, filename, notes),
        )
        await self.conn.commit()

