from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

from .models import PreflightItem
from .service import (
    ArchiveIntegrityError,
    MediaTieringError,
    MediaTieringService,
    SafetyLockError,
    StoragePausedError,
)


class PreflightItemPayload(BaseModel):
    client_ref: str
    filename: str
    content_sha256: str
    size_bytes: int


class PreflightRequest(BaseModel):
    imported_by_host: str
    items: list[PreflightItemPayload]


class CreateIngestRequest(BaseModel):
    content_sha256: str
    expected_size_bytes: int
    filename: str
    media_type: str = "photo"
    device_source: str
    imported_by_host: str
    captured_at: str | None = None
    location: str = ""


class UpdatePolicyRequest(BaseModel):
    retention_days: int | None = None
    warn_watermark_pct: float | None = None
    pause_watermark_pct: float | None = None
    destructive_auto_cleanup_authorized: bool | None = None
    nas_stale_days: int | None = None


class EnqueueRetrievalRequest(BaseModel):
    asset_id: str
    requested_by: str = "client"


def create_app(service: MediaTieringService) -> FastAPI:
    app = FastAPI(title="P2 AIBOX Media Gallery & Tiered Storage API", version="0.1.0-candidate")

    @app.post("/api/v1/media/ingest/preflight")
    def preflight(req: PreflightRequest) -> dict[str, Any]:
        items = [
            PreflightItem(
                client_ref=i.client_ref,
                filename=i.filename,
                content_sha256=i.content_sha256,
                size_bytes=i.size_bytes,
            )
            for i in req.items
        ]
        results = service.preflight_dedup(items)
        return {"imported_by_host": req.imported_by_host, "results": [r.to_dict() for r in results]}

    @app.post("/api/v1/media/ingest/sessions")
    def create_ingest(req: CreateIngestRequest) -> dict[str, Any]:
        try:
            session, existing = service.create_or_resume_ingest(
                content_sha256=req.content_sha256,
                expected_size_bytes=req.expected_size_bytes,
                filename=req.filename,
                media_type=req.media_type,
                device_source=req.device_source,
                imported_by_host=req.imported_by_host,
                captured_at=req.captured_at,
                location=req.location,
            )
        except StoragePausedError as exc:
            raise HTTPException(status_code=507, detail={"code": "STORAGE_PAUSED", "message": str(exc)})
        return {
            "session": session.to_dict(),
            "deduplicated": existing is not None,
            "asset": existing.to_dict() if existing else None,
        }

    @app.patch("/api/v1/media/ingest/sessions/{ingest_id}/chunk")
    async def upload_chunk(ingest_id: str, request: Request, offset: int = Query(..., ge=0)) -> dict[str, Any]:
        body = await request.body()
        try:
            rec = service.append_chunk(ingest_id, offset, body)
        except StoragePausedError as exc:
            raise HTTPException(status_code=507, detail={"code": "STORAGE_PAUSED", "message": str(exc)})
        except MediaTieringError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        return {"session": rec.to_dict()}

    @app.post("/api/v1/media/ingest/sessions/{ingest_id}/commit")
    def commit_ingest(ingest_id: str) -> dict[str, Any]:
        try:
            asset = service.commit_ingest(ingest_id)
        except ArchiveIntegrityError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except MediaTieringError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {"asset": asset.to_dict()}

    @app.get("/api/v1/media/catalog")
    def list_catalog(
        q: str = "",
        device: str | None = None,
        media_type: str | None = None,
        server_tier: str | None = None,
    ) -> dict[str, Any]:
        assets = service.list_catalog(
            query=q, device=device, media_type=media_type, server_tier=server_tier
        )
        return {"count": len(assets), "assets": [a.to_dict() for a in assets]}

    @app.get("/api/v1/media/assets/{asset_id}")
    def get_asset(asset_id: str) -> dict[str, Any]:
        asset = service.get_asset(asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail="Asset not found")
        return {"asset": asset.to_dict()}

    @app.get("/api/v1/media/storage/status")
    def storage_status() -> dict[str, Any]:
        return service.get_storage_status().to_dict()

    @app.patch("/api/v1/media/storage/policy")
    def update_policy(req: UpdatePolicyRequest) -> dict[str, Any]:
        try:
            policy = service.update_policy(
                retention_days=req.retention_days,
                warn_watermark_pct=req.warn_watermark_pct,
                pause_watermark_pct=req.pause_watermark_pct,
                destructive_auto_cleanup_authorized=req.destructive_auto_cleanup_authorized,
                nas_stale_days=req.nas_stale_days,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"policy": policy.to_dict()}

    @app.post("/api/v1/media/archive/sync")
    def archive_sync() -> dict[str, Any]:
        return service.sync_to_nas().to_dict()

    @app.post("/api/v1/media/archive/release")
    def archive_release() -> dict[str, Any]:
        try:
            return service.release_online_originals().to_dict()
        except SafetyLockError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.post("/api/v1/media/retrieval/queue")
    def enqueue_retrieval(req: EnqueueRetrievalRequest) -> dict[str, Any]:
        try:
            task = service.enqueue_retrieval(req.asset_id, requested_by=req.requested_by)
        except MediaTieringError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"task": task.to_dict()}

    @app.post("/api/v1/media/retrieval/process")
    def process_retrieval() -> dict[str, Any]:
        tasks = service.process_retrieval_queue()
        return {"processed": [t.to_dict() for t in tasks]}

    @app.get("/api/v1/media/archive/manifest")
    def export_manifest() -> dict[str, Any]:
        return service.export_manifest()

    @app.post("/api/v1/media/archive/verify")
    def verify_manifest() -> dict[str, Any]:
        manifest = service.export_manifest()
        return service.verify_manifest(manifest)

    return app
