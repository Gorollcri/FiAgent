# Update Version

本文档用于记录 fiAgent 的具体功能改动。

## 版本规则

- 大版本：新增独立模块、核心架构能力或完整功能链路，例如新增 tool-call loop、支持多 MCP server、引入新的记忆层。
- 小版本：在已有模块内做功能增强、接口扩展、行为调整或局部修复。

## v1.0 - 2026-06-05

类型：大版本

本次改动实现了一轮简单的本地 function/tool call 承接链路：大模型返回结构化 tool call 后，runtime 会解析工具名和 JSON 参数，调用本地 `ToolExecutor`，再由 `ToolExecutor` 分发到 MCP client 执行，最后把工具结果回填给大模型生成最终回答。

主要改动：

- 新增 provider-neutral `LLMToolCall`，用于承接大模型返回的工具调用请求。
- 新增 provider-neutral `LLMResponse`，用于同时返回文本内容、结构化 tool calls 和原始 assistant message。
- `BaseLLMClient` 新增 `invoke_with_tools()`，默认兼容旧的纯文本 `invoke()` 路径。
- `OpenAIClient.invoke_with_tools()` 会解析 OpenAI Chat Completions 返回的 `tool_calls`。
- `AgentRuntime.invoke()` 新增一轮简单 tool-call loop：
  - 第一次调用 LLM 时传入 MCP tool schema。
  - 如果模型返回 `tool_calls`，runtime 本地执行对应工具。
  - 工具结果以 `tool` message 回填。
  - 第二次调用 LLM 生成最终自然语言回答。
- `llm.__init__` 导出 `LLMToolCall` 和 `LLMResponse`。

当前边界：

- 当前只做一轮 tool-call 执行，不支持多轮连续工具调用。
- 当前主要支持 OpenAI 原生 `tool_calls` 解析；Anthropic 仍保持 schema 传递和纯文本兼容路径。
- 尚未实现高风险工具的人类确认策略。

## v1.1 - 2026-06-05

类型：小版本

本次改动增强开发态日志留档能力，让 runtime 的关键执行环节在文件中可追踪，默认不打印到终端。

主要改动：

- 日志文件 handler 改为 UTF-8 写入。
- `LOG_ENABLED=true` 且未指定 `LOG_FILE` 时，默认写入 `logs/fiagent.log`。
- 新增 `LOG_MESSAGES_FILE`，用于配置完整消息 payload 日志文件，默认 `logs/messages.log`。
- `main.py` 会在 `LOG_MESSAGES=true` 时初始化独立 message logger。
- `AgentRuntime.invoke()` 记录每轮关键阶段：
  - 记忆检索开始和结束。
  - messages 和 tool schema 构建完成。
  - 初次 LLM 调用和返回摘要。
  - tool call 检测、工具调用开始、工具调用结果。
  - 最终 LLM 调用和返回摘要。
  - 记忆写入开始和结束。
- `ToolExecutor.execute()` 记录工具执行结果摘要、错误摘要、来源和耗时。
- `.env.example` 更新为开发态文件日志配置：启用日志、关闭终端日志、开启 message payload 文件日志。

当前边界：

- 主日志只记录内容预览和元数据。
- 完整 messages、tools、LLM 返回和工具结果只在 `LOG_MESSAGES=true` 时写入 message 日志文件。

## v1.2 - 2026-06-05

类型：小版本

本次改动将 MCP demo 工具从百度 HTTP 请求替换为 AkShare 财经数据查询工具，让工具系统更贴近 fiAgent 的金融数据分析定位。

主要改动：

- `tools/mcp_server.py` 的 MCP server 名称改为 `fiagent-finance-tools`。
- 移除 `http_get_baidu` demo 工具。
- 新增 `akshare_finance_query` 工具，支持：
  - `a_stock_spot`：A 股实时行情快照，可按股票代码或名称关键词过滤。
  - `a_stock_info`：A 股个股基础信息查询，需要股票代码。
  - `a_stock_hist`：A 股历史行情查询，需要股票代码，可配置日期区间、周期和复权方式。
