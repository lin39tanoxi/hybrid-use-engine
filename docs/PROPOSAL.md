# 课题 5.2 开题 Proposal：高速高精度桌面与浏览器混合执行引擎

> **赛事**：魔搭 AI 公开赛 2027（AIHT2027） · 方向五 Personal Agent · 课题 5.2  
> **交付形态**：可独立安装的轻量 **MCP Server + Python SDK**（MIT 协议，同步开源至 GitHub 与魔搭社区并互链，支持直接接入 Linger 及主流 Personal/Coding Agent）  
> **目标平台**：**Windows 10/11 优先**（基于 Windows UIA + 最小权限 CDP，预留 macOS AX 适配接口以保证跨端架构兼容）

## 1. 三层混合感知与执行路由（Hybrid Routing）
- **L1 结构化高速层**：浏览器最小权限 CDP/DOM（含 Shadow DOM 穿透）+ Windows UIA Pattern；编译为 24K 小模型友好的紧凑快照（≤ 2.4K Tokens）并支持批量宏动作。
- **L2 稀疏局部视觉层**：仅在结构化失效或命中 `<canvas>` / 自绘控件盲区时，裁剪局部 ROI 区域调用轻量 VLM Grounding，避免全屏截图导致的延迟与 Token 爆炸。
- **L3 校验与安全护栏层**：关键写操作结果校验（防假成功）+ 窗口焦点隔离 + HITL 人工接管（遇到 CAPTCHA、支付、不可逆删除、OTP 时暂停并交由用户确认）。

## 2. Phase 1 本地沙盒评测基准与验收指标
- 本地离线可复现沙盒（多步表单、Flaky 假成功写校验陷阱、Shadow DOM 异步筛选表、Canvas 自绘盲区、阻塞弹窗、CAPTCHA/支付/删除 HITL 门禁）+ Windows 桌面 UIA 混合任务。
- 统一度量：任务通过率（≥ 90%）、LLM 交互轮次、Token 消耗、端到端耗时、写校验重试率、人工接管准确率，保留全量 JSONL 原始日志。
