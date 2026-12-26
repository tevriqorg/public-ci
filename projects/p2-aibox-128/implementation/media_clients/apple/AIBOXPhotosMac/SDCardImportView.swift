import AIBOXMediaKit
import SwiftUI

/// Strictly mirrors macOS Apple Photos SD Card Import: only "新项目" and "已导入" sections + two top-right buttons.
struct SDCardImportView: View {
    @EnvironmentObject private var store: AIBOXMediaStore
    @EnvironmentObject private var scanner: SDCardScanner
    let volume: DetectedSDVolume

    @State private var cameraSourceName: String = "Sony A7C II"

    private var newItems: [SDMediaCandidate] {
        scanner.candidates.filter { $0.alreadyImportedBy == nil }
    }

    private var importedItems: [SDMediaCandidate] {
        scanner.candidates.filter { $0.alreadyImportedBy != nil }
    }

    private var selectedNewCount: Int {
        newItems.filter(\.isSelected).count
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                if let progress = scanner.importProgressText {
                    HStack(spacing: 8) {
                        ProgressView().controlSize(.small)
                        Text(progress).font(.caption).foregroundStyle(.secondary)
                    }
                }

                // Section 1: New Items
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("新项目").font(.headline)
                        Text("\(newItems.count) 个项目").font(.subheadline).foregroundStyle(.secondary)
                        Spacer()
                    }
                    Divider()

                    if newItems.isEmpty {
                        Text("存储卡内没有未导入的新素材。")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                            .padding(.vertical, 20)
                    } else {
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 150, maximum: 200), spacing: 12)], spacing: 12) {
                            ForEach(newItems) { item in
                                SDItemCard(item: item, isDuplicate: false)
                                    .onTapGesture {
                                        if let idx = scanner.candidates.firstIndex(where: { $0.id == item.id }) {
                                            scanner.candidates[idx].isSelected.toggle()
                                        }
                                    }
                            }
                        }
                    }
                }

                // Section 2: Already Imported (Cross-Mac SHA-256 Dedup)
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("已导入").font(.headline).foregroundStyle(.secondary)
                        Text("\(importedItems.count) 个项目 · 跨机 SHA-256 去重").font(.subheadline).foregroundStyle(.secondary)
                        Spacer()
                    }
                    Divider()

                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 150, maximum: 200), spacing: 12)], spacing: 12) {
                        ForEach(importedItems) { item in
                            SDItemCard(item: item, isDuplicate: true)
                        }
                    }
                    .opacity(0.68)
                }
            }
            .padding(20)
        }
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                Button("导入所选项目 (\(selectedNewCount))") {
                    Task {
                        await scanner.importCandidates(allNew: false, cameraName: cameraSourceName, using: store)
                    }
                }
                .disabled(selectedNewCount == 0 || scanner.isImporting)

                Button("导入所有新项目 (\(newItems.count))") {
                    Task {
                        await scanner.importCandidates(allNew: true, cameraName: cameraSourceName, using: store)
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(newItems.isEmpty || scanner.isImporting)
            }
        }
        .task(id: volume.id) {
            await scanner.scanVolume(volume, using: store)
        }
    }
}

private struct SDItemCard: View {
    let item: SDMediaCandidate
    let isDuplicate: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ZStack(alignment: .topLeading) {
                RoundedRectangle(cornerRadius: 8)
                    .fill(Color.secondary.opacity(0.14))
                    .aspectRatio(1, contentMode: .fit)
                    .overlay {
                        Image(systemName: item.mediaType == "video" ? "video.fill" : "photo")
                            .font(.title2)
                            .foregroundStyle(.secondary)
                    }

                if isDuplicate {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundStyle(.green)
                        .padding(8)
                } else {
                    Image(systemName: item.isSelected ? "checkmark.circle.fill" : "circle")
                        .foregroundStyle(item.isSelected ? Color.accentColor : Color.white)
                        .padding(8)
                }
            }
            .overlay(
                RoundedRectangle(cornerRadius: 8)
                    .stroke(!isDuplicate && item.isSelected ? Color.accentColor : Color.clear, lineWidth: 2.5)
            )

            Text(item.filename)
                .font(.caption)
                .fontWeight(.medium)
                .lineLimit(1)
            Text(isDuplicate ? "已由 \(item.alreadyImportedBy ?? "其他电脑") 导入" : ByteCountFormatter.string(fromByteCount: item.sizeBytes, countStyle: .file))
                .font(.caption2)
                .foregroundStyle(.secondary)
                .lineLimit(1)
        }
    }
}
