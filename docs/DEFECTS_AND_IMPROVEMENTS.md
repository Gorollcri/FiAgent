# fiAgent 缺陷与改进需求清单

> 本文档记录项目当前已识别的缺陷（Defect）和非用户主动提出的系统稳定性/性能/安全性改进需求（Improvement）。
>
> 最后更新：2026-06-10

---

## 缺陷（Defect）

| # | 名称 | 详细描述 | 优先级 | 完成情况 |
|---|------|----------|--------|----------|
| D-03 | `ExecutionContext` 已定义但未使用 | `runtime/context.py` 中定义了完整的 `ExecutionContext` dataclass，但在整个代码库中没有任何地方实例化或使用它。属于死代码，增加维护负担和理解成本。 | P2 | ❌ 未开始 |
| D-04 | `CRITICAL` 日志级别从未使用 | `config/settings.py` 的 `resolve_log_level()` 映射了 CRITICAL 级别，但代码中没有任何地方使用 `logger.critical()`。对于"LLM 完全不可用"、"内存持久化彻底失败"等场景应使用 CRITICAL。 | P2 | ❌ 未开始 |
| D-10 | MCP Server使用普通FileHandler而非RotatingFileHandler | `tools/finance/akshare_finance.py:51` 中使用 `logging.FileHandler`，但主系统已切换到 `RotatingFileHandler`。MCP server 日志文件会无限增长。 | P2 | ✅ 已完成 (mcpDev) |

---

## 改进需求（Improvement）

### 日志与可观测性

| # | 名称 | 详细描述 | 优先级 | 完成情况 |
|---|------|----------|--------|----------|
| I-01 | 日志文件无轮转机制 | 全部使用 `logging.FileHandler`，日志文件无限增长。`messages.log` 尤其危险——每次 LLM 调用的完整 payload 可能几 KB，长时间运行会吃满磁盘。应替换为 `RotatingFileHandler`（建议 10MB/文件，保留 5 个备份）。 | P0 | ✅ 已完成 (v0.2.0) |
| I-02 | Token 用量无追踪 | `OpenAIClient` 和 `AnthropicClient` 都没有记录 `usage.prompt_tokens` / `usage.completion_tokens`。这是成本监控的盲区，无法评估 LLM 调用的经济成本。应在 `llm.invoke.done` 日志中加入 `prompt_tokens=X completion_tokens=Y total_tokens=Z`。 | P1 | ✅ 已完成 (v0.2.0) |
| I-03 | Context window 无预警 | `_build_messages()` 不估算 token 数，随着对话轮次增加可能静默超出模型 context limit，导致截断或 API 报错。应在构建消息时估算 token 数，超过阈值（如 80%）时发出 WARNING 级别日志 `context.window.warning`。 | P1 | ✅ 已完成 (v0.2.0) |
| I-04 | MCP 连接生命周期无监控 | `MCPToolClient` 每次操作创建短生命周期 session，但没有记录 session 创建/销毁的耗时和成功率。MCP server 子进程频繁崩溃或启动缓慢时，当前日志无法反映。应增加 `mcp.session.start`、`mcp.session.done`、`mcp.session.error` 事件。 | P1 | ✅ 已完成 (v0.2.0) |
| I-05 | 工具执行结果摘要缺失 | `tool.execute.done` 只记录了耗时，没有记录工具返回结果的概要（成功/失败、结果大小等）。应增加 `result_chars=X success=Y` 等字段。 | P1 | ✅ 已完成 (v0.2.0) |
| I-06 | 配置加载无审计日志 | `Settings.from_env()` 静默读取环境变量，没有记录最终生效的配置。配置出错时难以排查。应在启动时以 INFO 级别打印脱敏后的完整配置（隐藏 API key 等敏感字段）。 | P1 | ✅ 已完成 (v0.2.0) |
| I-07 | `LOG_ENABLED` 默认关闭 | 默认 `false` 意味着生产环境如果忘记配置 `.env`，出问题完全没有诊断数据。建议至少 ERROR 级别始终开启，或在未配置时输出警告。 | P2 | ❌ 未开始 |
| I-08 | 内存系统无健康检查日志 | L1 working memory 的淘汰（turn 被丢弃）只在 DEBUG 级别记录。L2 summary 的生成质量（压缩比、信息丢失程度）完全没有监控。应在 `memory.write` 时记录 `l1_size=X l2_summary_chars=Y turns_discarded=Z`。 | P2 | ❌ 未开始 |
| I-09 | 用户交互端到端延迟无指标 | 缺少从用户输入到响应输出的 `wall_clock_ms` 整体耗时统计，无法评估 P50/P95 延迟。 | P2 | ❌ 未开始 |
| I-10 | 错误缺乏分类维度 | ERROR 日志散落各处，没有聚合维度。应增加 `error.category=llm\|tool\|mcp\|memory` 字段便于后续做错误率看板。 | P2 | ❌ 未开始 |
| I-24 | 缺少结果缓存机制 | `tools/finance/akshare_finance.py` 每次查询都调用 AkShare API，没有缓存。相同查询短时间内重复调用浪费资源。应引入 TTL 缓存（如 60 秒）。 | P2 | ✅ 已完成 (mcpDev) |
| I-25 | 缺少工具调用熔断机制 | 当某个 MCP Server 连续失败时，仍然会继续尝试调用。应引入熔断器（Circuit Breaker），连续失败 N 次后暂停调用一段时间。 | P2 | ✅ 已完成 (mcpDev) |
| I-26 | 缺少子进程健康检查 | `tools/mcp_client.py` 没有检查 MCP Server 子进程是否健康。子进程崩溃后无法感知，会导致后续调用超时。应增加心跳检查或进程状态监控。 | P2 | ✅ 已完成 (mcpDev) |

