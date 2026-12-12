import Foundation

public enum AIBOXMediaError: LocalizedError, Sendable {
    case invalidResponse
    case storagePaused(String)
    case safetyLockBlocked(String)
    case integrityFailed(String)
    case serverError(Int, String)

    public var errorDescription: String? {
        switch self {
        case .invalidResponse:
            return "服务端响应格式无效"
        case .storagePaused(let msg):
            return "在线 SSD 已达暂停水位，已安全暂停接收：\(msg)"
        case .safetyLockBlocked(let msg):
            return "安全锁拦截：\(msg)"
        case .integrityFailed(let msg):
            return "SHA-256 完整性校验失败：\(msg)"
        case .serverError(let code, let msg):
            return "服务端错误 (\(code))：\(msg)"
        }
    }
}

public actor AIBOXMediaClient {
    public let baseURL: URL
    private let session: URLSession
    private let chunkSize = 2 * 1024 * 1024 // 2 MiB resumable chunks

    public init(baseURL: URL, session: URLSession = .shared) {
        self.baseURL = baseURL
        self.session = session
    }

    // MARK: - 1. Multi-Mac / Cross-device Preflight Dedup

    private struct PreflightBody: Encodable {
        let imported_by_host: String
        let items: [PreflightItemPayload]
    }

    private struct PreflightResponse: Decodable {
        let results: [PreflightResultItem]
    }

    public func preflightDedup(
        importedByHost: String,
        items: [PreflightItemPayload]
    ) async throws -> [PreflightResultItem] {
        let body = PreflightBody(imported_by_host: importedByHost, items: items)
        let resp: PreflightResponse = try await requestJSON(
            path: "/api/v1/media/ingest/preflight",
            method: "POST",
            body: body
        )
        return resp.results
    }

    // MARK: - 2. Resumable File Upload (IngestSession -> Staging -> Analysis)

    private struct CreateIngestBody: Encodable {
        let content_sha256: String
        let expected_size_bytes: Int64
        let filename: String
        let media_type: String
        let device_source: String
        let imported_by_host: String
        let captured_at: String?
        let location: String
    }

    private struct CreateIngestResponse: Decodable {
        let session: IngestSessionRecord
        let deduplicated: Bool
        let asset: MediaAsset?
    }

    private struct CommitResponse: Decodable {
        let asset: MediaAsset
    }

    public func uploadFileResumable(
        fileURL: URL,
        mediaType: String,
        deviceSource: String,
        importedByHost: String,
        capturedAt: String? = nil,
        location: String = "",
        onProgress: (@Sendable (Double) -> Void)? = nil
    ) async throws -> MediaAsset {
        let (sha256, sizeBytes) = try SHA256Hasher.hashFile(at: fileURL)
        let createBody = CreateIngestBody(
            content_sha256: sha256,
            expected_size_bytes: sizeBytes,
            filename: fileURL.lastPathComponent,
            media_type: mediaType,
            device_source: deviceSource,
            imported_by_host: importedByHost,
            captured_at: capturedAt,
            location: location
        )

        let created: CreateIngestResponse = try await requestJSON(
            path: "/api/v1/media/ingest/sessions",
            method: "POST",
            body: createBody
        )
        if created.deduplicated, let existing = created.asset {
            onProgress?(1.0)
            return existing
        }

        let ingestId = created.session.ingestId
        var offset = created.session.receivedBytes
        let handle = try FileHandle(forReadingFrom: fileURL)
        defer { try? handle.close() }

        while offset < sizeBytes {
            try handle.seek(toOffset: UInt64(offset))
            guard let chunk = try handle.read(upToCount: chunkSize), !chunk.isEmpty else {
                break
            }
            var comps = URLComponents(url: baseURL.appendingPathComponent("/api/v1/media/ingest/sessions/\(ingestId)/chunk"), resolvingAgainstBaseURL: false)!
            comps.queryItems = [URLQueryItem(name: "offset", value: String(offset))]
            var req = URLRequest(url: comps.url!)
            req.httpMethod = "PATCH"
            req.httpBody = chunk
            req.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")

            let (data, resp) = try await session.data(for: req)
            try validateHTTP(resp, data: data)
            offset += Int64(chunk.count)
            onProgress?(sizeBytes > 0 ? Double(offset) / Double(sizeBytes) : 1.0)
        }

        let committed: CommitResponse = try await requestJSON(
            path: "/api/v1/media/ingest/sessions/\(ingestId)/commit",
            method: "POST",
            body: Optional<String>.none
        )
        onProgress?(1.0)
        return committed.asset
    }

    // MARK: - 3. Catalog & Storage Status

    private struct CatalogResponse: Decodable {
        let assets: [MediaAsset]
    }

    public func listCatalog(
        query: String = "",
        device: String? = nil,
        mediaType: String? = nil
    ) async throws -> [MediaAsset] {
        var comps = URLComponents(url: baseURL.appendingPathComponent("/api/v1/media/catalog"), resolvingAgainstBaseURL: false)!
        var qItems: [URLQueryItem] = []
        if !query.isEmpty { qItems.append(URLQueryItem(name: "q", value: query)) }
        if let device { qItems.append(URLQueryItem(name: "device", value: device)) }
        if let mediaType { qItems.append(URLQueryItem(name: "media_type", value: mediaType)) }
        if !qItems.isEmpty { comps.queryItems = qItems }

        let (data, resp) = try await session.data(from: comps.url!)
        try validateHTTP(resp, data: data)
        return try JSONDecoder().decode(CatalogResponse.self, from: data).assets
    }

    public func getStorageStatus() async throws -> StorageStatusSnapshot {
        let url = baseURL.appendingPathComponent("/api/v1/media/storage/status")
        let (data, resp) = try await session.data(from: url)
        try validateHTTP(resp, data: data)
        return try JSONDecoder().decode(StorageStatusSnapshot.self, from: data)
    }

    private struct UpdatePolicyBody: Encodable {
        let retention_days: Int?
        let warn_watermark_pct: Double?
        let pause_watermark_pct: Double?
    }

    private struct UpdatePolicyResponse: Decodable {
        let policy: StoragePolicy
    }

    public func updatePolicy(
        retentionDays: Int? = nil,
        warnWatermarkPct: Double? = nil,
        pauseWatermarkPct: Double? = nil
    ) async throws -> StoragePolicy {
        let body = UpdatePolicyBody(
            retention_days: retentionDays,
            warn_watermark_pct: warnWatermarkPct,
            pause_watermark_pct: pauseWatermarkPct
        )
        let resp: UpdatePolicyResponse = try await requestJSON(
            path: "/api/v1/media/storage/policy",
            method: "PATCH",
            body: body
        )
        return resp.policy
    }

    // MARK: - 4. On-demand Retrieval Queue

    private struct EnqueueBody: Encodable {
        let asset_id: String
        let requested_by: String
    }

    private struct EnqueueResponse: Decodable {
        let task: RetrievalTask
    }

    public func enqueueRetrieval(assetId: String, requestedBy: String) async throws -> RetrievalTask {
        let resp: EnqueueResponse = try await requestJSON(
            path: "/api/v1/media/retrieval/queue",
            method: "POST",
            body: EnqueueBody(asset_id: assetId, requested_by: requestedBy)
        )
        return resp.task
    }

    // MARK: - Helpers

    private func requestJSON<B: Encodable, R: Decodable>(
        path: String,
        method: String,
        body: B?
    ) async throws -> R {
        var req = URLRequest(url: baseURL.appendingPathComponent(path))
        req.httpMethod = method
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let body {
            req.httpBody = try JSONEncoder().encode(body)
        }
        let (data, resp) = try await session.data(for: req)
        try validateHTTP(resp, data: data)
        return try JSONDecoder().decode(R.self, from: data)
    }

    private func validateHTTP(_ response: URLResponse, data: Data) throws {
        guard let http = response as? HTTPURLResponse else {
            throw AIBOXMediaError.invalidResponse
        }
        guard (200..<300).contains(http.statusCode) else {
            let text = String(data: data, encoding: .utf8) ?? ""
            if http.statusCode == 507 { throw AIBOXMediaError.storagePaused(text) }
            if http.statusCode == 403 { throw AIBOXMediaError.safetyLockBlocked(text) }
            if http.statusCode == 422 { throw AIBOXMediaError.integrityFailed(text) }
            throw AIBOXMediaError.serverError(http.statusCode, text)
        }
    }
}
