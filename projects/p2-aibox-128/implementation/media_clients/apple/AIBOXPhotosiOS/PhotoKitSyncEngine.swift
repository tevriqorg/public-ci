import AIBOXMediaKit
import Foundation
import Network
import Photos
import SwiftUI
import UIKit

/// Native PhotoKit incremental sync engine for iOS.
/// - Photos: auto-upload over HTTPS to Mac mini Staging.
/// - Videos: prioritize Wi-Fi / non-expensive network for original upload (waiting for Wi-Fi keeps Cloud icon green).
/// - Safety Lock: NEVER auto-deletes local phone originals; local deletion is strictly manual by the user.
@MainActor
final class PhotoKitSyncEngine: ObservableObject {
    @Published var authorizationStatus: PHAuthorizationStatus = .notDetermined
    @Published var isOnUnmeteredNetwork: Bool = true
    @Published var isSyncing: Bool = false
    @Published var pendingUploadCount: Int = 0
    @Published var failedUploadAssetIds: Set<String> = []
    @Published var waitingForWiFiVideoCount: Int = 0
    @Published var lastSyncError: String?

    private let store: AIBOXMediaStore
    private let pathMonitor = NWPathMonitor()
    private let monitorQueue = DispatchQueue(label: "org.tevriq.aibox.network-monitor")

    init(store: AIBOXMediaStore) {
        self.store = store
        startNetworkMonitor()
    }

    deinit {
        pathMonitor.cancel()
    }

    private func startNetworkMonitor() {
        pathMonitor.pathUpdateHandler = { [weak self] path in
            let unmetered = path.status == .satisfied && !path.isExpensive && !path.isConstrained
            Task { @MainActor in
                self?.isOnUnmeteredNetwork = unmetered
            }
        }
        pathMonitor.start(queue: monitorQueue)
    }

    func requestAuthorizationAndScan() async {
        let status = await PHPhotoLibrary.requestAuthorization(for: .readWrite)
        self.authorizationStatus = status
        guard status == .authorized || status == .limited else { return }
        await syncRecentAssets(limit: 40)
    }

    /// Scans recent local PhotoKit assets, preflight-dedups via SHA-256, and uploads only new originals.
    /// Never invokes PHAssetChangeRequest.deleteAssets.
    func syncRecentAssets(limit: Int = 40) async {
        guard !isSyncing else { return }
        isSyncing = true
        lastSyncError = nil
        waitingForWiFiVideoCount = 0
        defer { isSyncing = false }

        let fetchOptions = PHFetchOptions()
        fetchOptions.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
        fetchOptions.fetchLimit = limit
        let results = PHAsset.fetchAssets(with: fetchOptions)

        var assetsToInspect: [PHAsset] = []
        results.enumerateObjects { asset, _, _ in
            assetsToInspect.append(asset)
        }
        pendingUploadCount = assetsToInspect.count

        let isoFormatter = ISO8601DateFormatter()
        let deviceName = UIDevice.current.name

        for phAsset in assetsToInspect {
            let isVideo = phAsset.mediaType == .video
            if isVideo && !isOnUnmeteredNetwork {
                // Videos defer original upload until Wi-Fi; normal behavior, not a red error.
                waitingForWiFiVideoCount += 1
                pendingUploadCount = max(0, pendingUploadCount - 1)
                continue
            }

            do {
                guard let tempURL = try await exportPrimaryResourceToTempFile(asset: phAsset) else {
                    pendingUploadCount = max(0, pendingUploadCount - 1)
                    continue
                }
                defer { try? FileManager.default.removeItem(at: tempURL) }

                let (sha256, sizeBytes) = try SHA256Hasher.hashFile(at: tempURL)
                let preflight = try await store.client.preflightDedup(
                    importedByHost: deviceName,
                    items: [
                        PreflightItemPayload(
                            clientRef: phAsset.localIdentifier,
                            filename: tempURL.lastPathComponent,
                            contentSHA256: sha256,
                            sizeBytes: sizeBytes
                        )
                    ]
                )

                if preflight.first?.status == "new" {
                    let capturedAt = phAsset.creationDate.map { isoFormatter.string(from: $0) }
                    _ = try await store.client.uploadFileResumable(
                        fileURL: tempURL,
                        mediaType: isVideo ? "video" : "photo",
                        deviceSource: deviceName,
                        importedByHost: deviceName,
                        capturedAt: capturedAt
                    )
                }

                failedUploadAssetIds.remove(phAsset.localIdentifier)
                pendingUploadCount = max(0, pendingUploadCount - 1)
            } catch let error as AIBOXMediaError {
                if case .storagePaused(let msg) = error {
                    // Fail-closed: SSD reached pause watermark (e.g. 90%), stop uploading immediately.
                    lastSyncError = "Mac mini SSD 已达暂停水位，已安全暂停接收：\(msg)"
                    break
                }
                failedUploadAssetIds.insert(phAsset.localIdentifier)
                lastSyncError = error.localizedDescription
            } catch {
                failedUploadAssetIds.insert(phAsset.localIdentifier)
                lastSyncError = error.localizedDescription
            }
        }

        await store.refreshAll()
    }

    private func exportPrimaryResourceToTempFile(asset: PHAsset) async throws -> URL? {
        let resources = PHAssetResource.assetResources(for: asset)
        let preferredTypes: [PHAssetResourceType] = asset.mediaType == .video
            ? [.video, .fullSizeVideo]
            : [.photo, .fullSizePhoto]

        guard let resource = resources.first(where: { preferredTypes.contains($0.type) }) ?? resources.first else {
            return nil
        }

        let safeFilename = resource.originalFilename.isEmpty
            ? "\(UUID().uuidString).dat"
            : resource.originalFilename
        let tempURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("aibox_sync_\(UUID().uuidString)_\(safeFilename)")

        let options = PHAssetResourceRequestOptions()
        options.isNetworkAccessAllowed = true

        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            PHAssetResourceManager.default().writeData(for: resource, toFile: tempURL, options: options) { error in
                if let error {
                    continuation.resume(throwing: error)
                } else {
                    continuation.resume(returning: ())
                }
            }
        }
        return tempURL
    }
}
