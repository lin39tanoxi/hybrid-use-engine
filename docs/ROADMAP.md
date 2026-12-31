# Hybrid-Use Engine 深度打磨路线图（对齐 Linger & AIHT2027 课题 5.2）

> 目标：直击开源 Personal Agent（Linger）在消费级 PC 与 24K 小模型场景下的真实工程痛点，冲击课题 5.2 Best Team 与总决赛。

## 迭代规划

### v0.1（已完成 — 初筛 MVP）
- 三层混合执行骨架（L1 紧凑快照 + 批量动作 / L2 Canvas 稀疏 ROI 视觉 / L3 写校验 + 基础 HITL）
- 零依赖标准 MCP Server（JSON-RPC 2.0 stdio）
- 8 题本地沙盒基准与 Baseline 对比（通过率 37.5% → 100%，Token -85.3%）

### v0.2（当前攻坚 — 直击 Linger 5 大真痛点）
1. **最小权限 CDP 策略护栏 (`cdp_policy.py`)**：对标 `linger/apps/chrome-extension/src/cdp-policy.ts`，封禁跨源 Cookie/Storage/Extensions/SystemInfo/Tracing 与 `file://`/`chrome://` 特权导航。
2. **E4 级负向安全与提示词注入防御 (`safety.py`)**：覆盖 Prompt Injection（N2）、草稿保护（N1）、CAPTCHA（N4）、SSO 登录墙（N5）、Prod/Staging 误操作拦截（N8）。
3. **24K 增量 Diff 快照 + DOM 稳定等待 (`snapshot.py` & `browser_backend.py`)**：保持静态前缀稳定以提升本地 24K 模型 KV Prefix 命中率；自动等待 DOM 静默期根治 `wait_timing` 假成功。
4. **L2 稀疏视觉标尺网格 + OpenAI-Compatible 轻量 VLM Grounding 适配器**：支持本地 `llama-server` / PolyStrata / 阿里云百炼 Qwen-VL。
5. **真·Windows UIA 无焦点 Pattern 写入/触发 + 焦点漂移监控 (`desktop_backend.py`)**：附原生 WinForms 桌面测试夹具，实测跨桌面/网页双向协作且零抢占前台焦点。
6. **评测基准扩容（16+ 题）+ 8 桶失败归因 & Wilson 置信区间 (`benchmarks/taxonomy.py`)**：对齐 Linger `real-app-eval` 评测标准，输出消融对比实验。

### v0.5（1 月中下旬 — 真实 24K 小模型端到端闭环）
- 接入真实 24K 上下文小模型（如 Qwen 本地量化 / API）驱动自然语言任务全闭环
- 统计真实 `cache_n / prompt_n` KV Prefix 命中率与 `pass@1` / `pass^3`
- 补齐 24–30 题基准（含复杂富文本编辑器、文件上传/下载、多窗口并行）

### v1.0（2 月 – 3 月上旬 — 框架横评、Linger 集成与交付）
- 与 `browser-use` / 纯视觉截屏基线 / Linger 原版完成同模型同硬件横评
- 完成 Linger MCP 工具接入适配与端到端演示视频录制
- 输出完整技术架构与评测报告（附全量原始 JSONL 日志与一键复现脚本）
