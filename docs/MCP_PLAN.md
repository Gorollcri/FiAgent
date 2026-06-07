# MCP 工具系统改造方案

## 目标

把当前 `tools/` 里的 mock 工具系统改造成 MCP-first 的工具系统：

1. 删除当前基于本地 mock 工具和工具名文本匹配的调用方式。
2. 在本项目内新增 MCP client 和 MCP 工具注册模块。
3. 先实现一个极简 MCP server，暴露一个 HTTP GET 百度首页的工具。
4. 后续再把 `ToolRegistry` 中发现到的 MCP 工具 schema 传给 LLM 原生 tool calling。

当前阶段先完成 MCP 结构和本地调用链，LLM 原生 tool calling 可以作为下一步接入。

## 当前问题

现在工具系统已经挂在 `AgentRuntime` 主干里，但并不是真正的 LLM tool use。

当前流程是：

```text
LLM 普通文本回复
↓
AgentRuntime._extract_and_execute_tools()
↓
在回复文本中匹配 calculator / web_search / get_weather
↓
ToolExecutor 用写死参数执行 mock 工具
↓
把工具结果作为普通 user message 再发给 LLM
```

主要问题：

- 大模型不知道有哪些工具。
- 工具 schema 没有传给模型。
- 参数不是模型生成的，而是 runtime 写死的 demo 参数。
- 工具触发依赖文本包含工具名，不可靠。
- `ToolExecutor` 同时负责注册 mock 工具和执行逻辑，耦合过重。

## 改造后的分层

```text
MCP Server
  暴露真实工具，例如 http_get_baidu

MCP Client
  连接 server，执行 initialize / tools/list / tools/call

MCP Tool Registrar
  把 MCP tools/list 返回的工具转成项目内 ToolSchema
  注册进 ToolRegistry

Tool Executor
  只负责根据 tool name 分发调用
  MCP 工具交给 MCP Client 执行

Agent Runtime
  初始化工具注册
  后续将 registry tools 传给 LLM 原生 tool calling
```

## 计划文件结构

建议改成：

```text
tools/
  __init__.py
  schemas.py
  registry.py
  executor.py
  mcp_client.py
  mcp_registry.py
  mcp_server.py
```

各文件职责：

```text
schemas.py
  保留 ToolSchema / ToolResult
  可增加 source、server_name 等字段，用于区分 MCP 工具来源

registry.py
  保留 ToolRegistry
  只负责 register / unregister / get / list

executor.py
  移除 _register_mock_tools()
  移除 calculator / web_search / get_weather 的写死实现
  execute() 根据 registry 中的工具来源分发到 MCP client

mcp_client.py
  负责连接 MCP server
  负责 list_tools()
  负责 call_tool(name, arguments)

mcp_registry.py
  负责把 MCP 工具 schema 适配成 ToolSchema
  负责批量注册 MCP 工具

mcp_server.py
  极简 MCP server
  暴露 http_get_baidu 工具
```

## 极简 MCP Server

先做一个本地 server，提供一个工具：

```text
tool name:
  http_get_baidu

description:
  HTTP GET https://www.baidu.com and return a short text result.

arguments:
  无参数，或者可选 timeout_seconds

result:
  返回状态码、响应长度、响应文本前若干字符
```

建议先用官方 Python SDK 的 `FastMCP` 写 server：

```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("fiagent-demo-tools")


@mcp.tool()
def http_get_baidu() -> str:
    ...


if __name__ == "__main__":
    mcp.run()
```

注意：

- 这个 server 只是演示 MCP 工具链路，不承担主 agent 逻辑。
- 网络请求失败时，工具应返回清晰错误信息，而不是让 server 崩溃。
- 如果运行环境无网络，返回错误也算工具链路验证成功。

## MCP Client 设计

`MCPToolClient` 需要提供三个核心能力：

```python
class MCPToolClient:
    def connect(self) -> None:
        ...

    def list_tools(self) -> list[ToolSchema]:
        ...

    def call_tool(self, tool_name: str, arguments: dict) -> ToolResult:
        ...
```

初期建议只支持 stdio transport：

```text
fiAgent 启动 MCP server 子进程
↓
通过 stdio 建立 MCP session
↓
list_tools 发现工具
↓
call_tool 调用工具
```

后续再考虑 streamable HTTP / SSE。

## 注册链路

启动时：

