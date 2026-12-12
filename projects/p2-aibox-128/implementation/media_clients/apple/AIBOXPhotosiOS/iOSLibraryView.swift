import AIBOXMediaKit
import SwiftUI

/// Native iOS Photos-style edge-to-edge timeline view.
/// Strictly adheres to #14 minimal thumbnail semantics:
/// - Bottom-left: non-local device badge only ("☁ DeviceName")
/// - Bottom-right: 3-state dot only (none = normal, amber = pending/preview-only, red = failed; never green dots)
/// - Top-right: global Cloud health icon (Green = healthy, including normal NAS offline or video waiting Wi-Fi; Red = error/stale/SSD paused)
struct iOSLibraryView: View {
    @EnvironmentObject private var store: AIBOXMediaStore
    @EnvironmentObject private var syncEngine: PhotoKitSyncEngine

    @State private var selectedAsset: MediaAsset?
    @State private var showStorageSheet = false

    private let columns = Array(repeating: GridItem(.flexible(), spacing: 2), count: 3)

    private var isCloudHealthy: Bool {
        let serverHealthy = store.storageStatus?.cloudHealth.healthy ?? true
        let localHasFailure = !syncEngine.failedUploadAssetIds.isEmpty || syncEngine.lastSyncError != nil
        return serverHealthy && !localHasFailure
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                if let banner = syncEngine.lastSyncError ?? store.lastBannerMessage {
                    HStack(spacing: 8) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .foregroundStyle(.red)
                        Text(banner)
                            .font(.caption)
                            .foregroundStyle(.primary)
                        Spacer()
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(Color.red.opacity(0.10))
                }

                if store.assets.isEmpty && !store.isLoading {
                    ContentUnavailableView(
                        "图库暂无内容",
                        systemImage: "photo.on.rectangle.angled",
                        description: Text("拍摄新照片或在 Mac 导入 SD 卡后，内容会自动同步到此处。")
                    )
                    .padding(.top, 80)
                } else {
                    LazyVGrid(columns: columns, spacing: 2) {
                        ForEach(store.assets) { asset in
                            iOSPhotoGridCell(
                                asset: asset,
                                isLocalDevice: asset.deviceSource == store.currentDeviceName,
                                dot: computeDot(for: asset)
                            )
                            .onTapGesture {
                                selectedAsset = asset
                            }
                        }
                    }
                }
            }
            .navigationTitle("图库")
            .navigationBarTitleDisplayMode(.large)
            .searchable(
                text: $store.searchQuery,
                placement: .navigationBarDrawer(displayMode: .always),
                prompt: "搜索照片、文字 OCR、视频时间码或事件"
            )
            .onSubmit(of: .search) {
                Task { await store.refreshAll() }
            }
            .onChange(of: store.searchQuery) { _, newValue in
                if newValue.isEmpty {
                    Task { await store.refreshAll() }
                }
            }
            .refreshable {
                await store.refreshAll()
                await syncEngine.syncRecentAssets()
            }
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        showStorageSheet = true
                    } label: {
                        Image(systemName: isCloudHealthy ? "icloud.fill" : "exclamationmark.icloud.fill")
                            .foregroundStyle(isCloudHealthy ? .green : .red)
                            .accessibilityLabel(isCloudHealthy ? "云同步健康" : "云同步异常")
                    }
                }
            }
            .fullScreenCover(item: $selectedAsset) { asset in
                iOSDetailView(asset: asset)
                    .environmentObject(store)
            }
            .sheet(isPresented: $showStorageSheet) {
                iOSStorageSyncSheet()
                    .environmentObject(store)
                    .environmentObject(syncEngine)
                    .presentationDetents([.medium, .large])
            }
        }
    }

    private func computeDot(for asset: MediaAsset) -> ThumbnailSyncDot {
        if syncEngine.failedUploadAssetIds.contains(asset.assetId) {
            return .failed
        }
        return store.syncDot(for: asset, localOriginalExists: asset.deviceSource == store.currentDeviceName)
    }
}

private struct iOSPhotoGridCell: View {
    let asset: MediaAsset
    let isLocalDevice: Bool
    let dot: ThumbnailSyncDot

