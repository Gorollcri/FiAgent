# fiAgent v0.2.0 Release Notes

> **发布日期：** 2026-06-06
>
> **版本代号：** Stability & Observability
>
> **变更范围：** 7 个文件修改，9 项缺陷/需求关闭

---

## 📋 概述

v0.2.0 聚焦于 **稳定性** 和 **可观测性** 两大维度，解决了所有 P0 和 P1 级别的问题。核心变更包括 LLM 调用重试机制、日志轮转、Token 用量追踪、多轮工具调用支持，以及全面的监控埋点增强。

---

## ✅ 本次修复与更新内容

### 🔴 P0 — 立即修复

#### 1. 日志文件轮转机制（I-01）

**文件：** `fi_logging.py`

- 将所有 `logging.FileHandler` 替换为 `logging.handlers.RotatingFileHandler`
- 默认策略：**10 MB/文件，保留 5 个备份**（主日志和消息日志均生效）
- 配置参数 `max_bytes` 和 `backup_count` 通过 `DevLogger.configure()` 和 `DevLogger.configure_message_logger()` 暴露，可按需调整
- 防止长时间运行导致日志文件吃满磁盘

#### 2. LLM 调用重试机制（I-11）

**文件：** `llm/client.py`

- `OpenAIClient` 和 `AnthropicClient` 均新增 **指数退避重试**（最多 3 次，延迟 1s → 2s → 4s）
- 可重试条件：
  - HTTP 状态码：429（Rate Limit）、500、502、503、504
  - 错误信息包含：`timeout`、`connection`、`rate limit`
- 每次重试记录 `llm.retry.attempt` 日志，包含 attempt 编号、延迟时间和错误详情
- 重试耗尽后记录 `llm.invoke.error` 并抛出异常

---

### 🟡 P1 — 近期改进

#### 3. MCP Logger 配置统一（D-02）

**文件：** `tools/mcp_server.py`

- 移除 `mcp_server.py` 中独立的 `_configure_server_logger()` 函数
- 改为复用 `akshare_finance.py` 中的 `get_finance_logger()`（该函数已有 `if logger.handlers: return logger` 的幂等保护）
- 消除两个文件对同一 logger 重复创建 handler 的竞争写入风险

#### 4. Token 用量追踪（I-02）

**文件：** `llm/client.py`

- `OpenAIClient`：从 `response.usage` 提取 `prompt_tokens`、`completion_tokens`、`total_tokens`
- `AnthropicClient`：从 `response.usage` 提取 `input_tokens`、`output_tokens`
- 写入 `llm.invoke.done` 日志，字段格式：`prompt_tokens=X completion_tokens=Y total_tokens=Z`
- 为后续成本监控和用量分析提供数据基础

#### 5. Context Window 预警（I-03）

**文件：** `runtime/agent_runtime.py`

- 新增 `_estimate_tokens()` 方法：基于字符数的启发式估算（~3.5 字符/token）
- 新增 `_check_context_window()` 方法：在构建消息后和每轮工具调用前检查
- 两级预警：
  - **WARNING**（≥100k tokens）：`context.window.warning`
  - **ERROR**（≥120k tokens）：`context.window.critical`

#### 6. MCP 连接生命周期日志（I-04）

**文件：** `tools/mcp_client.py`

- `list_tools()` 和 `call_tool()` 均新增生命周期事件：
  - `mcp.session.start` — session 创建时记录 server name 和操作类型
  - `mcp.session.done` — 成功时记录耗时和结果摘要
  - `mcp.session.error` — 失败时记录耗时和错误详情
- 取代之前仅在内部 `_list_tools`/`_call_tool` 中记录的粗粒度日志

#### 7. 工具执行结果摘要（I-05）

**文件：** `tools/executor.py`、`runtime/agent_runtime.py`

- `tool.execute.done` 日志新增 `result_chars=N` 字段，记录工具返回内容的字符数
- `runtime.tool.execute.done` 日志同步新增 `result_chars` 字段
- 便于快速判断工具返回数据量是否异常（过大/过小/为空）

#### 8. 配置加载审计日志（I-06）

**文件：** `main.py`

- 新增 `_audit_config()` 函数，启动时以 INFO 级别打印完整配置
- 自动脱敏：API key 只显示前 4 位和后 4 位（如 `sk-a****xyz9`）
- 记录所有配置字段的实际生效值，便于排查环境变量未生效等问题
- 版本号更新为 `v0.2.0`

#### 9. 多轮工具调用支持（I-14）

**文件：** `runtime/agent_runtime.py`

- 将 Step 3 从 **if-else 单轮结构** 重构为 **while 循环多轮结构**
- 核心特性：
  - **最大轮次限制**：默认 `MAX_TOOL_ROUNDS = 5`，防止无限循环
  - **循环检测**：记录已执行的 `tool_name:arguments` 组合，检测到重复时自动 break
  - **Context window 监控**：每轮工具调用后检查 token 估算，防止溢出
  - **轮次日志**：所有日志事件均带 `round=N` 字段，便于追踪多轮执行路径
- 新增 `runtime.tool.rounds_summary` 日志，记录单次对话的总工具轮次
- 支持场景：用户说"先查 A 再查 B 然后对比"时，LLM 可以在一次对话中编排多步工具调用

---

## 📊 变更统计

| 维度 | 数量 |
|------|------|
| 修改文件 | 7 |
| 关闭 P0 | 2 |
| 关闭 P1 | 7 |
| 关闭合计 | 9 |
| 剩余 P2 | 11 |

---

## 📁 修改文件清单

| 文件 | 变更类型 | 关联需求 |
|------|----------|----------|
| `fi_logging.py` | 重构 | I-01 |
| `llm/client.py` | 增强 | I-02, I-11 |
| `runtime/agent_runtime.py` | 重构 | I-03, I-05, I-14 |
| `tools/mcp_client.py` | 增强 | I-04 |
| `tools/executor.py` | 增强 | I-05 |
| `tools/mcp_server.py` | 修复 | D-02 |
| `main.py` | 增强 | I-06 |

---

## ⚠️ 已知限制

- Token 估算使用字符数启发式（~3.5 字符/token），非精确计算（未引入 tiktoken）
- 多轮工具调用的循环检测基于完全匹配的 `tool_name:arguments`，不检测语义相似的重复调用
- Anthropic provider 仍不支持 tool calling（已从缺陷移至需求 I-18，待后续处理）

---

## 🔜 后续计划（P2 待处理）

详见 [DEFECTS_AND_IMPROVEMENTS.md](DEFECTS_AND_IMPROVEMENTS.md)，共 11 项 P2 待处理需求，包括：
- ExecutionContext 死代码清理（D-03）
- 工具执行器注册制改造（I-15）
- LangGraph 迁移评估（I-16）
- Memory 并发保护（I-13）
- 等等
