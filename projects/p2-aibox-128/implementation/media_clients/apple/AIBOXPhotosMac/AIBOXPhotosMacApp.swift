import AIBOXMediaKit
import SwiftUI

@main
struct AIBOXPhotosMacApp: App {
    @StateObject private var store = AIBOXMediaStore(
        serverURL: URL(string: ProcessInfo.processInfo.environment["AIBOX_MEDIA_URL"] ?? "http://127.0.0.1:8790")!,
        currentDeviceName: Host.current().localizedName ?? "Mac"
    )
    @StateObject private var scanner = SDCardScanner()
    @State private var showInfoHUD = false

    var body: some Scene {
        WindowGroup("AIBOX 照片") {
            MacMainView(showInfoHUD: $showInfoHUD)
                .environmentObject(store)
                .environmentObject(scanner)
                .frame(minWidth: 960, minHeight: 640)
                .task {
                    scanner.startMonitoring()
                    await store.refreshAll()
                }
        }
        .windowStyle(.titleBar)
        .windowToolbarStyle(.unified)
        .commands {
            CommandGroup(after: .sidebar) {
                Button("显示/隐藏信息") {
                    showInfoHUD.toggle()
                }
                .keyboardShortcut("i", modifiers: .command)
            }
        }
    }
}