    var body: some View {
        ZStack {
            Rectangle()
                .fill(Color(uiColor: .secondarySystemBackground))
                .aspectRatio(1, contentMode: .fit)
                .overlay {
                    VStack(spacing: 4) {
                        Image(systemName: asset.isVideo ? "video.fill" : "photo.fill")
                            .font(.title3)
                            .foregroundStyle(.secondary)
                        Text(asset.filename)
                            .font(.system(size: 9))
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                            .padding(.horizontal, 6)
                    }
                }

            // Bottom overlay: strict #14 restrained corner semantics
            VStack {
                if asset.isVideo {
                    HStack {
                        Spacer()
                        Image(systemName: "play.fill")
                            .font(.system(size: 10))
                            .foregroundStyle(.white)
                            .shadow(radius: 2)
                            .padding(5)
                    }
                }
                Spacer()
                HStack(alignment: .bottom) {
                    if !isLocalDevice {
                        HStack(spacing: 2) {
                            Image(systemName: "icloud")
                                .font(.system(size: 8))
                            Text(asset.deviceSource)
                                .font(.system(size: 8, weight: .medium))
                                .lineLimit(1)
                        }
                        .foregroundStyle(.white)
                        .padding(.horizontal, 4)
                        .padding(.vertical, 2)
                        .background(.black.opacity(0.45), in: Capsule())
                    }
                    Spacer()
                    switch dot {
                    case .none:
                        EmptyView()
                    case .pending:
                        Circle()
                            .fill(Color.orange)
                            .frame(width: 7, height: 7)
                            .overlay(Circle().stroke(.white, lineWidth: 1))
                    case .failed:
                        Circle()
                            .fill(Color.red)
                            .frame(width: 7, height: 7)
                            .overlay(Circle().stroke(.white, lineWidth: 1))
                    }
                }
                .padding(5)
            }
        }
        .clipped()
    }
}

private struct iOSStorageSyncSheet: View {
    @EnvironmentObject private var store: AIBOXMediaStore
    @EnvironmentObject private var syncEngine: PhotoKitSyncEngine
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                if let status = store.storageStatus {
                    Section("Mac mini 在线 SSD") {
                        VStack(alignment: .leading, spacing: 8) {
                            HStack {
                                Text("已用 \(String(format: "%.1f%%", status.ssdUsedPct))")
                                    .font(.headline)
                                Spacer()
                                Text(status.ssdPaused ? "已达暂停水位" : (status.ssdWarning ? "接近警戒水位" : "健康"))
                                    .font(.caption)
                                    .foregroundStyle(status.ssdPaused ? .red : (status.ssdWarning ? .orange : .green))
                            }
                            ProgressView(value: min(status.ssdUsedPct / 100.0, 1.0))
                                .tint(status.ssdPaused ? .red : (status.ssdWarning ? .orange : .blue))
                            Text("警戒水位 \(Int(status.policy.warnWatermarkPct))% · 暂停接收水位 \(Int(status.policy.pauseWatermarkPct))% · 保留窗口 \(status.policy.retentionDays) 天")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        .padding(.vertical, 4)
                    }

                    Section("按需归档 NAS（Raw Once）") {
                        LabeledContent("NAS 状态") {
                            Text(status.nasOnline ? "在线" : (status.nasStale ? "长期离线告警" : "正常离线"))
                                .foregroundStyle(status.nasStale ? .red : .secondary)
                        }
                        LabeledContent("已校验归档原件", value: "\(status.archivedVerifiedAssets) / \(status.totalAssets)")
                        LabeledContent("待取回原件队列", value: "\(status.pendingRetrievalTasks) 项")
                    }

                    Section("本机同步与安全红线") {
                        LabeledContent("当前网络", value: syncEngine.isOnUnmeteredNetwork ? "Wi-Fi / 非计费" : "蜂窝网络（视频原件等待 Wi-Fi）")
                        LabeledContent("手机原件策略", value: "默认保留（仅手动清理）")
                        LabeledContent("自动释放唯一原件", value: status.policy.destructiveAutoCleanupAuthorized ? "已授权" : "默认锁定关闭")
                    }
                } else {
                    Text("正在读取 Mac mini 分层存储状态...")
                        .foregroundStyle(.secondary)
                }
            }
            .navigationTitle("同步与分层存储")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("完成") { dismiss() }
                }
            }
        }
    }
}
