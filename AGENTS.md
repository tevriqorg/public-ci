# AGENTS — tevriqorg/public-ci

> 本仓库为 **Public** 受控公开 CI 快照与受保护签名构建仓库，受 **`tevriqorg/context`（C 仓库，分支 `main`）** 治理。

## 开工前必读（fresh-read）

1. `tevriqorg/context` 当前 `main` 的 [`governance/AI_MISTAKES.md`](https://github.com/tevriqorg/context/blob/main/governance/AI_MISTAKES.md)、[`AGENTS.md`](https://github.com/tevriqorg/context/blob/main/AGENTS.md)；
2. [`governance/RUNNER_POLICY.md`](https://github.com/tevriqorg/context/blob/main/governance/RUNNER_POLICY.md) §10（公开 CI 脱敏门禁）与 [`governance/SIGNING_POLICY.md`](https://github.com/tevriqorg/context/blob/main/governance/SIGNING_POLICY.md) §5（签名门禁）。

## 本仓库硬性安全红线

- **显式 allowlist 快照**：只允许同步经核准的目标源码、测试与构建配置，并记录 `SOURCE_REVISION`；禁止整仓镜像私有仓库。
- **同步前强制脱敏**：严禁包含任何密钥、令牌、签名文件、`.env`、真实姓名、私人邮箱、内网域名、真实 IP 拓扑或原始私人数据。
- **PR / 非 `main` 零 Secret**：`pull_request` 触发的工作流只允许无 Secret 的单元测试与 `unsigned` 构建校验。
- **签名构建受保护门禁**：正式签名 job 必须限定 `workflow_dispatch` + `refs/heads/main` + GitHub Protected `environment`（人工审批），构建后校验证书公钥 SHA-256 指纹。
- 面向人阅读的 Issue / PR / Commit 说明默认简体中文，并附 `By <AgentName>`（不追加到仓库文件正文末尾）。
