# AIBOX Photos — Apple Native Clients (macOS + iOS)

对应 Issue: `tevriqorg/P2-AIBOX#128`（Phase 2 候选实现，严格对标 Apple Photos 原生界面与交互）。

## 目录结构

- `AIBOXMediaKit/` — Swift Package（macOS 14+ / iOS 17+ 共享）
  - `Models.swift`：与 `schemas/media-tiering/API_CONTRACT.md` 一一对应的 Codable 模型与 `#14` 三态角标定义
  - `SHA256Hasher.swift`：1 MiB 有界内存流式 CryptoKit SHA-256 校验器
  - `AIBOXMediaClient.swift`：支持多机 preflight 去重、2 MiB 断点续传分片上传、HTTP `507/403/422` 语义映射的并发客户端
  - `AIBOXMediaStore.swift`：跨端共享的 `@MainActor ObservableObject` 状态层
- `AIBOXPhotosMac/` — macOS 原生客户端（SwiftUI + `ImageCaptureCore`）
  - `NavigationSplitView` 双栏结构（图库 / 视频 / 最近导入 / 重复项 + 设备 SD 卡）
  - `SDCardScanner.swift`：`ICDeviceBrowser` + `/Volumes/*/DCIM` 自动扫描与跨 Mac 全局 SHA-256 去重
  - `SDCardImportView.swift`：复刻苹果相册导入页（仅「新项目」与「已导入」两区，右上角仅「导入所有新项目 / 导入所选项目」）
  - `MacInfoHUDView.swift`：`⌘+I` 弹出式毛玻璃信息浮窗（AIBOX OCR / MP4 时间码 / Graphiti 事件 + 分层位置）与二级同步存储面板
- `AIBOXPhotosiOS/` — iOS 原生客户端（SwiftUI + `PhotoKit`）
  - `PhotoKitSyncEngine.swift`：增量扫描、Wi-Fi 视频原件门控、安全锁（绝不自动删除手机原件）
  - `iOSLibraryView.swift`：满屏 3 列时间轴网格 + AIBOX 语义搜索 + 极简 `#14` 角标 + 右上角绿/红云状态图标
  - `iOSDetailView.swift`：沉浸式大图页 + 上滑/点 `i` 弹出信息卡 + 按需 NAS 离线取回队列抽屉

## 在 Mac 上编译运行

1. 先在 Mac mini 或本机启动 Phase 1 服务端（默认端口 `8088`），详见 `implementation/media_tiering/README.md`。
2. 在 Mac 上生成并打开 Xcode 工程：

```bash
cd implementation/media_clients/apple
brew install xcodegen   # 如尚未安装
xcodegen generate
open AIBOXPhotos.xcodeproj
```

3. 如需指向 Mac mini 局域网/Tailscale 地址，可在 Xcode Scheme 的 Environment Variables 中设置：

```text
AIBOX_MEDIA_URL=http://<mac-mini-ip-or-tailscale>:8088
```
