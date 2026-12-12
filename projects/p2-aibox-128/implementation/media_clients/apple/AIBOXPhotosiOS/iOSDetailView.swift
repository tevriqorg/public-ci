import AIBOXMediaKit
import SwiftUI

/// Immersive iOS Photos-style detail view with swipe-up / button-triggered native Info sheet
/// showing AIBOX OCR / MP4 timecodes / Graphiti event and orthogonal tiered storage controls.
struct iOSDetailView: View {
    @EnvironmentObject private var store: AIBOXMediaStore
    @Environment(\.dismiss) private var dismiss

    let asset: MediaAsset

    @State private var showInfoSheet = false
    @State private var showRetrieveSheet = false

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()

            VStack {
                // Top bar
                HStack {
                    Button {
                        dismiss()
                    } label: {
                        Image(systemName: "chevron.left")
                            .font(.headline)
                            .foregroundStyle(.white)
                            .padding(10)
                            .background(.ultraThinMaterial, in: Circle())
                    }

                    Spacer()

                    VStack(spacing: 2) {
                        Text(asset.location.isEmpty ? asset.deviceSource : asset.location)
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(.white)
                        Text(asset.capturedAt)
                            .font(.caption2)
                            .foregroundStyle(.white.opacity(0.75))
                    }

                    Spacer()
                    Color.clear.frame(width: 36, height: 36)
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)

                Spacer()

                // Immersive media preview surface
                VStack(spacing: 14) {
                    Image(systemName: asset.isVideo ? "play.rectangle.fill" : "photo.fill")
                        .font(.system(size: 76))
                        .foregroundStyle(.white.opacity(0.85))
                    Text(asset.filename)
                        .font(.headline)
                        .foregroundStyle(.white)
                    if asset.isArchivedOnly {
                        Label("高清预览在线 · 原件归档于按需 NAS", systemImage: "externaldrive.badge.icloud")
                            .font(.caption)
                            .foregroundStyle(.white.opacity(0.85))
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(.white.opacity(0.14), in: Capsule())
                    }
                }
                .padding()

                Spacer()

                // Bottom iOS Photos action bar
                HStack(spacing: 40) {
                    Button {
                        if asset.isArchivedOnly {
                            showRetrieveSheet = true
                        }
                    } label: {
                        VStack(spacing: 4) {
                            Image(systemName: asset.isArchivedOnly ? "arrow.down.circle" : "checkmark.circle")
                                .font(.title3)
                            Text(asset.isArchivedOnly ? "取回原件" : "原件在线")
                                .font(.caption2)
                        }
                        .foregroundStyle(.white)
                    }

                    Button {
                        showInfoSheet = true
                    } label: {
                        VStack(spacing: 4) {
                            Image(systemName: "info.circle")
                                .font(.title3)
                            Text("信息")
                                .font(.caption2)
                        }
                        .foregroundStyle(.white)
                    }

                    Button {
                        showInfoSheet = true
                    } label: {
                        VStack(spacing: 4) {
                            Image(systemName: asset.pinned ? "pin.fill" : "pin")
                                .font(.title3)
                            Text(asset.pinned ? "已固定" : "固定在线")
                                .font(.caption2)
                        }
                        .foregroundStyle(asset.pinned ? .yellow : .white)
                    }
                }
                .padding(.vertical, 14)
                .frame(maxWidth: .infinity)
                .background(.ultraThinMaterial)
            }
        }
        .gesture(
            DragGesture(minimumDistance: 30)
                .onEnded { value in
                    if value.translation.height < -45 {
                        showInfoSheet = true
                    }
                }
        )
        .sheet(isPresented: $showInfoSheet) {
            iOSAssetInfoSheet(asset: asset, onRequestRetrieve: {
                showInfoSheet = false
                showRetrieveSheet = true
            })
            .presentationDetents([.medium, .large])
        }
        .confirmationDialog(
            "归档原件暂离线（非删除事件）",
            isPresented: $showRetrieveSheet,
            titleVisibility: .visible
        ) {
            Button("加入取回队列（NAS 上线后自动缓存至 SSD）") {
                Task { await store.enqueueRetrieval(for: asset) }
            }
            Button("取消", role: .cancel) {}
        } message: {
            Text("该原件已通过 SHA-256 校验安全归档至按需 NAS，当前可正常查看高清预览与 AIBOX 知识摘要。")
        }
    }
}

private struct iOSAssetInfoSheet: View {
    let asset: MediaAsset
    let onRequestRetrieve: () -> Void

    var body: some View {
        NavigationStack {
            List {
                Section("文件与来源") {
                    LabeledContent("文件名", value: asset.filename)
                    LabeledContent("大小", value: asset.formattedSize)
                    LabeledContent("拍摄/来源设备", value: asset.deviceSource)
                    LabeledContent("导入主机", value: asset.importedByHost)
                    if !asset.location.isEmpty {
                        LabeledContent("地点", value: asset.location)
                    }
                }

                Section("分层存储状态（正交视图）") {
                    LabeledContent("在线 SSD 层") {
                        Text(tierDisplayName(asset.serverTier))
                            .foregroundStyle(asset.isArchivedOnly ? .orange : .green)
                    }
                    LabeledContent("按需 NAS 归档") {
                        Text(asset.archiveVerified ? "已 SHA-256 校验归档" : "待 NAS 上线增量归档")
                            .foregroundStyle(asset.archiveVerified ? .green : .secondary)
                    }
                    if asset.isArchivedOnly {
                        Button("加入按需取回队列") {
                            onRequestRetrieve()
                        }
                    }
                }

                Section("AIBOX 知识理解") {
                    if !asset.aiSummary.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("语义摘要")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Text(asset.aiSummary)
                                .font(.subheadline)
                        }
                    }
                    if !asset.ocrText.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("WeKnora OCR")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Text(asset.ocrText)
                                .font(.subheadline)
                        }
                    }
                    if !asset.timecodes.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            Text("MP4 时间码语义片段")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            ForEach(asset.timecodes, id: \.self) { tc in
                                HStack(alignment: .top, spacing: 8) {
                                    Text(tc.ts)
                                        .font(.caption.monospacedDigit())
                                        .foregroundStyle(.blue)
                                    Text(tc.desc)
                                        .font(.subheadline)
                                }
                            }
                        }
                    }
                    if !asset.graphitiEvent.isEmpty {
                        LabeledContent("Graphiti 关联事件", value: asset.graphitiEvent)
                    }
                }
            }
            .navigationTitle("照片信息")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private func tierDisplayName(_ tier: String) -> String {
        switch tier {
        case "ssd_recent": return "Mac mini SSD（近期原件在线）"
        case "ssd_pending_archive": return "Mac mini SSD（待归档）"
        case "nas_archived": return "仅高清预览在线（原件在 NAS）"
        case "nas_retrieved_cache": return "Mac mini SSD（已从 NAS 取回缓存）"
        default: return tier
        }
    }
}
