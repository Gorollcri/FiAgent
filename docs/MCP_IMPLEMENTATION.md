# MCP 实现说明

## 当前结构

```text
tools/
  schemas.py        # ToolSchema / ToolResult，增加 source、server_name
  registry.py       # 本地工具注册表
  executor.py       # 工具执行分发器，不再内置 mock 工具
  mcp_client.py     # MCP stdio client，同步封装 list_tools / call_tool
  mcp_registry.py   # MCP tool schema -> ToolSchema 的注册适配器
  mcp_server.py     # 极简 MCP server，暴露 http_get_baidu

runtime/
  agent_runtime.py  # 初始化 MCP 工具链路，提供 list_tools / execute_tool
```

## 当前流程

启动 `AgentRuntime` 时：

```text
AgentRuntime
↓
ToolRegistry
↓
MCPToolClient.list_tools()
↓
启动 tools.mcp_server
↓
MCP server 返回 http_get_baidu schema
↓
MCPToolRegistrar 注册到 ToolRegistry
↓
ToolExecutor 持有 registry 和 mcp_clients
```

执行工具时：

```text
runtime.execute_tool("http_get_baidu", {})
↓
ToolExecutor.execute()
↓
读取 ToolSchema.source == "mcp"
↓
MCPToolClient.call_tool()
↓
MCP server 执行 http_get_baidu()
↓
返回 ToolResult
```

CLI 里可用：

```text
tools
tool http_get_baidu {}
```

不依赖 LLM 的验证脚本：

```powershell
conda run -n langchainProject python examples\mcp_tool_usage.py
```

## 已删除的旧模式

当前不再自动注册这些 mock 工具：

```text
calculator
web_search
get_weather
```

也移除了 runtime 里“LLM 回复文本包含工具名就执行工具”的启发式链路。

## 当前不足

1. 还没有接入 LLM 原生 tool calling。

   当前 MCP 工具能被 runtime 发现和执行，但还没有把工具 schema 传给 OpenAI / Anthropic，也没有解析模型返回的结构化 `tool_calls`。

2. MCP client 是短连接实现。

   现在每次 `list_tools()` / `call_tool()` 都会通过 stdio 启动一次 MCP server。实现简单、生命周期清楚，但性能一般。后续应该改成持久 session。

3. 只支持一个 stdio MCP server。

   配置目前只有 `MCP_SERVER_NAME`、`MCP_SERVER_COMMAND`、`MCP_SERVER_ARGS`。后续多个 server 应该用 JSON 配置列表。

4. 参数校验很浅。

   `ToolExecutor.validate_args()` 只检查 required 字段，没有完整执行 JSON Schema 校验。

5. 错误恢复还比较粗。

   MCP server 启动失败、工具 schema 冲突、工具调用超时等情况目前只会返回普通错误，还没有重试、熔断或细分错误类型。

6. `http_get_baidu` 只是链路验证工具。

   它能证明 MCP 发现和调用链路可用，但不是实际业务工具；网络不可用时会返回失败文本，这属于工具结果，不代表 MCP 链路失败。

## 下一步

建议下一步做：

```text
1. LLMClient.invoke(messages, tools=...) 支持 provider-specific tool schema
2. OpenAI / Anthropic tool_calls 解析
3. AgentRuntime 将 tool result 以 provider 要求的格式回填给 LLM
4. MCPToolClient 改成长连接 session
5. 支持多个 MCP server 配置
```