```text
AgentRuntime.__init__()
↓
创建 ToolRegistry
↓
创建 MCPToolClient
↓
MCPToolClient.connect()
↓
MCPToolClient.list_tools()
↓
MCPToolRegistrar.register_all()
↓
ToolRegistry 中出现 http_get_baidu
```

伪代码：

```python
registry = ToolRegistry()
mcp_client = MCPToolClient(command="python", args=["tools/mcp_server.py"])
mcp_client.connect()

registrar = MCPToolRegistrar(registry)
registrar.register_tools(
    server_name="local_demo",
    tools=mcp_client.list_tools(),
)

executor = ToolExecutor(registry=registry, mcp_clients={"local_demo": mcp_client})
```

## 调用链路

初期可以先不用 LLM，直接验证：

```python
result = runtime.tool_executor.execute("http_get_baidu", {})
```

实际调用链：

```text
ToolExecutor.execute("http_get_baidu", {})
↓
ToolRegistry.get_tool("http_get_baidu")
↓
识别 source == "mcp"，server_name == "local_demo"
↓
MCPToolClient.call_tool("http_get_baidu", {})
↓
MCP server 执行 http_get_baidu()
↓
返回 ToolResult
```

LLM 原生 tool calling 接入后：

```text
registry.get_all_tools()
↓
转成 OpenAI / Anthropic tools schema
↓
LLM 返回 tool_calls
↓
runtime 调 executor.execute()
↓
tool result 回传给 LLM
↓
LLM 输出最终回答
```

## 需要删除或替换的旧逻辑

确认后执行代码改造时，建议删除：

```text
ToolExecutor._register_mock_tools()
ToolExecutor._execute_calculator()
ToolExecutor._execute_web_search()
ToolExecutor._execute_get_weather()
AgentRuntime._extract_and_execute_tools() 的工具名文本匹配逻辑
```

`calculator`、`web_search`、`get_weather` 这三个 mock 工具不再自动注册。

## 依赖

需要新增 MCP Python SDK：

```text
mcp
```

HTTP GET 工具可以优先使用标准库：

```text
urllib.request
```

这样暂时不增加 `requests` / `httpx` 依赖。

## 配置建议

`.env.example` 后续可增加：

```text
MCP_ENABLED=true
MCP_SERVER_COMMAND=python
MCP_SERVER_ARGS=tools/mcp_server.py
MCP_SERVER_NAME=local_demo
```

如果 Windows 路径或 conda 环境有差异，可后续改成 JSON 配置：

```json
[
  {
    "name": "local_demo",
    "transport": "stdio",
    "command": "python",
    "args": ["tools/mcp_server.py"]
  }
]
```

## 验证步骤

第一阶段验证，不依赖 LLM：

```text
1. 安装 mcp
2. 启动/连接本地 MCP server
3. list_tools 能发现 http_get_baidu
4. ToolRegistry 中能查到 http_get_baidu
5. ToolExecutor.execute("http_get_baidu", {}) 能返回 ToolResult
```

第二阶段验证，接入 LLM tool calling：

```text
1. LLM invoke 时能收到 tools schema
2. 用户问“帮我访问百度首页”
3. LLM 返回结构化 tool_call
4. runtime 调用 MCP 工具
5. LLM 根据工具结果输出最终回答
```

## 执行顺序

建议确认后按这个顺序改：

1. 安装或加入 `mcp` 依赖。
2. 新增 `tools/mcp_server.py`。
3. 新增 `tools/mcp_client.py`。
4. 新增 `tools/mcp_registry.py`。
5. 修改 `ToolSchema`，增加 MCP 来源元数据。
6. 修改 `ToolExecutor`，删除 mock 注册和 mock 执行。
7. 修改 `AgentRuntime` 初始化工具链路。
8. 暂时移除 `_extract_and_execute_tools()` 的启发式调用，避免假工具触发。
9. 写一个最小验证脚本或测试，直接调用 `http_get_baidu`。
10. 下一步再接 LLM 原生 tool calling。

## 暂不做的事

本轮不做：

- 不接 OpenAI / Anthropic 原生 tool calling。
- 不做多个 MCP server 配置。
- 不做 streamable HTTP transport。
- 不做真实 web search。
- 不保留旧 mock tools。

本轮目标是先把工具层从 mock executor 改成 MCP client + MCP registry + 极简 server 的清晰结构。

