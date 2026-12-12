package org.tevriq.aibox.photos.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class PreflightItemPayload(
    @SerialName("client_ref") val clientRef: String,
    val filename: String,
    @SerialName("content_sha256") val contentSha256: String,
    @SerialName("size_bytes") val sizeBytes: Long
)

@Serializable
data class PreflightResultItem(
    @SerialName("client_ref") val clientRef: String,
    val status: String, // "new" | "duplicate"
    @SerialName("asset_id") val assetId: String? = null,
    @SerialName("first_imported_by") val firstImportedBy: String? = null
)

@Serializable
data class VideoTimecode(
    val ts: String,
    val desc: String
)

@Serializable
data class MediaAsset(
    @SerialName("asset_id") val assetId: String,
    @SerialName("content_sha256") val contentSha256: String,
    val filename: String,
    @SerialName("media_type") val mediaType: String, // "photo" | "video"
    @SerialName("size_bytes") val sizeBytes: Long,
    @SerialName("device_source") val deviceSource: String,
    @SerialName("imported_by_host") val importedByHost: String,
    @SerialName("captured_at") val capturedAt: String,
    val location: String = "",
    @SerialName("staging_path") val stagingPath: String? = null,
    @SerialName("archive_path") val archivePath: String? = null,
    @SerialName("retrieved_cache_path") val retrievedCachePath: String? = null,
    @SerialName("server_tier") val serverTier: String,
    @SerialName("archive_verified") val archiveVerified: Boolean = false,
    @SerialName("backup_verified") val backupVerified: Boolean = false,
    val pinned: Boolean = false,
    @SerialName("ocr_text") val ocrText: String = "",
    @SerialName("ai_summary") val aiSummary: String = "",
    val timecodes: List<VideoTimecode> = emptyList(),
    @SerialName("graphiti_event") val graphitiEvent: String = "",
    val albums: List<String> = emptyList(),
    val tags: List<String> = emptyList()
) {
    val isVideo: Boolean get() = mediaType == "video"
    val isArchivedOnly: Boolean get() = serverTier == "nas_archived"

    fun formattedSize(): String {
        val mb = sizeBytes / (1024.0 * 1024.0)
        return if (mb >= 1024.0) {
            String.format("%.2f GB", mb / 1024.0)
        } else if (mb >= 1.0) {
            String.format("%.1f MB", mb)
        } else {
            String.format("%.0f KB", sizeBytes / 1024.0)
        }
    }
}

@Serializable
data class IngestSessionRecord(
    @SerialName("ingest_id") val ingestId: String,
    @SerialName("content_sha256") val contentSha256: String,
    @SerialName("expected_size_bytes") val expectedSizeBytes: Long,
    @SerialName("received_bytes") val receivedBytes: Long,
    val status: String,
    @SerialName("asset_id") val assetId: String? = null
)

@Serializable
data class CloudHealthSummary(
    val healthy: Boolean,
    val color: String, // "green" | "red"
    val issues: List<String> = emptyList()
)

@Serializable
data class StoragePolicy(
    @SerialName("retention_days") val retentionDays: Int,
    @SerialName("warn_watermark_pct") val warnWatermarkPct: Double,
    @SerialName("pause_watermark_pct") val pauseWatermarkPct: Double,
    @SerialName("destructive_auto_cleanup_authorized") val destructiveAutoCleanupAuthorized: Boolean,
    @SerialName("nas_stale_days") val nasStaleDays: Int,
    @SerialName("nas_last_verified_at") val nasLastVerifiedAt: String? = null
)

@Serializable
data class StorageStatusSnapshot(
    @SerialName("cloud_health") val cloudHealth: CloudHealthSummary,
    @SerialName("ssd_total_bytes") val ssdTotalBytes: Long,
    @SerialName("ssd_used_bytes") val ssdUsedBytes: Long,
    @SerialName("ssd_used_pct") val ssdUsedPct: Double,
    @SerialName("ssd_warning") val ssdWarning: Boolean,
    @SerialName("ssd_paused") val ssdPaused: Boolean,
    @SerialName("nas_online") val nasOnline: Boolean,
    @SerialName("nas_stale") val nasStale: Boolean,
    val policy: StoragePolicy,
    @SerialName("total_assets") val totalAssets: Int,
    @SerialName("archived_verified_assets") val archivedVerifiedAssets: Int,
    @SerialName("pending_retrieval_tasks") val pendingRetrievalTasks: Int
)

@Serializable
data class RetrievalTask(
    @SerialName("task_id") val taskId: String,
    @SerialName("asset_id") val assetId: String,
    @SerialName("requested_by") val requestedBy: String,
    val status: String,
    @SerialName("cached_path") val cachedPath: String? = null,
    val error: String? = null
)

/**
 * Strict #14 bottom-right 3-state dot semantics (normal = NONE; never green dots or clocks).
 */
enum class ThumbnailSyncDot {
    NONE,
    PENDING, // Amber dot: local uploading or non-local preview only
    FAILED   // Red dot: upload/download failed
}
