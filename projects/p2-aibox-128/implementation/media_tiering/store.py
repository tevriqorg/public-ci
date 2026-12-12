from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import IngestSessionRecord, MediaAsset, RetrievalTask, StoragePolicy


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class MediaTieringStore:
    """Durable SQLite catalog, IngestSession ledger, retrieval queue, and policy store."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=FULL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS media_assets (
                    asset_id TEXT PRIMARY KEY,
                    content_sha256 TEXT NOT NULL UNIQUE,
                    filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    device_source TEXT NOT NULL,
                    imported_by_host TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT '',
                    staging_path TEXT,
                    archive_path TEXT,
                    retrieved_cache_path TEXT,
                    server_tier TEXT NOT NULL,
                    archive_verified INTEGER NOT NULL DEFAULT 0,
                    backup_verified INTEGER NOT NULL DEFAULT 0,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    ocr_text TEXT NOT NULL DEFAULT '',
                    ai_summary TEXT NOT NULL DEFAULT '',
                    timecodes_json TEXT NOT NULL DEFAULT '[]',
                    graphiti_event TEXT NOT NULL DEFAULT '',
                    albums_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ingest_sessions (
                    ingest_id TEXT PRIMARY KEY,
                    content_sha256 TEXT NOT NULL,
                    expected_size_bytes INTEGER NOT NULL,
                    received_bytes INTEGER NOT NULL DEFAULT 0,
                    part_path TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    device_source TEXT NOT NULL,
                    imported_by_host TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    asset_id TEXT,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ingest_sha_status
                    ON ingest_sessions(content_sha256, status);

                CREATE TABLE IF NOT EXISTS retrieval_queue (
                    task_id TEXT PRIMARY KEY,
                    asset_id TEXT NOT NULL,
                    requested_by TEXT NOT NULL,
                    status TEXT NOT NULL,
                    cached_path TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(asset_id) REFERENCES media_assets(asset_id)
                );

                CREATE TABLE IF NOT EXISTS storage_policy (
                    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
                    retention_days INTEGER NOT NULL,
                    warn_watermark_pct REAL NOT NULL,
                    pause_watermark_pct REAL NOT NULL,
                    destructive_auto_cleanup_authorized INTEGER NOT NULL,
                    nas_stale_days INTEGER NOT NULL,
                    nas_last_verified_at TEXT
                );
                """
            )
            cur = conn.execute("SELECT COUNT(*) FROM storage_policy WHERE singleton_id = 1")
            if cur.fetchone()[0] == 0:
                p = StoragePolicy()
                conn.execute(
                    """
                    INSERT INTO storage_policy (
                        singleton_id, retention_days, warn_watermark_pct, pause_watermark_pct,
                        destructive_auto_cleanup_authorized, nas_stale_days, nas_last_verified_at
                    ) VALUES (1, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p.retention_days,
                        p.warn_watermark_pct,
                        p.pause_watermark_pct,
                        1 if p.destructive_auto_cleanup_authorized else 0,
                        p.nas_stale_days,
                        p.nas_last_verified_at,
                    ),
                )

    @staticmethod
    def _row_to_asset(row: sqlite3.Row) -> MediaAsset:
        return MediaAsset(
            asset_id=row["asset_id"],
            content_sha256=row["content_sha256"],
            filename=row["filename"],
            media_type=row["media_type"],
            size_bytes=int(row["size_bytes"]),
            device_source=row["device_source"],
            imported_by_host=row["imported_by_host"],
            captured_at=row["captured_at"],
            location=row["location"],
            staging_path=row["staging_path"],
            archive_path=row["archive_path"],
            retrieved_cache_path=row["retrieved_cache_path"],
            server_tier=row["server_tier"],
            archive_verified=bool(row["archive_verified"]),
            backup_verified=bool(row["backup_verified"]),
            pinned=bool(row["pinned"]),
            ocr_text=row["ocr_text"],
            ai_summary=row["ai_summary"],
            timecodes=json.loads(row["timecodes_json"]),
            graphiti_event=row["graphiti_event"],
            albums=json.loads(row["albums_json"]),
            tags=json.loads(row["tags_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_ingest(row: sqlite3.Row) -> IngestSessionRecord:
        return IngestSessionRecord(
            ingest_id=row["ingest_id"],
            content_sha256=row["content_sha256"],
            expected_size_bytes=int(row["expected_size_bytes"]),
            received_bytes=int(row["received_bytes"]),
            part_path=row["part_path"],
            filename=row["filename"],
            media_type=row["media_type"],
            device_source=row["device_source"],
            imported_by_host=row["imported_by_host"],
            captured_at=row["captured_at"],
            location=row["location"],
            status=row["status"],
            asset_id=row["asset_id"],
            last_error=row["last_error"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_retrieval(row: sqlite3.Row) -> RetrievalTask:
        return RetrievalTask(
            task_id=row["task_id"],
            asset_id=row["asset_id"],
            requested_by=row["requested_by"],
            status=row["status"],
            cached_path=row["cached_path"],
            error=row["error"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # --- Policy ---
    def get_policy(self) -> StoragePolicy:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM storage_policy WHERE singleton_id = 1").fetchone()
            return StoragePolicy(
                retention_days=int(row["retention_days"]),
                warn_watermark_pct=float(row["warn_watermark_pct"]),
                pause_watermark_pct=float(row["pause_watermark_pct"]),
                destructive_auto_cleanup_authorized=bool(row["destructive_auto_cleanup_authorized"]),
                nas_stale_days=int(row["nas_stale_days"]),
                nas_last_verified_at=row["nas_last_verified_at"],
            )

    def save_policy(self, policy: StoragePolicy) -> StoragePolicy:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE storage_policy
                SET retention_days = ?, warn_watermark_pct = ?, pause_watermark_pct = ?,
                    destructive_auto_cleanup_authorized = ?, nas_stale_days = ?,
                    nas_last_verified_at = ?
                WHERE singleton_id = 1
                """,
                (
                    policy.retention_days,
                    policy.warn_watermark_pct,
                    policy.pause_watermark_pct,
                    1 if policy.destructive_auto_cleanup_authorized else 0,
                    policy.nas_stale_days,
                    policy.nas_last_verified_at,
                ),
            )
        return policy

    # --- Assets ---
    def get_asset_by_sha256(self, sha256: str) -> MediaAsset | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM media_assets WHERE content_sha256 = ?", (sha256,)
            ).fetchone()
            return self._row_to_asset(row) if row else None

    def get_asset(self, asset_id: str) -> MediaAsset | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM media_assets WHERE asset_id = ?", (asset_id,)
            ).fetchone()
            return self._row_to_asset(row) if row else None

    def upsert_asset(self, asset: MediaAsset) -> MediaAsset:
        now = utc_now_iso()
        if not asset.created_at:
            asset.created_at = now
        asset.updated_at = now
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO media_assets (
                    asset_id, content_sha256, filename, media_type, size_bytes,
                    device_source, imported_by_host, captured_at, location,
                    staging_path, archive_path, retrieved_cache_path, server_tier,
                    archive_verified, backup_verified, pinned, ocr_text, ai_summary,
                    timecodes_json, graphiti_event, albums_json, tags_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    staging_path = excluded.staging_path,
                    archive_path = excluded.archive_path,
                    retrieved_cache_path = excluded.retrieved_cache_path,
                    server_tier = excluded.server_tier,
                    archive_verified = excluded.archive_verified,
                    backup_verified = excluded.backup_verified,
                    pinned = excluded.pinned,
                    ocr_text = excluded.ocr_text,
                    ai_summary = excluded.ai_summary,
                    timecodes_json = excluded.timecodes_json,
                    graphiti_event = excluded.graphiti_event,
                    albums_json = excluded.albums_json,
                    tags_json = excluded.tags_json,
                    updated_at = excluded.updated_at
                """,
                (
                    asset.asset_id,
                    asset.content_sha256,
                    asset.filename,
                    asset.media_type,
                    asset.size_bytes,
                    asset.device_source,
                    asset.imported_by_host,
                    asset.captured_at,
                    asset.location,
                    asset.staging_path,
                    asset.archive_path,
                    asset.retrieved_cache_path,
                    asset.server_tier,
                    1 if asset.archive_verified else 0,
                    1 if asset.backup_verified else 0,
                    1 if asset.pinned else 0,
                    asset.ocr_text,
                    asset.ai_summary,
                    json.dumps(asset.timecodes, ensure_ascii=False),
                    asset.graphiti_event,
                    json.dumps(asset.albums, ensure_ascii=False),
                    json.dumps(asset.tags, ensure_ascii=False),
                    asset.created_at,
                    asset.updated_at,
                ),
            )
        return asset

    def list_assets(
        self,
        *,
        query: str = "",
        device: str | None = None,
        media_type: str | None = None,
        server_tier: str | None = None,
    ) -> list[MediaAsset]:
        clauses: list[str] = []
        params: list[Any] = []
        if device:
            clauses.append("device_source = ?")
            params.append(device)
        if media_type:
            clauses.append("media_type = ?")
            params.append(media_type)
        if server_tier:
            clauses.append("server_tier = ?")
            params.append(server_tier)
        sql = "SELECT * FROM media_assets"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY captured_at DESC, created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        assets = [self._row_to_asset(r) for r in rows]
        q = query.strip().lower()
        if q:
            filtered: list[MediaAsset] = []
            for a in assets:
                tc_text = " ".join(tc.get("desc", "") + " " + tc.get("ts", "") for tc in a.timecodes)
                hay = " ".join(
                    [
                        a.filename,
                        a.location,
                        a.device_source,
                        a.imported_by_host,
                        a.ocr_text,
                        a.ai_summary,
                        a.graphiti_event,
                        tc_text,
                        " ".join(a.albums),
                        " ".join(a.tags),
                    ]
                ).lower()
                if q in hay:
                    filtered.append(a)
            return filtered
        return assets

    # --- Ingest Sessions ---
    def get_active_ingest_by_sha(self, sha256: str) -> IngestSessionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ingest_sessions WHERE content_sha256 = ? AND status = 'uploading' ORDER BY created_at DESC LIMIT 1",
                (sha256,),
            ).fetchone()
            return self._row_to_ingest(row) if row else None

    def get_ingest(self, ingest_id: str) -> IngestSessionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ingest_sessions WHERE ingest_id = ?", (ingest_id,)
            ).fetchone()
            return self._row_to_ingest(row) if row else None

    def save_ingest(self, rec: IngestSessionRecord) -> IngestSessionRecord:
        now = utc_now_iso()
        if not rec.created_at:
            rec.created_at = now
        rec.updated_at = now
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ingest_sessions (
                    ingest_id, content_sha256, expected_size_bytes, received_bytes, part_path,
                    filename, media_type, device_source, imported_by_host, captured_at,
                    location, status, asset_id, last_error, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ingest_id) DO UPDATE SET
                    received_bytes = excluded.received_bytes,
                    status = excluded.status,
                    asset_id = excluded.asset_id,
                    last_error = excluded.last_error,
                    updated_at = excluded.updated_at
                """,
                (
                    rec.ingest_id,
                    rec.content_sha256,
                    rec.expected_size_bytes,
                    rec.received_bytes,
                    rec.part_path,
                    rec.filename,
                    rec.media_type,
                    rec.device_source,
                    rec.imported_by_host,
                    rec.captured_at,
                    rec.location,
                    rec.status,
                    rec.asset_id,
                    rec.last_error,
                    rec.created_at,
                    rec.updated_at,
                ),
            )
        return rec

    def count_failed_ingests(self) -> int:
        with self._connect() as conn:
            return int(
                conn.execute("SELECT COUNT(*) FROM ingest_sessions WHERE status = 'failed'").fetchone()[0]
            )

    def has_active_ingest_for_asset(self, sha256: str) -> bool:
        with self._connect() as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM ingest_sessions WHERE content_sha256 = ? AND status = 'uploading'",
                (sha256,),
            ).fetchone()[0]
            return int(cnt) > 0

    # --- Retrieval Queue ---
    def save_retrieval_task(self, task: RetrievalTask) -> RetrievalTask:
        now = utc_now_iso()
        if not task.created_at:
            task.created_at = now
        task.updated_at = now
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO retrieval_queue (
                    task_id, asset_id, requested_by, status, cached_path, error, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    status = excluded.status,
                    cached_path = excluded.cached_path,
                    error = excluded.error,
                    updated_at = excluded.updated_at
                """,
                (
                    task.task_id,
                    task.asset_id,
                    task.requested_by,
                    task.status,
                    task.cached_path,
                    task.error,
                    task.created_at,
                    task.updated_at,
                ),
            )
        return task

    def list_retrieval_tasks(self, *, status: str | None = None) -> list[RetrievalTask]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM retrieval_queue WHERE status = ? ORDER BY created_at ASC", (status,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM retrieval_queue ORDER BY created_at DESC").fetchall()
            return [self._row_to_retrieval(r) for r in rows]

    def has_pending_retrieval_for_asset(self, asset_id: str) -> bool:
        with self._connect() as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM retrieval_queue WHERE asset_id = ? AND status IN ('waiting', 'retrieving')",
                (asset_id,),
            ).fetchone()[0]
            return int(cnt) > 0