- 工具返回 JSON 字符串，包含成功状态、数据来源、查询条件、行数和记录列表。
- `requirements.txt` 新增 `akshare` 依赖。

当前边界：

- 当前只封装了 AkShare 的少量常用 A 股接口。
- AkShare 数据源依赖外部财经网站，网络或上游接口异常会以 JSON 错误结果返回。

## v1.3 - 2026-06-05

类型：小版本

本次改动修复 MCP 工具调用可能无限等待的问题，并补强工具调用超时日志。

主要改动：

- 新增 `TOOL_TIMEOUT_SECONDS` 配置，默认 30 秒。
- `AgentRuntime` 调用工具时会把配置的 timeout 传给 `ToolExecutor`。
- `ToolExecutor.execute(timeout=...)` 现在会真正把 timeout 传给 MCP client。
- `MCPToolClient.call_tool()` 使用 `asyncio.wait_for` 包住 MCP 调用。
- MCP 调用超时时会返回失败的 `ToolResult`，而不是让 runtime 一直卡住。
- 超时时主日志会记录 `mcp.call_tool.timeout`，并继续产生 `tool.execute.done success=False`。
- MCP 工具发现阶段也增加失败兜底，发现失败时记录 `mcp.discovery.failed`，runtime 以无工具状态继续启动。

当前边界：

- timeout 能阻止 runtime 无限等待，但上游 AkShare 或 MCP 子进程被取消后的底层清理仍依赖 MCP stdio client 的上下文退出行为。

## v1.4 - 2026-06-05

类型：小版本

本次改动根据 AkShare 实测结果收窄财经查询工具行为，并处理本地坏代理导致的数据源访问失败问题。

主要改动：

- `tools/mcp_server.py` 启动时清理 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY` 及对应小写环境变量，避免 AkShare 请求被错误代理 `127.0.0.1:9` 劫持。
- `a_stock_spot` 不再允许无参数拉取全市场实时行情，必须提供 `symbol` 或 `keyword`。
- `a_stock_spot` 优先尝试轻量个股盘口接口 `ak.stock_bid_ask_em`。
- 个股盘口接口失败时，回退到最近一段时间的 `ak.stock_zh_a_hist`，避免全市场分页下载导致长时间卡住。
- `MCPToolClient.call_tool()` 增强异常捕获，非超时异常也会返回失败 `ToolResult` 并写入 `mcp.call_tool.error` 日志。

实测结论：

- 实际 MCP 环境 `D:\anaconda3\envs\langchainProject\python.exe` 已安装 `akshare` 和 `mcp`。
- 原先失败的主要原因之一是环境代理被设置为不可用的 `127.0.0.1:9`。
- 清理代理后，`ak.stock_zh_a_hist(symbol="600519")` 可以正常返回。
- `ak.stock_zh_a_spot_em()` 全市场接口仍然容易读超时，不适合默认暴露给模型直接调用。
- `ak.stock_individual_info_em()` 当前环境下可能遇到东方财富返回非 JSON 或 502，稳定性较差。

当前边界：

- 仍需要把 AkShare 工具逻辑拆成不依赖 MCP server 初始化的纯函数模块，便于做快速单元测试。

## v1.5 - 2026-06-05

类型：小版本

本次改动将 AkShare 财经查询逻辑从 MCP server 中解耦出来，便于独立测试和后续扩展更多财经数据源。

主要改动：

- 新增 `tools/finance/` 子目录，用于存放财经工具的功能函数。
- 新增 `tools/finance/akshare_finance.py`，承载 AkShare 查询、代理清理、参数校验、DataFrame 转 JSON 等纯函数逻辑。
- 新增 `tools/finance/__init__.py`，导出 `akshare_finance_query`。
- `tools/mcp_server.py` 精简为 MCP 注册层，只负责暴露 `akshare_finance_query` 并转发到功能函数。
- 新增 `tests/test_akshare_finance.py`，覆盖不依赖网络的参数校验和 symbol 规范化逻辑。

当前边界：

- 网络型 AkShare 接口测试暂未纳入自动测试，避免 CI 或本地测试受上游财经站点和代理环境影响。

## v1.6 - 2026-06-06

类型：小版本

本次改动将 MCP 中的 AkShare 工具临时收敛为单一简单接口，用于优先验证 MCP 到 AkShare 的连通性。

主要改动：

- `tools/finance/akshare_finance.py` 删除复杂的 `query_type` 分支，仅保留 `ak.stock_sse_summary()` 查询。
- `tools/mcp_server.py` 中的 `akshare_finance_query` 仅暴露 `limit` 参数。
- `tests/test_akshare_finance.py` 同步为简单接口测试：
  - DataFrame 转 records 的纯函数测试。
  - 缺少 AkShare 时的 JSON 错误测试。
  - 已安装 AkShare 时的 `stock_sse_summary` 连通性测试，保留 20 秒子进程超时。

当前边界：

- 当前 MCP 财经工具只用于验证上交所市场总貌接口连通性，不再提供个股历史、实时盘口或个股信息查询。

## v1.7 - 2026-06-06

类型：小版本

本次改动为 MCP server 增加独立文件日志，并让 MCP 子进程启动时显式清理代理环境变量，用于定位 AkShare 接口直连可用但 MCP 调用超时的问题。

主要改动：

- 新增 `logs/mcp_server.log`，记录 MCP server 初始化、启动、工具函数进入、执行完成和异常。
- `tools/mcp_server.py` 中的 `akshare_finance_query` 会记录调用开始、耗时、返回字符数和异常堆栈。
- `tools/finance/akshare_finance.py` 会记录代理变量清理、AkShare import、`stock_sse_summary` 请求开始、完成、行数和异常堆栈。
- `MCPToolClient` 创建 MCP 子进程环境时，会删除 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY` 及小写同名变量，避免子进程继承本地坏代理。
- MCP 子进程默认收到 `MCP_SERVER_LOG_FILE=logs/mcp_server.log`。

