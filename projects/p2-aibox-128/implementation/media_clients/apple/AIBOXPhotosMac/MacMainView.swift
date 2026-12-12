import AIBOXMediaKit
import SwiftUI

enum MacSidebarItem: Hashable {
    case library
    case videos
    case recentImports
    case duplicates
    case sdVolume(DetectedSDVolume)
}

/// 1:1 Apple Photos macOS dual-column layout: frosted sidebar + clean grid + floating ⌘I HUD.
struct MacMainView: View {
    @EnvironmentObject private var store: AIBOXMediaStore
    @EnvironmentObject private var scanner: SDCardScanner
    @Binding var showInfoHUD: Bool

    @State private var selection: MacSidebarItem = .library
    @State private var selectedAssetId: String?
    @State private var showStorageSheet = false

    private var selectedAsset: MediaAsset? {
        store.assets.first(where: { $0.id == selectedAssetId }) ?? store.assets.first
    }

    var body: some View {
        NavigationSplitView {
            List(selection: $selection) {
                Section("照片") {
                    Label("图库", systemImage: "photo.on.rectangle.angled")
                        .tag(MacSidebarItem.library)
                    Label("视频", systemImage: "video")
                        .tag(MacSidebarItem.videos)
                    Label("最近导入", systemImage: "clock")
                        .tag(MacSidebarItem.recentImports)
                    Label("重复项", systemImage: "square.on.square")
                        .tag(MacSidebarItem.duplicates)
                }

                if !scanner.detectedVolumes.isEmpty {
                    Section("设备") {
                        ForEach(scanner.detectedVolumes) { vol in
                            Label(vol.displayName, systemImage: "sdcard")
                                .tag(MacSidebarItem.sdVolume(vol))
                        }
                    }
                }
            }
            .listStyle(.sidebar)
            .navigationSplitViewColumnWidth(min: 200, ideal: 220, max: 260)
        } detail: {
            ZStack(alignment: .topTrailing) {
                switch selection {
                case .sdVolume(let vol):
                    SDCardImportView(volume: vol)
                case .library, .videos, .recentImports, .duplicates:
                    libraryGridView
                }

                if showInfoHUD, let asset = selectedAsset, !isViewingSDCard {
                    MacInfoHUDView(asset: asset, isPresented: $showInfoHUD)
                        .padding(16)
                        .transition(.opacity.combined(with: .move(edge: .top)))
                }
            }
            .toolbar {
                ToolbarItemGroup(placement: .automatic) {
                    if !isViewingSDCard {
                        Button {
                            withAnimation(.easeOut(duration: 0.16)) {
                                showInfoHUD.toggle()
                            }
                        } label: {
                            Image(systemName: showInfoHUD ? "info.circle.fill" : "info.circle")
                        }
                        .help("显示/隐藏信息浮窗 (⌘I)")
                    }

                    Button {
                        showStorageSheet = true
                    } label: {
                        let healthy = store.storageStatus?.cloudHealth.healthy ?? true
                        Image(systemName: healthy ? "icloud" : "exclamationmark.icloud")
                            .foregroundStyle(healthy ? Color.green : Color.red)
                    }
                    .help("同步与分层存储中心")
                }
            }
            .searchable(text: $store.searchQuery, prompt: "搜索地点、OCR 文字或视频时间码")
            .onChange(of: store.searchQuery) { _, _ in
                Task { await store.refreshAll() }
            }
            .sheet(isPresented: $showStorageSheet) {
                StorageSyncSheetView()
                    .environmentObject(store)
                    .frame(minWidth: 520, minHeight: 540)
            }
        }
    }

    private var isViewingSDCard: Bool {
        if case .sdVolume = selection { return true }
        return false
    }

    private var filteredAssets: [MediaAsset] {
        switch selection {
        case .videos:
            return store.assets.filter(\.isVideo)
        default:
            return store.assets
        }
    }

    private var libraryGridView: some View {
        ScrollView {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 150, maximum: 220), spacing: 6)], spacing: 6) {
                ForEach(filteredAssets) { asset in
                    MacAssetTile(
                        asset: asset,
                        isSelected: asset.id == selectedAssetId,
                        dot: store.syncDot(for: asset, localOriginalExists: asset.stagingPath != nil)
                    )
                    .onTapGesture {
                        selectedAssetId = asset.id
                    }
                }
            }
            .padding(16)
        }
        .background(Color(nsColor: .windowBackgroundColor))
    }
}

private struct MacAssetTile: View {
    let asset: MediaAsset
    let isSelected: Bool
    let dot: ThumbnailSyncDot

    var body: some View {
        ZStack(alignment: .bottomLeading) {
            RoundedRectangle(cornerRadius: 6)
                .fill(Color.secondary.opacity(0.14))
                .aspectRatio(1, contentMode: .fit)
                .overlay {
                    Image(systemName: asset.isVideo ? "video.fill" : "photo")
                        .font(.title2)
                        .foregroundStyle(.secondary)
                }

            HStack {
                if !asset.deviceSource.isEmpty {
                    Label(asset.deviceSource, systemImage: "icloud")
                        .font(.caption2)
                        .lineLimit(1)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(.ultraThinMaterial, in: Capsule())
                }
                Spacer()
                if dot == .pending {
                    Circle().fill(Color.orange).frame(width: 8, height: 8)
                } else if dot == .failed {
                    Circle().fill(Color.red).frame(width: 8, height: 8)
                }
            }
            .padding(6)
        }
        .overlay(
            RoundedRectangle(cornerRadius: 6)
                .stroke(isSelected ? Color.accentColor : Color.clear, lineWidth: 3)
        )
    }
}
