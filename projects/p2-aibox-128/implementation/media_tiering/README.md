# Media Gallery & Tiered Storage Core (`implementation/media_tiering`)

对应 **P2-AIBOX Issue #128**（Proposed / Candidate）的 Phase 1 服务端参考实现与契约验证层。

## 模块划分

- `models.py`：核心数据模型（`MediaAsset`、`IngestSessionRecord`、`StoragePolicy`、`RetrievalTask`、`CloudHealthSummary` 等）。
- `store.py`：SQLite（WAL 模式）持久化目录与策略状态，支持归档清单导出与空库灾备恢复。
- `service.py`：`MediaTieringService`，完整实现：
  - 多台 Mac SD 卡跨机 SHA-256 去重预检；
  - 断点续传 Staging 写入、容量暂停水位保护（绝不虚报同步成功）与可插拔分析器钩子（WeKnora / MP4 Special Processor）；
  - 按需 NAS 可用性检测、增量幂等归档、字节 + SHA-256 校验与离线防误删；
  - 唯一原件释放安全锁（默认关闭破坏性自动清理，且必须同时满足归档校验 + 独立备份验证 + 非固定保留 + 超出保留窗口）；
  - 按需取回队列（离线入队，NAS 上线后自动取回至 SSD 缓存并校验 SHA-256）。
- `api.py`：FastAPI HTTP 路由层（对应 `schemas/media-tiering/API_CONTRACT.md`），供 Mac / iOS / Android 客户端统一接入。

## 运行测试

```bash
python3 -m unittest discover -s tests/issue128 -v
```