当前边界：

- MCP server 日志只写文件，不输出到 stdout，避免污染 MCP stdio 协议。

## v1.8 - 2026-06-06

类型：大版本

本次改动将 MCP client 从短连接改为持久 stdio session，并在 MCP server 启动阶段预加载 AkShare，解决每次工具调用都重新启动子进程并重复 `import akshare` 导致的超时问题。

主要改动：

- 恢复并重写 `tools/mcp_client.py`。
- `MCPToolClient` 现在在后台线程中维护一个长期运行的 asyncio loop。
- `MCPToolClient` 复用同一个 MCP stdio `ClientSession` 执行 `list_tools()` 和 `call_tool()`。
- MCP 子进程仍会清理代理环境变量，并写入 `MCP_SERVER_LOG_FILE`。
- `tools/finance/akshare_finance.py` 新增 `preload_akshare()`，用于 MCP server 启动时预先 import AkShare。
- `tools/mcp_server.py` 在初始化阶段调用 `preload_akshare()`，把 AkShare 冷启动成本前置到服务启动阶段。
- `TOOL_TIMEOUT_SECONDS` 默认值从 30 秒调整为 90 秒，避免首次 AkShare 冷启动擦边超时。

当前边界：

- 如果 AkShare import 本身异常，工具会返回 JSON 错误。
- 长连接 session 目前随 runtime 生命周期存在，尚未接入显式 CLI 退出清理钩子。

## v1.9 - 2026-06-06

Type: minor version

This change fixes the MCP/AkShare startup timeout bug. The root cause was an incorrect startup strategy: AkShare was cold-imported inside the per-call MCP tool path, so a fresh MCP server process could miss warm Python/OS cache state, spend most of the 30s timeout on cold startup, and then hit MCP stdio pipe teardown while returning the result.

Main changes:

- Restored `tools/mcp_client.py` after an interrupted edit.
- Kept the Windows-stable short-lived MCP stdio client, because the attempted background-thread persistent session hit `PermissionError: [WinError 5]` while creating Windows stdio subprocess pipes in this local environment.
- Preserved MCP subprocess environment cleanup: proxy variables are removed before starting the server process, and `MCP_SERVER_LOG_FILE` is passed as an absolute path.
- Added/kept full exception logging for `mcp.call_tool.error`.
- Raised default `list_tools()` / `call_tool()` timeout to 90 seconds.
- Moved AkShare warmup to MCP server startup via `preload_akshare()`, reducing the chance that a single tool call pays the full cold-start import cost.

