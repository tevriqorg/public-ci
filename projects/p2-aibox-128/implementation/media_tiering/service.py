from __future__ import annotations

import hashlib
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .models import (
    ArchiveSyncReport,
    CloudHealthSummary,
    IngestSessionRecord,
    MediaAsset,
    PreflightItem,
    PreflightResult,
    ReleaseReport,
    RetrievalTask,
    StoragePolicy,
    StorageStatusSnapshot,
)
from .store import MediaTieringStore, utc_now_iso

_CHUNK_SIZE = 1024 * 1024


class MediaTieringError(Exception):
    """Base error for P2 media gallery & tiered storage."""


class StoragePausedError(MediaTieringError):
    """Raised when online SSD usage reaches pause_watermark_pct."""


class SafetyLockError(MediaTieringError):
    """Raised when an operation violates a mandatory data safety lock."""


class ArchiveIntegrityError(MediaTieringError):
    """Raised when SHA-256 or byte size verification fails."""


def compute_sha256_and_size(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _parse_iso(ts: str) -> datetime:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


class MediaTieringService:
    """Core service for P2 AIBOX multi-device gallery, Mac SD dedup, and tiered SSD+NAS storage."""

    def __init__(
        self,
        *,
        store: MediaTieringStore,
        ssd_root: Path,
        nas_root: Path,
        ssd_usage_provider: Callable[[], tuple[int, int]] | None = None,
        nas_availability_provider: Callable[[], bool] | None = None,
        analyzer: Callable[[MediaAsset, Path], dict[str, Any]] | None = None,
    ) -> None:
        self.store = store
        self.ssd_root = Path(ssd_root)
        self.nas_root = Path(nas_root)
        self.parts_dir = self.ssd_root / "parts"
        self.staging_dir = self.ssd_root / "staging"
        self.cache_dir = self.ssd_root / "retrieval_cache"
        for d in (self.parts_dir, self.staging_dir, self.cache_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._ssd_usage_provider = ssd_usage_provider
        self._nas_availability_provider = nas_availability_provider
        self._analyzer = analyzer

    # --- Environment Probes ---
    def get_ssd_usage(self) -> tuple[int, int, float]:
        if self._ssd_usage_provider is not None:
            total, used = self._ssd_usage_provider()
        else:
            usage = shutil.disk_usage(self.ssd_root)
            total, used = usage.total, usage.used
        pct = round((used / total) * 100.0, 2) if total > 0 else 100.0
        return total, used, pct

    def is_nas_online(self) -> bool:
        if self._nas_availability_provider is not None:
            return bool(self._nas_availability_provider())
        return self.nas_root.exists() and self.nas_root.is_dir() and os.access(self.nas_root, os.R_OK | os.W_OK)

    def _is_nas_stale(self, policy: StoragePolicy, now: datetime | None = None) -> bool:
        if self.is_nas_online() or not policy.nas_last_verified_at:
            return False
        ref = now or datetime.now(timezone.utc)
        delta = ref - _parse_iso(policy.nas_last_verified_at)
        return delta.days > policy.nas_stale_days

    # --- Policy & Health ---
    def get_policy(self) -> StoragePolicy:
        return self.store.get_policy()

    def update_policy(
        self,
        *,
        retention_days: int | None = None,
        warn_watermark_pct: float | None = None,
        pause_watermark_pct: float | None = None,
        destructive_auto_cleanup_authorized: bool | None = None,
        nas_stale_days: int | None = None,
    ) -> StoragePolicy:
        policy = self.store.get_policy()
        if retention_days is not None:
            if retention_days < 1:
                raise ValueError("retention_days must be >= 1")
            policy.retention_days = int(retention_days)
        if warn_watermark_pct is not None:
            policy.warn_watermark_pct = float(warn_watermark_pct)
        if pause_watermark_pct is not None:
            policy.pause_watermark_pct = float(pause_watermark_pct)
        if policy.warn_watermark_pct >= policy.pause_watermark_pct:
            raise ValueError("warn_watermark_pct must be strictly less than pause_watermark_pct")
        if destructive_auto_cleanup_authorized is not None:
            policy.destructive_auto_cleanup_authorized = bool(destructive_auto_cleanup_authorized)
        if nas_stale_days is not None:
            if nas_stale_days < 1:
                raise ValueError("nas_stale_days must be >= 1")
            policy.nas_stale_days = int(nas_stale_days)
        return self.store.save_policy(policy)

    def get_storage_status(self, *, now: datetime | None = None) -> StorageStatusSnapshot:
        policy = self.store.get_policy()
        total, used, pct = self.get_ssd_usage()
        nas_online = self.is_nas_online()
        nas_stale = self._is_nas_stale(policy, now=now)
        ssd_paused = pct >= policy.pause_watermark_pct
        ssd_warning = pct >= policy.warn_watermark_pct and not ssd_paused

        issues: list[str] = []
        if ssd_paused:
            issues.append(f"在线 SSD 占用 {pct}% 已达到暂停接收水位（{policy.pause_watermark_pct}%），已安全暂停新原件上传")
        if nas_stale:
            issues.append(f"归档 NAS 已连续离线超过 {policy.nas_stale_days} 天")
        failed_ingests = self.store.count_failed_ingests()
        if failed_ingests > 0:
            issues.append(f"存在 {failed_ingests} 个失败的上传会话等待重试")

        # Crucial #14/#16 contract: normal NAS offline is NOT an error!
        healthy = len(issues) == 0
        health = CloudHealthSummary(healthy=healthy, color="green" if healthy else "red", issues=issues)

        all_assets = self.store.list_assets()
        archived_verified = sum(1 for a in all_assets if a.archive_verified)
        pending_ret = len(self.store.list_retrieval_tasks(status="waiting")) + len(
            self.store.list_retrieval_tasks(status="retrieving")
        )
        return StorageStatusSnapshot(
            cloud_health=health,
            ssd_total_bytes=total,
            ssd_used_bytes=used,
            ssd_used_pct=pct,
            ssd_warning=ssd_warning,
            ssd_paused=ssd_paused,
            nas_online=nas_online,
            nas_stale=nas_stale,
            policy=policy,
            total_assets=len(all_assets),
            archived_verified_assets=archived_verified,
            pending_retrieval_tasks=pending_ret,
        )

    # --- 1. Multi-Mac / Cross-Device SHA-256 Preflight Dedup ---
    def preflight_dedup(self, items: list[PreflightItem]) -> list[PreflightResult]:
        results: list[PreflightResult] = []
        for item in items:
            existing = self.store.get_asset_by_sha256(item.content_sha256)
            if existing is not None:
                results.append(
                    PreflightResult(
                        client_ref=item.client_ref,
                        status="duplicate",
                        asset_id=existing.asset_id,
                        first_imported_by=existing.imported_by_host,
                    )
                )
            else:
                results.append(PreflightResult(client_ref=item.client_ref, status="new"))
        return results

    # --- 2. Resumable IngestSession -> Staging -> Analysis ---
    def _enforce_ingest_capacity(self) -> None:
        policy = self.store.get_policy()
        _, _, pct = self.get_ssd_usage()
        if pct >= policy.pause_watermark_pct:
            raise StoragePausedError(
                f"Online SSD usage {pct}% reached pause watermark {policy.pause_watermark_pct}%; "
                "safely pausing new original ingestion without reporting false sync success."
            )

    def create_or_resume_ingest(
        self,
        *,
        content_sha256: str,
        expected_size_bytes: int,
        filename: str,
        media_type: str,
        device_source: str,
        imported_by_host: str,
        captured_at: str | None = None,
        location: str = "",
    ) -> tuple[IngestSessionRecord, MediaAsset | None]:
        """Returns (session, existing_asset_if_already_deduped)."""
        existing = self.store.get_asset_by_sha256(content_sha256)
        if existing is not None:
            rec = IngestSessionRecord(
                ingest_id=f"ing_{uuid.uuid4().hex[:12]}",
                content_sha256=content_sha256,
                expected_size_bytes=expected_size_bytes,
                received_bytes=existing.size_bytes,
                part_path="",
                filename=filename,
                media_type=media_type,
                device_source=device_source,
                imported_by_host=imported_by_host,
                captured_at=captured_at or existing.captured_at,
                location=location or existing.location,
                status="committed",
                asset_id=existing.asset_id,
            )
            self.store.save_ingest(rec)
            return rec, existing

        self._enforce_ingest_capacity()

        active = self.store.get_active_ingest_by_sha(content_sha256)
        if active is not None:
            part_file = Path(active.part_path)
            actual_size = part_file.stat().st_size if part_file.exists() else 0
            if actual_size != active.received_bytes:
                active.received_bytes = actual_size
                self.store.save_ingest(active)
            return active, None

        ingest_id = f"ing_{uuid.uuid4().hex[:12]}"
        part_path = self.parts_dir / f"{ingest_id}.part"
        part_path.touch()
        rec = IngestSessionRecord(
            ingest_id=ingest_id,
            content_sha256=content_sha256,
            expected_size_bytes=expected_size_bytes,
            received_bytes=0,
            part_path=str(part_path),
            filename=filename,
            media_type=media_type,
            device_source=device_source,
            imported_by_host=imported_by_host,
            captured_at=captured_at or utc_now_iso(),
            location=location,
            status="uploading",
        )
        self.store.save_ingest(rec)
        return rec, None

    def append_chunk(self, ingest_id: str, offset: int, data: bytes) -> IngestSessionRecord:
        self._enforce_ingest_capacity()
        rec = self.store.get_ingest(ingest_id)
        if rec is None:
            raise MediaTieringError(f"Ingest session not found: {ingest_id}")
        if rec.status != "uploading":
            raise MediaTieringError(f"Ingest session {ingest_id} is not uploading (status={rec.status})")
        part_path = Path(rec.part_path)
        current_size = part_path.stat().st_size if part_path.exists() else 0
        if offset != current_size:
            raise MediaTieringError(f"Chunk offset mismatch: expected {current_size}, got {offset}")

        with part_path.open("r+b") as fh:
            fh.seek(offset)
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        rec.received_bytes = current_size + len(data)
        return self.store.save_ingest(rec)

    def commit_ingest(self, ingest_id: str) -> MediaAsset:
        rec = self.store.get_ingest(ingest_id)
        if rec is None:
            raise MediaTieringError(f"Ingest session not found: {ingest_id}")
        if rec.status == "committed" and rec.asset_id:
            asset = self.store.get_asset(rec.asset_id)
            if asset is not None:
                return asset

        part_path = Path(rec.part_path)
        if not part_path.exists():
            rec.status = "failed"
            rec.last_error = "Staging part file missing"
            self.store.save_ingest(rec)
            raise ArchiveIntegrityError(rec.last_error)

        actual_sha, actual_size = compute_sha256_and_size(part_path)
        if actual_size != rec.expected_size_bytes or actual_sha != rec.content_sha256:
            rec.status = "failed"
            rec.last_error = (
                f"Integrity mismatch: expected ({rec.expected_size_bytes}, {rec.content_sha256}), "
                f"got ({actual_size}, {actual_sha})"
            )
            self.store.save_ingest(rec)
            raise ArchiveIntegrityError(rec.last_error)

        # Check concurrent dedup before materializing
        existing = self.store.get_asset_by_sha256(actual_sha)
        if existing is not None:
            part_path.unlink(missing_ok=True)
            rec.status = "committed"
            rec.asset_id = existing.asset_id
            self.store.save_ingest(rec)
            return existing

        asset_id = f"ast_{uuid.uuid4().hex[:10]}"
        ext = Path(rec.filename).suffix or ".bin"
        staging_target = self.staging_dir / f"{asset_id}_{actual_sha[:12]}{ext}"
        os.replace(part_path, staging_target)
        _fsync_dir(self.staging_dir)

        asset = MediaAsset(
            asset_id=asset_id,
            content_sha256=actual_sha,
            filename=rec.filename,
            media_type=rec.media_type,
            size_bytes=actual_size,
            device_source=rec.device_source,
            imported_by_host=rec.imported_by_host,
            captured_at=rec.captured_at,
            location=rec.location,
            staging_path=str(staging_target),
            server_tier="ssd_pending_archive",
        )

        # Invoke optional WeKnora / MP4 Special Processor analyzer hook
        if self._analyzer is not None:
            analysis = self._analyzer(asset, staging_target) or {}
            asset.ai_summary = str(analysis.get("ai_summary", asset.ai_summary))
            asset.ocr_text = str(analysis.get("ocr_text", asset.ocr_text))
            asset.timecodes = list(analysis.get("timecodes", asset.timecodes))
            asset.graphiti_event = str(analysis.get("graphiti_event", asset.graphiti_event))
            if "tags" in analysis:
                asset.tags = list(analysis["tags"])

        self.store.upsert_asset(asset)
        rec.status = "committed"
        rec.asset_id = asset.asset_id
        self.store.save_ingest(rec)
        return asset

    # --- 3. Catalog & Pinning (Works 100% when NAS is Offline) ---
    def list_catalog(
        self,
        *,
        query: str = "",
        device: str | None = None,
        media_type: str | None = None,
        server_tier: str | None = None,
    ) -> list[MediaAsset]:
        return self.store.list_assets(
            query=query, device=device, media_type=media_type, server_tier=server_tier
        )

    def get_asset(self, asset_id: str) -> MediaAsset | None:
        return self.store.get_asset(asset_id)

    def set_pinned(self, asset_id: str, pinned: bool) -> MediaAsset:
        asset = self.store.get_asset(asset_id)
        if asset is None:
            raise MediaTieringError(f"Asset not found: {asset_id}")
        asset.pinned = bool(pinned)
        return self.store.upsert_asset(asset)

    def mark_backup_verified(self, asset_ids: list[str], verified: bool = True) -> list[MediaAsset]:
        updated: list[MediaAsset] = []
        for aid in asset_ids:
            asset = self.store.get_asset(aid)
            if asset is None:
                raise MediaTieringError(f"Asset not found: {aid}")
            asset.backup_verified = bool(verified)
            updated.append(self.store.upsert_asset(asset))
        return updated

    # --- 4. On-demand NAS Incremental Archive (Offline != Deletion) ---
    @staticmethod
    def _atomic_copy_and_verify(
        src: Path, dst: Path, expected_sha256: str, expected_size: int
    ) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            existing_sha, existing_size = compute_sha256_and_size(dst)
            if existing_sha == expected_sha256 and existing_size == expected_size:
                return  # Idempotent match
            raise ArchiveIntegrityError(
                f"Existing file at {dst} conflicts with expected SHA-256 ({existing_sha} != {expected_sha256})"
            )

        tmp_dst = dst.parent / f".{dst.name}.tmp.{uuid.uuid4().hex[:8]}"
        try:
            with src.open("rb") as rfh, tmp_dst.open("wb") as wfh:
                while True:
                    buf = rfh.read(_CHUNK_SIZE)
                    if not buf:
                        break
                    wfh.write(buf)
                wfh.flush()
                os.fsync(wfh.fileno())
            copied_sha, copied_size = compute_sha256_and_size(tmp_dst)
            if copied_sha != expected_sha256 or copied_size != expected_size:
                raise ArchiveIntegrityError(
                    f"Copied file verification failed for {dst}: expected ({expected_size}, {expected_sha256}), "
                    f"got ({copied_size}, {copied_sha})"
                )
            os.replace(tmp_dst, dst)
            _fsync_dir(dst.parent)
        finally:
            if tmp_dst.exists():
                tmp_dst.unlink(missing_ok=True)

    def sync_to_nas(self) -> ArchiveSyncReport:
        if not self.is_nas_online():
            return ArchiveSyncReport(
                nas_online=False,
                copied_count=0,
                skipped_already_archived=0,
                failed_count=0,
                deleted_count=0,
                errors=[],
            )

        copied = 0
        skipped = 0
        failed = 0
        errors: list[str] = []

        for asset in self.store.list_assets():
            if not self.is_nas_online():
                errors.append("NAS went offline during sync; remaining assets preserved safely in online tier.")
                break

            if asset.archive_verified and asset.archive_path and Path(asset.archive_path).exists():
                skipped += 1
                continue

            if not asset.staging_path or not Path(asset.staging_path).exists():
                failed += 1
                errors.append(f"Online original missing for {asset.asset_id}")
                continue

            year_month = asset.captured_at[:7] if len(asset.captured_at) >= 7 else "unknown"
            ext = Path(asset.filename).suffix or ".bin"
            nas_target = self.nas_root / "originals" / year_month / f"{asset.asset_id}_{asset.content_sha256[:12]}{ext}"

            try:
                self._atomic_copy_and_verify(
                    Path(asset.staging_path), nas_target, asset.content_sha256, asset.size_bytes
                )
                asset.archive_path = str(nas_target)
                asset.archive_verified = True
                # Keep server_tier as ssd_recent while online copy remains intact
                if asset.server_tier == "ssd_pending_archive":
                    asset.server_tier = "ssd_recent"
                self.store.upsert_asset(asset)
                copied += 1
            except Exception as exc:
                failed += 1
                errors.append(f"{asset.asset_id}: {exc}")

        if failed == 0 and self.is_nas_online():
            policy = self.store.get_policy()
            policy.nas_last_verified_at = utc_now_iso()
            self.store.save_policy(policy)

        return ArchiveSyncReport(
            nas_online=self.is_nas_online(),
            copied_count=copied,
            skipped_already_archived=skipped,
            failed_count=failed,
            deleted_count=0,
            errors=errors,
        )

    # --- 5. Safety-Locked Online Release (Default Disabled) ---
    def release_online_originals(self, *, now: datetime | None = None) -> ReleaseReport:
        policy = self.store.get_policy()
        if not policy.destructive_auto_cleanup_authorized:
            raise SafetyLockError(
                "Destructive auto-cleanup is disabled by default and requires explicit authorization."
            )

        ref_now = now or datetime.now(timezone.utc)
        released: list[str] = []
        skipped: dict[str, str] = {}

        for asset in self.store.list_assets():
            if not asset.staging_path or not Path(asset.staging_path).exists():
                continue
            if not asset.archive_verified or not asset.archive_path:
                skipped[asset.asset_id] = "unverified_archive"
                continue
            if not asset.backup_verified:
                skipped[asset.asset_id] = "missing_independent_backup_verification"
                continue
            if asset.pinned:
                skipped[asset.asset_id] = "pinned_by_user"
                continue
            if self.store.has_active_ingest_for_asset(asset.content_sha256):
                skipped[asset.asset_id] = "active_transfer"
                continue
            if self.store.has_pending_retrieval_for_asset(asset.asset_id):
                skipped[asset.asset_id] = "pending_retrieval"
                continue

            age_days = (ref_now - _parse_iso(asset.captured_at)).days
            if age_days < policy.retention_days:
                skipped[asset.asset_id] = f"within_retention_window({age_days}d<{policy.retention_days}d)"
                continue

            Path(asset.staging_path).unlink(missing_ok=True)
            asset.staging_path = None
            asset.server_tier = "nas_archived"
            self.store.upsert_asset(asset)
            released.append(asset.asset_id)

        return ReleaseReport(released_asset_ids=released, skipped_reasons=skipped)

    # --- 6. On-demand Retrieval Queue ---
    def enqueue_retrieval(self, asset_id: str, *, requested_by: str = "client") -> RetrievalTask:
        asset = self.store.get_asset(asset_id)
        if asset is None:
            raise MediaTieringError(f"Asset not found: {asset_id}")
        if not asset.archive_verified or not asset.archive_path:
            raise MediaTieringError(f"Asset {asset_id} does not have a verified archive copy")

        for existing in self.store.list_retrieval_tasks():
            if existing.asset_id == asset_id and existing.status in ("waiting", "retrieving"):
                return existing

        task = RetrievalTask(
            task_id=f"ret_{uuid.uuid4().hex[:10]}",
            asset_id=asset_id,
            requested_by=requested_by,
            status="waiting",
        )
        self.store.save_retrieval_task(task)
        return task

    def process_retrieval_queue(self) -> list[RetrievalTask]:
        if not self.is_nas_online():
            return []
        processed: list[RetrievalTask] = []
        for task in self.store.list_retrieval_tasks(status="waiting"):
            if not self.is_nas_online():
                break
            asset = self.store.get_asset(task.asset_id)
            if asset is None or not asset.archive_path:
                task.status = "failed"
                task.error = "Asset or archive path missing"
                self.store.save_retrieval_task(task)
                processed.append(task)
                continue

            src = Path(asset.archive_path)
            if not src.exists():
                task.status = "failed"
                task.error = "Archive file not readable on NAS"
                self.store.save_retrieval_task(task)
                processed.append(task)
                continue

            task.status = "retrieving"
            self.store.save_retrieval_task(task)
            ext = Path(asset.filename).suffix or ".bin"
            cache_target = self.cache_dir / f"{asset.asset_id}_{asset.content_sha256[:12]}{ext}"
            try:
                self._atomic_copy_and_verify(src, cache_target, asset.content_sha256, asset.size_bytes)
                asset.retrieved_cache_path = str(cache_target)
                asset.server_tier = "nas_retrieved_cache"
                self.store.upsert_asset(asset)
                task.status = "cached"
                task.cached_path = str(cache_target)
                task.error = None
                self.store.save_retrieval_task(task)
            except Exception as exc:
                task.status = "failed"
                task.error = str(exc)
                self.store.save_retrieval_task(task)
            processed.append(task)
        return processed

    # --- 7. Manifest Export, Integrity Verification & Disaster Recovery ---
    def export_manifest(self) -> dict[str, Any]:
        policy = self.store.get_policy()
        assets = self.store.list_assets()
        return {
            "schema": "aibox.media.archive_manifest.v1",
            "exported_at": utc_now_iso(),
            "policy": policy.to_dict(),
            "asset_count": len(assets),
            "assets": [a.to_dict() for a in assets],
        }

    def verify_manifest(self, manifest: dict[str, Any], *, verify_files_on_nas: bool = True) -> dict[str, Any]:
        mismatches: list[str] = []
        verified = 0
        nas_online = self.is_nas_online()
        for entry in manifest.get("assets", []):
            aid = entry["asset_id"]
            if verify_files_on_nas and nas_online and entry.get("archive_verified") and entry.get("archive_path"):
                p = Path(entry["archive_path"])
                if not p.exists():
                    mismatches.append(f"{aid}: missing archive file {p}")
                    continue
                sha, sz = compute_sha256_and_size(p)
                if sha != entry["content_sha256"] or sz != int(entry["size_bytes"]):
                    mismatches.append(f"{aid}: hash/size mismatch")
                    continue
            verified += 1
        return {
            "ok": len(mismatches) == 0,
            "verified_count": verified,
            "mismatches": mismatches,
            "nas_online": nas_online,
        }

    def restore_from_manifest(self, manifest: dict[str, Any]) -> int:
        if manifest.get("schema") != "aibox.media.archive_manifest.v1":
            raise MediaTieringError("Unsupported manifest schema")
        p_raw = manifest.get("policy", {})
        if p_raw:
            self.store.save_policy(
                StoragePolicy(
                    retention_days=int(p_raw.get("retention_days", 180)),
                    warn_watermark_pct=float(p_raw.get("warn_watermark_pct", 80.0)),
                    pause_watermark_pct=float(p_raw.get("pause_watermark_pct", 90.0)),
                    destructive_auto_cleanup_authorized=bool(
                        p_raw.get("destructive_auto_cleanup_authorized", False)
                    ),
                    nas_stale_days=int(p_raw.get("nas_stale_days", 30)),
                    nas_last_verified_at=p_raw.get("nas_last_verified_at"),
                )
            )
        restored = 0
        for raw in manifest.get("assets", []):
            asset = MediaAsset(**raw)
            self.store.upsert_asset(asset)
            restored += 1
        return restored
