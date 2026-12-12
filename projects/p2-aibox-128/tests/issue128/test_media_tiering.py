from __future__ import annotations

import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from implementation.media_tiering import (
    ArchiveIntegrityError,
    MediaTieringService,
    MediaTieringStore,
    PreflightItem,
    SafetyLockError,
    StoragePausedError,
)
from implementation.media_tiering.api import create_app


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class MediaTieringIssue128Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ssd_root = self.root / "mac_mini_ssd"
        self.nas_root = self.root / "on_demand_nas"
        self.db_path = self.root / "state" / "media_tiering.db"

        self.ssd_total = 4_000_000_000_000  # 4TB nominal
        self.ssd_used = 2_320_000_000_000   # 58%
        self.nas_online = False

        self.store = MediaTieringStore(self.db_path)
        self.service = MediaTieringService(
            store=self.store,
            ssd_root=self.ssd_root,
            nas_root=self.nas_root,
            ssd_usage_provider=lambda: (self.ssd_total, self.ssd_used),
            nas_availability_provider=lambda: self.nas_online,
            analyzer=self._mock_analyzer,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @staticmethod
    def _mock_analyzer(asset, path: Path) -> dict:
        if asset.media_type == "video":
            return {
                "ai_summary": f"MP4 semantic summary for {asset.filename}",
                "ocr_text": "TOKYO TOWER",
                "timecodes": [{"ts": "00:12", "desc": "tower lights on"}],
                "graphiti_event": "Tokyo Night Shoot",
                "tags": ["video", "tokyo"],
            }
        return {
            "ai_summary": f"WeKnora image summary for {asset.filename}",
            "ocr_text": "SHIBUYA",
            "timecodes": [],
            "graphiti_event": "Tokyo Walk",
            "tags": ["photo", "tokyo"],
        }

    def _ingest_bytes(
        self,
        payload: bytes,
        *,
        filename: str = "DSC0001.JPG",
        media_type: str = "photo",
        device_source: str = "Sony A7C II",
        imported_by_host: str = "MacBook Pro 14",
        captured_at: str = "2026-01-15T10:00:00Z",
        location: str = "Tokyo",
        split_chunks: bool = False,
    ):
        sha = _sha256(payload)
        sess, existing = self.service.create_or_resume_ingest(
            content_sha256=sha,
            expected_size_bytes=len(payload),
            filename=filename,
            media_type=media_type,
            device_source=device_source,
            imported_by_host=imported_by_host,
            captured_at=captured_at,
            location=location,
        )
        if existing is not None:
            return existing
        if split_chunks and len(payload) > 4:
            mid = len(payload) // 2
            self.service.append_chunk(sess.ingest_id, 0, payload[:mid])
            # Simulate client reconnect & resume
            resumed, _ = self.service.create_or_resume_ingest(
                content_sha256=sha,
                expected_size_bytes=len(payload),
                filename=filename,
                media_type=media_type,
                device_source=device_source,
                imported_by_host=imported_by_host,
                captured_at=captured_at,
                location=location,
            )
            self.assertEqual(resumed.ingest_id, sess.ingest_id)
            self.assertEqual(resumed.received_bytes, mid)
            self.service.append_chunk(resumed.ingest_id, mid, payload[mid:])
        else:
            self.service.append_chunk(sess.ingest_id, 0, payload)
        return self.service.commit_ingest(sess.ingest_id)

    def test_01_multi_mac_sd_card_cross_device_sha256_dedup(self) -> None:
        raw_bytes = b"sony-a7cii-raw-fuji-sunrise-bytes"
        first = self._ingest_bytes(
            raw_bytes,
            filename="DSC04812.ARW",
            device_source="Sony A7C II",
            imported_by_host="MacBook Pro 14",
        )

        # Second Mac inserts the exact same SD card with 1 existing + 1 new item
        new_bytes = b"sony-a7cii-ginza-night-rain-bytes"
        results = self.service.preflight_dedup(
            [
                PreflightItem("sd_old", "DSC04812.ARW", _sha256(raw_bytes), len(raw_bytes)),
                PreflightItem("sd_new", "DSC04819.JPG", _sha256(new_bytes), len(new_bytes)),
            ]
        )
        self.assertEqual(results[0].status, "duplicate")
        self.assertEqual(results[0].asset_id, first.asset_id)
        self.assertEqual(results[0].first_imported_by, "MacBook Pro 14")
        self.assertEqual(results[1].status, "new")
        self.assertIsNone(results[1].asset_id)

        # Even if Mac Studio calls ingest directly, it deduplicates to the exact same asset_id
        second = self._ingest_bytes(
            raw_bytes,
            filename="DSC04812.ARW",
            device_source="Sony A7C II",
            imported_by_host="Mac Studio",
        )
        self.assertEqual(second.asset_id, first.asset_id)
        self.assertEqual(len(self.service.list_catalog()), 1)

    def test_02_resumable_chunk_upload_and_ai_analysis_with_nas_offline(self) -> None:
        self.nas_online = False
        video_bytes = b"fake-mp4-4k-tokyo-tower-timelapse-payload" * 20
        asset = self._ingest_bytes(
            video_bytes,
            filename="C0088.MP4",
            media_type="video",
            split_chunks=True,
        )
        self.assertEqual(asset.server_tier, "ssd_pending_archive")
        self.assertEqual(asset.ocr_text, "TOKYO TOWER")
        self.assertEqual(asset.timecodes[0]["ts"], "00:12")

        # NAS offline must NOT break catalog search or turn cloud health red
        hits = self.service.list_catalog(query="tower lights")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].asset_id, asset.asset_id)

        status = self.service.get_storage_status()
        self.assertTrue(status.cloud_health.healthy)
        self.assertEqual(status.cloud_health.color, "green")
        self.assertFalse(status.nas_online)

    def test_03_nas_offline_or_unmounted_never_deletes_assets(self) -> None:
        asset = self._ingest_bytes(b"photo-bytes-01", filename="IMG_01.HEIC")
        self.nas_online = False
        report = self.service.sync_to_nas()
        self.assertFalse(report.nas_online)
        self.assertEqual(report.copied_count, 0)
        self.assertEqual(report.deleted_count, 0)
        self.assertIsNotNone(self.service.get_asset(asset.asset_id))

    def test_04_nas_online_incremental_archive_idempotency_and_fail_closed(self) -> None:
        payload = b"hokkaido-snow-station-raw-bytes"
        asset = self._ingest_bytes(payload, filename="DSC03105.ARW")
        self.nas_online = True
        self.nas_root.mkdir(parents=True, exist_ok=True)

        r1 = self.service.sync_to_nas()
        self.assertTrue(r1.nas_online)
        self.assertEqual(r1.copied_count, 1)
        self.assertEqual(r1.failed_count, 0)
        self.assertEqual(r1.deleted_count, 0)

        updated = self.service.get_asset(asset.asset_id)
        self.assertTrue(updated.archive_verified)
        self.assertEqual(updated.asset_id, asset.asset_id)
        self.assertEqual(updated.ai_summary, asset.ai_summary)

        # Second sync is idempotent (skips already archived)
        r2 = self.service.sync_to_nas()
        self.assertEqual(r2.copied_count, 0)
        self.assertEqual(r2.skipped_already_archived, 1)

        # Corrupt destination + reset archive_verified flag -> fail-closed without overwriting silently
        Path(updated.archive_path).write_bytes(b"corrupted-nas-file")
        updated.archive_verified = False
        self.store.upsert_asset(updated)
        r3 = self.service.sync_to_nas()
        self.assertEqual(r3.failed_count, 1)
        self.assertIn("conflicts with expected SHA-256", r3.errors[0])

    def test_05_safety_locks_prevent_releasing_unique_or_unverified_originals(self) -> None:
        old_date = (datetime.now(timezone.utc) - timedelta(days=400)).strftime("%Y-%m-%dT00:00:00Z")
        recent_date = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y-%m-%dT00:00:00Z")

        a_unarchived = self._ingest_bytes(b"unarchived-old", filename="old1.jpg", captured_at=old_date)
        a_no_backup = self._ingest_bytes(b"archived-no-backup", filename="old2.jpg", captured_at=old_date)
        a_pinned = self._ingest_bytes(b"archived-pinned", filename="old3.jpg", captured_at=old_date)
        a_recent = self._ingest_bytes(b"archived-recent", filename="new1.jpg", captured_at=recent_date)
        a_eligible = self._ingest_bytes(b"archived-eligible", filename="old4.jpg", captured_at=old_date)

        # Default: destructive_auto_cleanup_authorized is False -> must raise SafetyLockError
        with self.assertRaises(SafetyLockError):
            self.service.release_online_originals()

        # Archive all except a_unarchived
        self.nas_online = True
        self.nas_root.mkdir(parents=True, exist_ok=True)
        # Temporarily remove staging_path on a_unarchived? No, archive after ingesting all, so instead unverify a_unarchived
        self.service.sync_to_nas()
        ua = self.service.get_asset(a_unarchived.asset_id)
        ua.archive_verified = False
        self.store.upsert_asset(ua)

        self.service.mark_backup_verified([a_pinned.asset_id, a_recent.asset_id, a_eligible.asset_id])
        self.service.set_pinned(a_pinned.asset_id, True)

        # Explicitly authorize cleanup & test exact gating
        self.service.update_policy(destructive_auto_cleanup_authorized=True, retention_days=180)
        rel = self.service.release_online_originals()

        self.assertEqual(rel.released_asset_ids, [a_eligible.asset_id])
        self.assertEqual(rel.skipped_reasons[a_unarchived.asset_id], "unverified_archive")
        self.assertEqual(rel.skipped_reasons[a_no_backup.asset_id], "missing_independent_backup_verification")
        self.assertEqual(rel.skipped_reasons[a_pinned.asset_id], "pinned_by_user")
        self.assertIn("within_retention_window", rel.skipped_reasons[a_recent.asset_id])

        # Verify eligible asset kept stable ID & AI metadata, moved to nas_archived
        elig_after = self.service.get_asset(a_eligible.asset_id)
        self.assertIsNone(elig_after.staging_path)
        self.assertEqual(elig_after.server_tier, "nas_archived")
        self.assertEqual(elig_after.ai_summary, a_eligible.ai_summary)

    def test_06_capacity_watermarks_pause_new_ingests_without_false_success(self) -> None:
        # 82% -> warning only, ingest still allowed
        self.ssd_used = int(self.ssd_total * 0.82)
        st_warn = self.service.get_storage_status()
        self.assertTrue(st_warn.ssd_warning)
        self.assertFalse(st_warn.ssd_paused)
        self.assertEqual(st_warn.cloud_health.color, "green")

        # 93% -> pause watermark (90%) breached -> Cloud turns RED & new ingest blocked
        self.ssd_used = int(self.ssd_total * 0.93)
        st_paused = self.service.get_storage_status()
        self.assertTrue(st_paused.ssd_paused)
        self.assertEqual(st_paused.cloud_health.color, "red")

        with self.assertRaises(StoragePausedError):
            self._ingest_bytes(b"should-not-accept-when-full", filename="full.jpg")

        # Configurable policy: raising pause watermark to 95% allows ingest again
        self.service.update_policy(warn_watermark_pct=85.0, pause_watermark_pct=95.0)
        asset = self._ingest_bytes(b"accepted-after-policy-change", filename="ok.jpg")
        self.assertIsNotNone(asset.asset_id)

    def test_07_on_demand_retrieval_queue_and_disaster_recovery_manifest(self) -> None:
        old_date = (datetime.now(timezone.utc) - timedelta(days=300)).strftime("%Y-%m-%dT00:00:00Z")
        payload = b"archived-kyoto-autumn-video-bytes" * 10
        asset = self._ingest_bytes(payload, filename="kyoto.mp4", media_type="video", captured_at=old_date)

        # Archive & verify backup & release online copy
        self.nas_online = True
        self.nas_root.mkdir(parents=True, exist_ok=True)
        self.service.sync_to_nas()
        self.service.mark_backup_verified([asset.asset_id])
        self.service.update_policy(destructive_auto_cleanup_authorized=True, retention_days=180)
        self.service.release_online_originals()

        # NAS goes offline -> user queues retrieval
        self.nas_online = False
        task = self.service.enqueue_retrieval(asset.asset_id, requested_by="iPhone 16 Pro")
        self.assertEqual(task.status, "waiting")
        self.assertEqual(self.service.process_retrieval_queue(), [])

        # NAS comes back online -> retrieval executes & verifies SHA-256
        self.nas_online = True
        done = self.service.process_retrieval_queue()
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0].status, "cached")
        self.assertTrue(Path(done[0].cached_path).exists())
        cached_asset = self.service.get_asset(asset.asset_id)
        self.assertEqual(cached_asset.server_tier, "nas_retrieved_cache")
        self.assertEqual(cached_asset.asset_id, asset.asset_id)

        # Manifest export, verify, and disaster recovery into a brand-new empty DB
        manifest = self.service.export_manifest()
        ver = self.service.verify_manifest(manifest, verify_files_on_nas=True)
        self.assertTrue(ver["ok"])
        self.assertEqual(ver["verified_count"], 1)

        fresh_db = self.root / "recovered" / "media_tiering.db"
        fresh_store = MediaTieringStore(fresh_db)
        fresh_service = MediaTieringService(
            store=fresh_store,
            ssd_root=self.ssd_root,
            nas_root=self.nas_root,
            nas_availability_provider=lambda: True,
        )
        restored_count = fresh_service.restore_from_manifest(manifest)
        self.assertEqual(restored_count, 1)
        recovered_asset = fresh_service.get_asset(asset.asset_id)
        self.assertEqual(recovered_asset.content_sha256, asset.content_sha256)
        self.assertEqual(recovered_asset.timecodes, asset.timecodes)

    def test_08_http_api_end_to_end(self) -> None:
        app = create_app(self.service)
        client = TestClient(app)

        payload = b"http-api-e2e-photo-payload"
        sha = _sha256(payload)

        # 1. Preflight -> new
        r_pre = client.post(
            "/api/v1/media/ingest/preflight",
            json={
                "imported_by_host": "MacBook Pro 14",
                "items": [{"client_ref": "c1", "filename": "a.jpg", "content_sha256": sha, "size_bytes": len(payload)}],
            },
        )
        self.assertEqual(r_pre.status_code, 200)
        self.assertEqual(r_pre.json()["results"][0]["status"], "new")

        # 2. Create session + upload chunk + commit
        r_sess = client.post(
            "/api/v1/media/ingest/sessions",
            json={
                "content_sha256": sha,
                "expected_size_bytes": len(payload),
                "filename": "a.jpg",
                "media_type": "photo",
                "device_source": "Sony A7C II",
                "imported_by_host": "MacBook Pro 14",
            },
        )
        self.assertEqual(r_sess.status_code, 200)
        ing_id = r_sess.json()["session"]["ingest_id"]

        r_chunk = client.patch(f"/api/v1/media/ingest/sessions/{ing_id}/chunk?offset=0", content=payload)
        self.assertEqual(r_chunk.status_code, 200)

        r_commit = client.post(f"/api/v1/media/ingest/sessions/{ing_id}/commit")
        self.assertEqual(r_commit.status_code, 200)
        asset_id = r_commit.json()["asset"]["asset_id"]

        # 3. Release endpoint blocked by default safety lock -> 403
        r_rel = client.post("/api/v1/media/archive/release")
        self.assertEqual(r_rel.status_code, 403)

        # 4. Storage paused -> 507
        self.ssd_used = int(self.ssd_total * 0.94)
        r_full = client.post(
            "/api/v1/media/ingest/sessions",
            json={
                "content_sha256": _sha256(b"other"),
                "expected_size_bytes": 5,
                "filename": "b.jpg",
                "media_type": "photo",
                "device_source": "iPhone 16 Pro",
                "imported_by_host": "iPhone 16 Pro",
            },
        )
        self.assertEqual(r_full.status_code, 507)
        self.assertEqual(r_full.json()["detail"]["code"], "STORAGE_PAUSED")

        # 5. Catalog still queryable while NAS offline
        r_cat = client.get("/api/v1/media/catalog?q=SHIBUYA")
        self.assertEqual(r_cat.status_code, 200)
        self.assertEqual(r_cat.json()["assets"][0]["asset_id"], asset_id)


if __name__ == "__main__":
    unittest.main()