Bug fixed:

- Fixed a timeout/pipe-break pattern where cold-start cache misses made one MCP tool call run close to the timeout limit; the client cancelled the stdio session while the server was returning data, causing `BrokenResourceError` or timeout errors even though AkShare had already fetched the data.

Current boundary:

- MCP is still short-lived: each operation can start an MCP server process.
- The mitigation is cache-aware startup plus a wider timeout, not a true persistent MCP session.

## v2.0 - 2026-06-06

类型：大版本

本次改动新增多数据源自动重试机制和终端实时状态显示，提升工具调用的可靠性和用户体验。

主要改动：

**多数据源重试机制 (tools/finance/akshare_finance.py)**

- 新增 `_execute_with_retry()` 通用重试引擎，支持多数据源自动切换。
- 每个数据源支持独立的重试次数（默认 3 次），失败后自动切换到下一个数据源。
- 采用指数退避策略（1s, 2s, 3s），避免频繁重试导致被封。
- `akshare_stock_hist` 支持东方财富和新浪两个数据源自动切换。
- 重试过程详细记录日志，包括每次尝试的源、耗时和错误信息。
- 最终失败时返回所有尝试的详细错误信息，便于排查。

**终端实时状态显示**

- 新增 `TerminalStatus` 类，提供带颜色和图标的终端状态输出。
- 支持多种状态类型：思考中(🧠)、工具调用(🔧)、重试中(🔄)、成功(✓)、失败(✗)、LLM调用(🤖)、记忆操作(📝)。
- `AgentRuntime.invoke()` 在关键阶段显示状态：
  - 开始处理请求
  - 记忆检索中
  - LLM 思考中（显示消息数和工具数）
  - 工具调用请求和执行状态
  - 工具调用成功/失败及耗时
  - 生成最终响应
  - 保存到记忆
  - 完成（显示总耗时）
- 工具函数内部也显示详细状态：数据源切换、重试次数、成功/失败。

**测试更新 (tests/test_akshare_api.py)**

- 新增新浪数据源 API 测试。
- 测试包括：东方财富历史行情、新浪历史行情、新浪实时行情。
- 每个测试显示成功/失败状态和数据概览。

**代理环境修复**

- `clear_bad_proxy_env()` 新增 `NO_PROXY=*` 设置，强制绕过 Windows 系统代理。
- 解决代理软件关闭后 Python 仍尝试连接旧代理的问题。

当前边界：

- 新浪和东方财富共享 AkShare 后端，实际数据源相同；未来可扩展其他独立数据源。
- 终端状态显示依赖 ANSI 颜色支持，在某些终端可能显示异常。
## v0.1 - 2026-06-05

类型：小版本

本次改动让主干 runtime 在每轮 LLM 调用时都能把已发现的 MCP 工具信息传给大模型，使模型始终清楚当前可用工具、工具描述和参数 schema。

主要改动：

- `AgentRuntime.invoke()` 会从 `ToolRegistry` 构建 provider-neutral tool schema，并传入 `llm.invoke(messages, tools=...)`。
- `AgentRuntime._build_messages()` 会额外注入一段 system tool catalog，列出工具名、来源、描述和 JSON Schema。
- `BaseLLMClient.invoke()` 接口新增可选 `tools` 参数。
- `OpenAIClient` 会把工具 schema 转成 OpenAI Chat Completions function tool 格式。
- `AnthropicClient` 会把工具 schema 转成 Anthropic Messages `input_schema` 工具格式。
- 更新 `examples/mcp_tool_usage.py` 中的 `NoopLLMClient`，兼容新的 LLM 调用签名。

当前边界：

- 本版本只负责让大模型“知道工具”。
- 尚未解析模型返回的 `tool_calls`。
- 尚未在一轮对话内执行 MCP 工具并把结果回填给大模型。

