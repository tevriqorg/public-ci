import Foundation
import SwiftUI

@MainActor
public final class AIBOXMediaStore: ObservableObject {
    @Published public var assets: [MediaAsset] = []
    @Published public var storageStatus: StorageStatusSnapshot?
    @Published public var searchQuery: String = ""
    @Published public var lastBannerMessage: String?
    @Published public var isLoading: Bool = false

    public let client: AIBOXMediaClient
    public let currentDeviceName: String

    public init(serverURL: URL, currentDeviceName: String) {
        self.client = AIBOXMediaClient(baseURL: serverURL)
        self.currentDeviceName = currentDeviceName
    }

    public func refreshAll() async {
        isLoading = true
        defer { isLoading = false }
        do {
            async let fetchedAssets = client.listCatalog(query: searchQuery)
            async let fetchedStatus = client.getStorageStatus()
            self.assets = try await fetchedAssets
            self.storageStatus = try await fetchedStatus
            self.lastBannerMessage = nil
        } catch {
            self.lastBannerMessage = error.localizedDescription
        }
    }

    public func enqueueRetrieval(for asset: MediaAsset) async {
        do {
            _ = try await client.enqueueRetrieval(assetId: asset.assetId, requestedBy: currentDeviceName)
            self.lastBannerMessage = "已加入取回队列，NAS 下次上线后自动缓存至 Mac mini SSD"
            await refreshAll()
        } catch {
            self.lastBannerMessage = error.localizedDescription
        }
    }

    public func updateRetention(days: Int) async {
        do {
            _ = try await client.updatePolicy(retentionDays: days)
            await refreshAll()
        } catch {
            self.lastBannerMessage = error.localizedDescription
        }
    }

    /// Computes strict #14 3-state dot (normal = .none, never shows green dots).
    public func syncDot(for asset: MediaAsset, localOriginalExists: Bool) -> ThumbnailSyncDot {
        let isLocalDevice = asset.deviceSource == currentDeviceName
        if isLocalDevice {
            return .none // Once in server catalog, local original reached center
        } else {
            return localOriginalExists ? .none : .pending
        }
    }
}
