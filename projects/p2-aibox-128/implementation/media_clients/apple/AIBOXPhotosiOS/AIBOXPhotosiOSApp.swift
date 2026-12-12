import AIBOXMediaKit
import SwiftUI
import UIKit

@main
struct AIBOXPhotosiOSApp: App {
    @StateObject private var store: AIBOXMediaStore
    @StateObject private var syncEngine: PhotoKitSyncEngine

    init() {
        let serverURLString = ProcessInfo.processInfo.environment["AIBOX_MEDIA_URL"]
            ?? UserDefaults.standard.string(forKey: "aibox_media_server_url")
            ?? "http://127.0.0.1:8088"
        let serverURL = URL(string: serverURLString) ?? URL(string: "http://127.0.0.1:8088")!
        let deviceName = UIDevice.current.name

        let sharedStore = AIBOXMediaStore(serverURL: serverURL, currentDeviceName: deviceName)
        _store = StateObject(wrappedValue: sharedStore)
        _syncEngine = StateObject(wrappedValue: PhotoKitSyncEngine(store: sharedStore))
    }

    var body: some Scene {
        WindowGroup {
            iOSLibraryView()
                .environmentObject(store)
                .environmentObject(syncEngine)
                .task {
                    await store.refreshAll()
                    await syncEngine.requestAuthorizationAndScan()
                }
        }
    }
}
