# Hybrid-Use Engine

> **魔搭 AI 公开赛 2027（AIHT2027） · 方向五 Personal Agent · 课题 5.2**  
> 高速高精度桌面与浏览器混合执行引擎（Computer / Browser Use）

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

- **GitHub 开源仓库**：https://github.com/lin39tanoxi/hybrid-use-engine
- **魔搭社区（ModelScope）创空间**：https://modelscope.cn/studios/lin39tanoxi/hybrid-use-engine

## Phase 1 本地沙盒实测指标（Baseline vs Hybrid）

| 指标 | 传统逐步点击 Baseline | Hybrid-Use Engine | 提升 |
| :--- | :---: | :---: | :---: |
| 任务通过率（8 项全场景任务） | 37.5% (3/8) | **100.0% (8/8)** | **+62.5%** |
| LLM 交互轮次 | 17 轮 | **9 轮** | **-47.1%** |
| 估算 Token 消耗 | 6,040 | **886** | **-85.3%** |
| 稀疏 ROI 视觉兜底 / 写校验重试 | 0 / 0 | **1 次 / 1 次** | 精准盲区定位 & 拦截假成功 |

原始评测日志：[`benchmarks/results/latest_benchmark.jsonl`](benchmarks/results/latest_benchmark.jsonl)

## 核心特性

1. **L1 结构化高速层（面向 24K 小模型）**
   - 穿透 Open Shadow DOM、过滤隐藏噪声，编译成带短编号（`[e1]`, `[e2]`）的 **Token 预算受控紧凑快照**（默认 ≤ 2,400 Tokens）。
   - 支持 **批量宏动作（`execute_batch`）**，单轮 LLM 交互即可完成整张表单填报或弹窗关闭 + 导出。
2. **L2 稀疏局部视觉兜底（Sparse ROI Vision）**
   - 自动识别 `<canvas>` 等结构化盲区并标注 ROI 坐标；仅在必要时裁剪目标 ROI 区域（绝不每步全屏截图），支持内置轻量视觉定位与外部 VLM Grounding Hook 插拔。
3. **L3 强校验与安全护栏（Post-Action Verify & HITL）**
   - **防假成功**：关键写操作支持状态文本断言与自动重试。
   - **焦点隔离与最小权限**：默认无头 Edge CDP 与 Windows UIA 后台 Pattern，不抢占物理鼠标。
   - **人工接管（HITL）**：精准识别 CAPTCHA / 人机校验、支付扣款、不可逆删除与二次认证，自动 `PAUSE` 并交还人工确认。
4. **零外部强依赖的标准 MCP Server**
   - 内置标准 JSON-RPC 2.0 over stdio MCP Server，可直接挂载到 **Linger**、Antigravity、Claude Code 等 Personal / Coding Agent。

## 快速复现与运行

### 1. 运行单元测试与端到端集成测试
```powershell
python -m unittest discover -s tests -v
```

### 2. 运行 Phase 1 本地沙盒评测基准（Baseline vs Hybrid 对比）
```powershell
python benchmarks/runner.py
```
原始评测日志将自动写入 `benchmarks/results/latest_benchmark.jsonl`。

### 3. 启动 MCP Server（stdio 模式）
```powershell
$env:PYTHONPATH="src"
python -m hybrid_use.mcp_server
```
