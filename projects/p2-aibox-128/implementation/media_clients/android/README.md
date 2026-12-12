# AIBOX Photos — Android Native Client (Kotlin + Jetpack Compose)

对应 Issue: `tevriqorg/P2-AIBOX#128`（Phase 3 候选实现，沿用 Apple Photos 极简克制设计语言并以原生 Material 3 实现）。

## 模块结构

- `data/Models.kt`：与 `schemas/media-tiering/API_CONTRACT.md` 对应的 Kotlinx Serialization 模型及 `#14` 三态角标定义
- `data/Sha256Hasher.kt`：1 MiB 有界内存流式 `ContentResolver` SHA-256 校验器
- `data/AiboxMediaClient.kt`：基于 OkHttp + Coroutines 的并发客户端（支持跨机 preflight 去重、2 MiB 断点续传分片上传、HTTP `507/403/422` 语义映射与按需取回队列）
- `sync/MediaStoreSyncWorker.kt`：基于 `MediaStore` + `WorkManager` 的增量同步后台任务（视频原件自动等待非计费 Wi-Fi、安全锁绝不调用 `ContentResolver.delete`）
- `ui/LibraryScreen.kt`：满屏 3 列时间轴网格 + AIBOX 语义/OCR/时间码搜索框 + 右上角绿/红云状态图标 + 严格 `#14` 角标 + 二级同步与分层存储抽屉
- `ui/DetailScreen.kt`：沉浸式黑底大图页 + 上滑/点 `i` 弹出信息卡片（AIBOX 知识理解 + 正交分层状态）+ 按需 NAS 离线取回确认框

## 在 Android Studio / 命令行编译

1. 启动 Phase 1 服务端（默认端口 `8088`，模拟器访问宿主机默认已指向 `http://10.0.2.2:8088`）。
2. 直接使用 Android Studio 打开 `implementation/media_clients/android/` 目录，或命令行传入 Mac mini 地址编译：

```bash
cd implementation/media_clients/android
gradle assembleDebug -PAIBOX_MEDIA_URL=http://<mac-mini-ip-or-tailscale>:8088
```
