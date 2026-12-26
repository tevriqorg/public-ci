from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class PreflightItem:
    client_ref: str
    filename: str
    content_sha256: str
    size_bytes: int


@dataclass(frozen=True)
class PreflightResult:
    client_ref: str
    status: str  # "new" | "duplicate"
    asset_id: str | None = None
    first_imported_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StoragePolicy:
    retention_days: int = 180
    warn_watermark_pct: float = 80.0
    pause_watermark_pct: float = 90.0
    destructive_auto_cleanup_authorized: bool = False
    nas_stale_days: int = 30
    nas_last_verified_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MediaAsset:
    asset_id: str
    content_sha256: str
    filename: str
    media_type: str  # "photo" | "video"
    size_bytes: int
    device_source: str
    imported_by_host: str
    captured_at: str
    location: str = ""
    staging_path: str | None = None
    archive_path: str | None = None
    retrieved_cache_path: str | None = None
    server_tier: str = "ssd_pending_archive"  # ssd_recent | ssd_pending_archive | nas_archived | nas_retrieved_cache
    archive_verified: bool = False
    backup_verified: bool = False
    pinned: bool = False
    ocr_text: str = ""
    ai_summary: str = ""
    timecodes: list[dict[str, str]] = field(default_factory=list)
    graphiti_event: str = ""
    albums: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class IngestSessionRecord:
    ingest_id: str
    content_sha256: str
    expected_size_bytes: int
    received_bytes: int
    part_path: str
    filename: str
    media_type: str
    device_source: str
    imported_by_host: str
    captured_at: str
    location: str = ""
    status: str = "uploading"  # uploading | committed | failed
    asset_id: str | None = None
    last_error: str | None = None
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RetrievalTask:
    task_id: str
    asset_id: str
    requested_by: str
    status: str = "waiting"  # waiting | retrieving | cached | failed
    cached_path: str | None = None
    error: str | None = None
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CloudHealthSummary:
    healthy: bool
    color: str  # "green" | "red"
    issues: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StorageStatusSnapshot:
    cloud_health: CloudHealthSummary
    ssd_total_bytes: int
    ssd_used_bytes: int
    ssd_used_pct: float
    ssd_warning: bool
    ssd_paused: bool
    nas_online: bool
    nas_stale: bool
    policy: StoragePolicy
    total_assets: int
    archived_verified_assets: int
    pending_retrieval_tasks: int

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["cloud_health"] = self.cloud_health.to_dict()
        d["policy"] = self.policy.to_dict()
        return d


@dataclass(frozen=True)
class ArchiveSyncReport:
    nas_online: bool
    copied_count: int
    skipped_already_archived: int
    failed_count: int
    deleted_count: int  # Must always remain 0 on offline/mount failures
    errors: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReleaseReport:
    released_asset_ids: list[str]
    skipped_reasons: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
