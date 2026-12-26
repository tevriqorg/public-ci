import AIBOXMediaKit
import SwiftUI

/// Floating Apple Photos-style ⌘I Info HUD showing AIBOX AI knowledge and tiered storage location.
struct MacInfoHUDView: View {
    @EnvironmentObject private var store: AIBOXMediaStore
    let asset: MediaAsset
    @Binding var isPresented: Bool

    private var nasOnline: Bool {
        store.storageStatus?.nasOnline ?? false
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(asset.filename).font(.headline).lineLimit(1)
                    Text("\(asset.capturedAt) · \(asset.location)")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                Button {
                    isPresented = false
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)
            }

            Divider()

            // AIBOX Knowledge (WeKnora + MP4 Special Processor + Graphiti)
            VStack(alignment: .leading, spacing: 6) {
                Label("AIBOX 知识理解", systemImage: "sparkles")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundStyle(.indigo)

                Text(asset.aiSummary.isEmpty ? "等待后台分析" : asset.aiSummary)
                    .font(.caption)
                    .foregroundStyle(.primary)

                if !asset.ocrText.isEmpty {
                    Text("OCR：\(asset.ocrText)")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }

                ForEach(asset.timecodes, id: \.self) { tc in
                    HStack(alignment: .top, spacing: 6) {
                        Text(tc.ts).font(.caption2.monospaced()).foregroundStyle(.indigo)
                        Text(tc.desc).font(.caption2)
                    }
                }
            }
            .padding(10)
            .background(Color.indigo.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))

            // Tiered Storage Location
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text("导入来源").font(.caption).foregroundStyle(.secondary)
                    Spacer()
                    Text(asset.importedByHost).font(.caption)
                }
                HStack {
                    Text("存储分层").font(.caption).foregroundStyle(.secondary)
                    Spacer()
                    Text(asset.isArchivedOnly ? (nasOnline ? "按需 NAS（在线）" : "按需 NAS（离线）") : "Mac mini 在线 SSD")
                        .font(.caption)
                        .fontWeight(.medium)
                        .foregroundStyle(asset.isArchivedOnly && !nasOnline ? .orange : .green)
                }
            }

            if asset.isArchivedOnly && !nasOnline {
                Button("归档离线 · 加入取回队列") {
                    Task { await store.enqueueRetrieval(for: asset) }
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.small)
                .frame(maxWidth: .infinity)
            }
        }
        .padding(14)
        .frame(width: 300)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14))
        .shadow(color: .black.opacity(0.18), radius: 20, y: 8)
    }
}

/// Secondary Sync & Tiered Storage center shared between macOS sheet and iOS tab.
struct StorageSyncSheetView: View {
    @EnvironmentObject private var store: AIBOXMediaStore
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                if let st = store.storageStatus {
                    Section("同步健康") {
                        Label(
                            st.cloudHealth.healthy ? "同步系统健康（NAS 离线不影响浏览与搜索）" : st.cloudHealth.issues.joined(separator: "；"),
                            systemImage: st.cloudHealth.healthy ? "checkmark.icloud.fill" : "exclamationmark.icloud.fill"
                        )
                        .foregroundStyle(st.cloudHealth.healthy ? .green : .red)
                    }

                    Section("在线层 · Mac mini SSD") {
                        ProgressView(value: min(1.0, st.ssdUsedPct / 100.0))
                            .tint(st.ssdPaused ? .red : st.ssdWarning ? .orange : .accentColor)
                        LabeledContent("已用比例", value: String(format: "%.1f%%", st.ssdUsedPct))
                        LabeledContent("近期保留窗口", value: "\(st.policy.retentionDays) 天")
                        LabeledContent("警戒 / 暂停水位", value: "\(Int(st.policy.warnWatermarkPct))% / \(Int(st.policy.pauseWatermarkPct))%")
                    }

                    Section("归档层 · 按需 NAS（Raw Once）") {
                        LabeledContent("当前状态", value: st.nasOnline ? "在线" : "离线（正常 · 非删除）")
                        LabeledContent("已校验归档原件", value: "\(st.archivedVerifiedAssets) / \(st.totalAssets)")
                        LabeledContent("待取回队列", value: "\(st.pendingRetrievalTasks) 项")
                    }

                    Section("不可逾越的安全锁") {
                        LabeledContent("归档与独立备份校验前禁删唯一原件", value: "已锁定")
                        LabeledContent("NAS 离线 / 挂载失败不触发删除", value: "已锁定")
                        LabeledContent("手机原件默认保留（仅手动清理）", value: "已锁定")
                        LabeledContent("破坏性自动清理", value: st.policy.destructiveAutoCleanupAuthorized ? "已授权" : "默认关闭")
                    }
                } else {
                    ProgressView("正在读取 AIBOX 存储状态…")
                }
            }
            .formStyle(.grouped)
            .navigationTitle("同步与分层存储")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("完成") { dismiss() }
                }
            }
        }
    }
}
