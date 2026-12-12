import Foundation

public struct PreflightItemPayload: Codable, Sendable {
    public let clientRef: String
    public let filename: String
    public let contentSHA256: String
    public let sizeBytes: Int64

    enum CodingKeys: String, CodingKey {
        case clientRef = "client_ref"
        case filename
        case contentSHA256 = "content_sha256"
        case sizeBytes = "size_bytes"
    }

    public init(clientRef: String, filename: String, contentSHA256: String, sizeBytes: Int64) {
        self.clientRef = clientRef
        self.filename = filename
        self.contentSHA256 = contentSHA256
        self.sizeBytes = sizeBytes
    }
}

public struct PreflightResultItem: Codable, Sendable, Identifiable {
    public var id: String { clientRef }
    public let clientRef: String
    public let status: String // "new" | "duplicate"
    public let assetId: String?
    public let firstImportedBy: String?

    enum CodingKeys: String, CodingKey {
        case clientRef = "client_ref"
        case status
        case assetId = "asset_id"
        case firstImportedBy = "first_imported_by"
    }
}

public struct VideoTimecode: Codable, Sendable, Hashable {
    public let ts: String
    public let desc: String
}

public struct MediaAsset: Codable, Sendable, Identifiable, Hashable {
    public var id: String { assetId }
    public let assetId: String
    public let contentSHA256: String
    public let filename: String
    public let mediaType: String // "photo" | "video"
    public let sizeBytes: Int64
    public let deviceSource: String
    public let importedByHost: String
    public let capturedAt: String
    public let location: String
    public let stagingPath: String?
    public let archivePath: String?
    public let retrievedCachePath: String?
    public let serverTier: String // ssd_recent | ssd_pending_archive | nas_archived | nas_retrieved_cache
    public let archiveVerified: Bool
    public let backupVerified: Bool
    public let pinned: Bool
    public let ocrText: String
    public let aiSummary: String
    public let timecodes: [VideoTimecode]
    public let graphitiEvent: String
    public let albums: [String]
    public let tags: [String]

    enum CodingKeys: String, CodingKey {
        case assetId = "asset_id"
        case contentSHA256 = "content_sha256"
        case filename
        case mediaType = "media_type"
        case sizeBytes = "size_bytes"
        case deviceSource = "device_source"
        case importedByHost = "imported_by_host"
        case capturedAt = "captured_at"
        case location
        case stagingPath = "staging_path"
        case archivePath = "archive_path"
        case retrievedCachePath = "retrieved_cache_path"
        case serverTier = "server_tier"
        case archiveVerified = "archive_verified"
        case backupVerified = "backup_verified"
        case pinned
        case ocrText = "ocr_text"
        case aiSummary = "ai_summary"
        case timecodes
        case graphitiEvent = "graphiti_event"
        case albums
        case tags
    }

    public var isVideo: Bool { mediaType == "video" }
    public var isArchivedOnly: Bool { serverTier == "nas_archived" }
    public var formattedSize: String {
        ByteCountFormatter.string(fromByteCount: sizeBytes, countStyle: .file)
    }
}

public struct IngestSessionRecord: Codable, Sendable {
    public let ingestId: String
    public let contentSHA256: String
    public let expectedSizeBytes: Int64
    public let receivedBytes: Int64
    public let status: String
    public let assetId: String?

    enum CodingKeys: String, CodingKey {
        case ingestId = "ingest_id"
        case contentSHA256 = "content_sha256"
        case expectedSizeBytes = "expected_size_bytes"
        case receivedBytes = "received_bytes"
        case status
        case assetId = "asset_id"
    }
}

public struct CloudHealthSummary: Codable, Sendable {
    public let healthy: Bool
    public let color: String // "green" | "red"
    public let issues: [String]
}

public struct StoragePolicy: Codable, Sendable {
    public var retentionDays: Int
    public var warnWatermarkPct: Double
    public var pauseWatermarkPct: Double
    public var destructiveAutoCleanupAuthorized: Bool
    public var nasStaleDays: Int
    public var nasLastVerifiedAt: String?

    enum CodingKeys: String, CodingKey {
        case retentionDays = "retention_days"
        case warnWatermarkPct = "warn_watermark_pct"
        case pauseWatermarkPct = "pause_watermark_pct"
        case destructiveAutoCleanupAuthorized = "destructive_auto_cleanup_authorized"
        case nasStaleDays = "nas_stale_days"
        case nasLastVerifiedAt = "nas_last_verified_at"
    }
}

public struct StorageStatusSnapshot: Codable, Sendable {
    public let cloudHealth: CloudHealthSummary
    public let ssdTotalBytes: Int64
    public let ssdUsedBytes: Int64
    public let ssdUsedPct: Double
    public let ssdWarning: Bool
    public let ssdPaused: Bool
    public let nasOnline: Bool
    public let nasStale: Bool
    public let policy: StoragePolicy
    public let totalAssets: Int
    public let archivedVerifiedAssets: Int
    public let pendingRetrievalTasks: Int

    enum CodingKeys: String, CodingKey {
        case cloudHealth = "cloud_health"
        case ssdTotalBytes = "ssd_total_bytes"
        case ssdUsedBytes = "ssd_used_bytes"
        case ssdUsedPct = "ssd_used_pct"
        case ssdWarning = "ssd_warning"
        case ssdPaused = "ssd_paused"
        case nasOnline = "nas_online"
        case nasStale = "nas_stale"
        case policy
        case totalAssets = "total_assets"
        case archivedVerifiedAssets = "archived_verified_assets"
        case pendingRetrievalTasks = "pending_retrieval_tasks"
    }
}

public struct RetrievalTask: Codable, Sendable, Identifiable {
    public var id: String { taskId }
    public let taskId: String
    public let assetId: String
    public let requestedBy: String
    public let status: String // waiting | retrieving | cached | failed
    public let cachedPath: String?
    public let error: String?

    enum CodingKeys: String, CodingKey {
        case taskId = "task_id"
        case assetId = "asset_id"
        case requestedBy = "requested_by"
        case status
        case cachedPath = "cached_path"
        case error
    }
}

/// Strict #14 thumbnail bottom-right 3-state dot semantics (normal = none).
public enum ThumbnailSyncDot: Sendable {
    case none
    case pending   // Amber dot: local uploading OR non-local preview only
    case failed    // Red dot: upload/download failed
}