### 稳定性

| # | 名称 | 详细描述 | 优先级 | 完成情况 |
|---|------|----------|--------|----------|
| I-11 | LLM 调用无重试机制 | `OpenAIClient` 和 `AnthropicClient` 对 LLM API 的调用完全没有重试逻辑，异常直接 re-raise。瞬时网络故障或 rate limit（429/500/503）直接导致整轮对话失败。应支持至少 3 次指数退避重试，并记录每次重试日志 `llm.retry.attempt`。 | P0 | ✅ 已完成 (v0.2.0) |
| I-12 | MCP 短连接模式开销大且无进程健康检查 | 每次工具调用都 spawn 子进程（MCP session），频繁调用时开销大且容易出现僵尸进程。没有进程健康检查机制，子进程崩溃后无法感知。 | P2 | ✅ 已完成 (mcpDev) |
| I-13 | Memory 无并发保护 | L1 working memory 的 list 操作和 L2 的文件读写都没有锁。如果未来有多线程/异步并发调用 `invoke()`，会导致数据竞争。 | P2 | ❌ 未开始 |

### 架构扩展性

| # | 名称 | 详细描述 | 优先级 | 完成情况 |
|---|------|----------|--------|----------|
| I-14 | 单轮工具调用硬限制 | `invoke()` 中 Step 3 是 if-else 结构，只支持一轮工具调用。无法处理多步推理场景（如"先查 A 再查 B 然后对比"）和工具间依赖（第二个工具需要第一个的结果）。应改为可配置最大 N 轮的 while 循环，加入最大轮次限制、循环检测和 token 预算控制。 | P1 | ✅ 已完成 (v0.2.0) |
| I-15 | 工具执行器 dispatch 硬编码 | `ToolExecutor` 的 dispatch 逻辑基于 `if source == "mcp"` 的硬编码判断。扩展新工具源（如本地 Python 函数、HTTP API 等）需要修改 executor 代码。应改为 `source → handler` 的注册表模式，支持插件式接入。 | P2 | ✅ 已完成 (mcpDev) |
| I-16 | 评估 LangGraph 迁移可行性 | 当前手写线性 pipeline 在简单场景下可维护，但随着 agent 逻辑复杂化（条件分支、并行工具调用、人机协作节点），维护成本会急剧上升。LangGraph 的 StateGraph 模型是更合适的基础。需评估迁移成本和收益。 | P2 | ❌ 未开始 |
| I-17 | 工具调用结果无 fallback 机制 | 工具调用失败后，LLM 只收到 error message 作为 tool result，没有"换个方式试试"的逻辑（如切换数据源、使用缓存、降级到纯文本回答）。 | P2 | ❌ 未开始 |

### LLM Provider（原 D-01，归入需求）

| # | 名称 | 详细描述 | 优先级 | 完成情况 |
|---|------|----------|--------|----------|
| I-18 | Anthropic provider 不支持 tool calling | `AnthropicClient.invoke_with_tools()` 未重写，使用基类默认实现返回空 `tool_calls`。选择 Anthropic provider 时，LLM 永远不会请求工具调用，所有注册的工具形同虚设，且无任何警告提示。属于 silent failure。 | P2 | ❌ 未开始 |

---

## 优先级定义

| 级别 | 含义 | 建议处理时间 |
|------|------|-------------|
| **P0** | 阻塞核心功能或存在数据丢失/安全风险 | 立即修复 |
| **P1** | 影响稳定性、可观测性或近期扩展能力 | 1-2 周内 |
| **P2** | 优化项，当前不影响使用但影响长期可维护性 | 按排期逐步处理 |

---

## 统计

| 类型 | 总数 | P0 | P1 | P2 |
|------|------|----|----|-----|
| 缺陷（Defect） | 3 | 0 | 0 | 3 |
| 改进（Improvement） | 21 | 2 | 7 | 12 |
| **合计** | **24** | **2** | **7** | **15** |
| **已完成** | **15** | 2 | 7 | 6 |
| **待处理** | **9** | 0 | 0 | 9 |
