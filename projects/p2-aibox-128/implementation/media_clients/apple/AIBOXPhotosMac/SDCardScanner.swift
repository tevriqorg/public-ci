import AIBOXMediaKit
import Foundation
import ImageCaptureCore

struct DetectedSDVolume: Identifiable, Hashable {
    var id: String { volumeURL.path }
    let displayName: String
    let volumeURL: URL
    let dcimURL: URL
}

struct SDMediaCandidate: Identifiable, Hashable {
    var id: String { fileURL.path }
    let fileURL: URL
    let filename: String
    let mediaType: String // "photo" | "video"
    let sizeBytes: Int64
    let sha256: String
    var alreadyImportedBy: String?
    var existingAssetId: String?
    var isSelected: Bool
}

/// Uses ImageCaptureCore + /Volumes/*/DCIM monitoring to detect camera SD cards on macOS.
@MainActor
final class SDCardScanner: NSObject, ObservableObject {
    @Published var detectedVolumes: [DetectedSDVolume] = []
    @Published var candidates: [SDMediaCandidate] = []
    @Published var isScanning: Bool = false
    @Published var isImporting: Bool = false
    @Published var importProgressText: String?

    private let browser = ICDeviceBrowser()
    private let supportedPhotoExts: Set<String> = ["jpg", "jpeg", "heic", "png", "arw", "dng", "cr3", "nef", "raf"]
    private let supportedVideoExts: Set<String> = ["mp4", "mov", "m4v"]

    func startMonitoring() {
        browser.delegate = self
        browser.browsedDeviceTypeMask = ICDeviceTypeMask(rawValue:
            ICDeviceTypeMask.camera.rawValue | ICDeviceLocationTypeMask.local.rawValue
        )!
        browser.start()
        refreshMountedDCIMVolumes()
    }

    func refreshMountedDCIMVolumes() {
        let fm = FileManager.default
        let keys: [URLResourceKey] = [.volumeNameKey, .volumeIsRemovableKey]
        guard let urls = fm.mountedVolumeURLs(includingResourceValuesForKeys: keys, options: [.skipHiddenVolumes]) else {
            return
        }
        var found: [DetectedSDVolume] = []
        for vol in urls {
            let dcim = vol.appendingPathComponent("DCIM")
            var isDir: ObjCBool = false
            if fm.fileExists(atPath: dcim.path, isDirectory: &isDir), isDir.boolValue {
                let name = (try? vol.resourceValues(forKeys: [.volumeNameKey]).volumeName) ?? vol.lastPathComponent
                found.append(DetectedSDVolume(displayName: name, volumeURL: vol, dcimURL: dcim))
            }
        }
        detectedVolumes = found
    }

    /// Scans SD card DCIM files, computes streaming SHA-256, and calls AIBOX preflight for cross-Mac dedup.
    func scanVolume(_ volume: DetectedSDVolume, using store: AIBOXMediaStore) async {
        isScanning = true
        defer { isScanning = false }

        let dcimURL = volume.dcimURL
        let photoExts = supportedPhotoExts
        let videoExts = supportedVideoExts

        let hashedItems: [(URL, String, Int64, String)] = await Task.detached(priority: .userInitiated) {
            let fm = FileManager.default
            guard let enumerator = fm.enumerator(
                at: dcimURL,
                includingPropertiesForKeys: [.isRegularFileKey],
                options: [.skipsHiddenFiles]
            ) else { return [] }

            var out: [(URL, String, Int64, String)] = []
            for case let fileURL as URL in enumerator {
                let ext = fileURL.pathExtension.lowercased()
                let mediaType: String
                if photoExts.contains(ext) {
                    mediaType = "photo"
                } else if videoExts.contains(ext) {
                    mediaType = "video"
                } else {
                    continue
                }
                if let (sha, size) = try? SHA256Hasher.hashFile(at: fileURL) {
                    out.append((fileURL, mediaType, size, sha))
                }
            }
            return out
        }.value

        let preflightPayloads = hashedItems.map { (url, _, size, sha) in
            PreflightItemPayload(
                clientRef: url.path,
                filename: url.lastPathComponent,
                contentSHA256: sha,
                sizeBytes: size
            )
        }

        let dedupMap: [String: PreflightResultItem]
        if let results = try? await store.client.preflightDedup(
            importedByHost: store.currentDeviceName,
            items: preflightPayloads
        ) {
            dedupMap = Dictionary(uniqueKeysWithValues: results.map { ($0.clientRef, $0) })
        } else {
            dedupMap = [:]
        }

        candidates = hashedItems.map { (url, mediaType, size, sha) in
            let match = dedupMap[url.path]
            let isDup = match?.status == "duplicate"
            return SDMediaCandidate(
                fileURL: url,
                filename: url.lastPathComponent,
                mediaType: mediaType,
                sizeBytes: size,
                sha256: sha,
                alreadyImportedBy: isDup ? (match?.firstImportedBy ?? "其他设备") : nil,
                existingAssetId: match?.assetId,
                isSelected: !isDup
            )
        }
    }

    func importCandidates(allNew: Bool, cameraName: String, using store: AIBOXMediaStore) async {
        let targets = candidates.filter { $0.alreadyImportedBy == nil && (allNew || $0.isSelected) }
        guard !targets.isEmpty, !isImporting else { return }

        isImporting = true
        defer {
            isImporting = false
            importProgressText = nil
        }

        for (index, item) in targets.enumerated() {
            importProgressText = "正在静默导入 \(index + 1)/\(targets.count)：\(item.filename)"
            do {
                let asset = try await store.client.uploadFileResumable(
                    fileURL: item.fileURL,
                    mediaType: item.mediaType,
                    deviceSource: cameraName,
                    importedByHost: store.currentDeviceName
                )
                if let idx = candidates.firstIndex(where: { $0.id == item.id }) {
                    candidates[idx].alreadyImportedBy = store.currentDeviceName
                    candidates[idx].existingAssetId = asset.assetId
                    candidates[idx].isSelected = false
                }
            } catch {
                store.lastBannerMessage = error.localizedDescription
                break
            }
        }
        await store.refreshAll()
    }
}

extension SDCardScanner: ICDeviceBrowserDelegate {
    nonisolated func deviceBrowser(_ browser: ICDeviceBrowser, didAdd device: ICDevice, moreComing: Bool) {
        Task { @MainActor in
            self.refreshMountedDCIMVolumes()
        }
    }

    nonisolated func deviceBrowser(_ browser: ICDeviceBrowser, didRemove device: ICDevice, moreGoing: Bool) {
        Task { @MainActor in
            self.refreshMountedDCIMVolumes()
        }
    }
}
