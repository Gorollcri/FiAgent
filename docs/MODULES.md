# 模块设计总结

fiAgent v0 中所有模块的快速参考指南。

## 模块概览

| 模块 | 用途 | 关键类 | 状态 |
|--------|---------|------------|--------|
| **config** | 配置管理 | `Settings`, `load_env()` | ✅ 完成 |
| **storage** | 文件持久化 | `FileStore` | ✅ 完成 |
| **memory** | L1/L2 记忆系统 | `WorkingMemory`, `SummaryMemory`, `MemoryManager` | ✅ 完成 |
| **llm** | LLM 客户端抽象 | `BaseLLMClient`, `OpenAIClient`, `LLMFactory` | ✅ 完成 |
| **tools** | 工具注册表和执行 | `ToolRegistry`, `ToolExecutor`, `ToolSchema` | ✅ 完成（Mock） |
| **runtime** | 主执行引擎 | `AgentRuntime`, `ExecutionContext` | ✅ 完成 |
| **logging** | 日志配置 | `DevLogger`, `configure_logging()` | ✅ 完成 |

---

## config/ - 设置和配置

**文件**: `settings.py`

**责任**: 从环境加载和管理配置

**关键类**:
- `Settings`: 包含所有配置字段的数据类
- `load_env()`: 加载 .env 文件
- `build_default_session_id()`: 生成基于时间戳的会话 ID

**配置来源**（优先级顺序）:
1. 环境变量（最高优先级）
2. .env 文件
3. `Settings` 数据类中的默认值

**示例**:
```python
settings = Settings.from_env()
print(settings.model)  # "gpt-4o-mini"
print(settings.agent_id)  # "agent_demo"
```

---

## storage/ - 文件持久化

**文件**: `__init__.py`（包含 `FileStore`）

**责任**: 将数据持久化到 JSON 文件

**关键类**:
- `BaseStore`: 抽象基类
- `FileStore`: 具体的 JSON 文件实现

**关键方法**:
- `save(key, data)`: 保存到文件
- `load(key)`: 从文件加载
- `append(key, data)`: 追加到 JSON 数组文件
- `exists(key)`: 检查文件是否存在
- `delete(key)`: 删除文件

**存储格式**:
- JSON 文件位于 `memory_store/{agent_id}/{session_id}/...`
- 密钥格式为：`agent_id/session_id/layer/type`

**示例**:
```python
store = FileStore("memory_store")
store.save("agent_1/session_1/l1/working", {"turns": [...]})
data = store.load("agent_1/session_1/l1/working")
```

---

## memory/ - 两层记忆系统

### 子模块

#### base.py - 数据结构和抽象
- `ConversationTurn`: 单轮对话数据类
- `MemoryRetrievalResult`: 结果数据类
- `BaseMemory`: 抽象基类

#### working_memory.py - L1 工作记忆
- 在 Python 列表中存储最近 N 轮对话（内存）
- 可配置的 max_turns（默认：6）
- 当超过限制时自动清理最旧的轮次
- 为 LLM 快速检索优化

**关键方法**:
- `add_turn(user_input, agent_response)`: 添加轮次
- `get_recent(limit)`: 获取最近的轮次
- `estimate_size()`: 获取字符数的近似大小

#### summary_memory.py - L2 摘要记忆
- 存储对话的压缩摘要
- 文件持久化存储
- v0 中基于规则的摘要生成
- 仅追加的历史日志

**关键方法**:
- `load(session_id)`: 从存储加载
- `retrieve(session_id, query)`: 获取摘要
- `update(session_id, recent_turns, llm_client)`: 生成新摘要
- `save_history_entry(session_id, turn)`: 追加到历史

#### manager.py - 记忆协调器
- 一起管理 L1 + L2
- 提供统一的 `retrieve()` 和 `write()` 接口
- 处理摘要更新触发器

**关键方法**:
- `retrieve(query)`: 获取组合记忆
- `write(user_input, output)`: 写入轮次到两层
- `load_session()`: 加载现有会话
- `clear()`: 清空所有记忆

**工作流**:
```
retrieve() →
  L1.get_recent()  → 最近轮次列表
  L2.retrieve()    → 摘要文本
  return {summary, recent_turns, metadata}

write() →
  L1.add_turn()
  L2.save_history_entry()
  if (turn_count % interval == 0):
    L2.update()
```

---

## llm/ - LLM 客户端抽象

### 子模块

#### client.py - 基类和实现
- `BaseLLMClient`: 抽象基类
  - `invoke(messages)`: 主方法
  - `model`: 模型标识符
  - `provider_name`: 用于日志

- `OpenAIClient`: OpenAI API 实现
  - 需要 `openai` 包
  - 支持自定义 base_url
  - 可配置超时

- `AnthropicClient`: Anthropic Claude 实现
  - 需要 `anthropic` 包
  - Claude 模型

#### factory.py - 客户端工厂
- `LLMFactory.create(settings)`: 创建合适的客户端
- 根据 `settings.provider` 自动选择

**支持的提供商**:
- "openai" → `OpenAIClient`
- "anthropic" → `AnthropicClient`

**示例**:
```python
settings = Settings.from_env()
llm = LLMFactory.create(settings)
response = llm.invoke([{"role": "user", "content": "Hello"}])
```

---

## tools/ - 工具系统

### 子模块

#### schemas.py - 数据结构
- `ToolSchema`: 工具定义
  - name、description、parameters（JSON Schema）、required 字段

- `ToolResult`: 执行结果
  - tool_name、success、result、error、execution_time_ms

#### registry.py - 工具注册表
- 注册和管理可用工具
- 无执行，仅元数据

**关键方法**:
- `register(tool)`: 注册工具
- `get_tool(name)`: 按名称获取工具
- `get_all_tools()`: 列出所有工具
- `list_tool_names()`: 列出工具名称
- `has_tool(name)`: 检查工具是否存在

#### executor.py - 工具执行器
- 执行工具调用（v0 中为 Mock 实现）
- 初始化时自动注册 3 个 Mock 工具
- 从 LLM 响应进行简单的启发式工具检测

**Mock 工具**:
1. **calculator**: 数学表达式
   ```python
   executor.execute("calculator", {"expression": "2+2"})
   ```

2. **web_search**: 网页搜索模拟
   ```python
   executor.execute("web_search", {"query": "python"})
   ```

3. **get_weather**: 天气模拟
   ```python
   executor.execute("get_weather", {"location": "Tokyo"})
   ```

**关键方法**:
- `execute(tool_name, args, timeout)`: 执行工具
- `validate_args(tool_name, args)`: 验证参数

---

## runtime/ - 主运行时引擎

### 子模块

#### context.py - 执行上下文
- `ExecutionContext`: 持有执行状态的数据类
  - agent_id、session_id、turn_id
  - user_input、memory_result
  - executed_tools、llm_response、metadata

#### agent_runtime.py - 主 AgentRuntime 类
- 协调所有组件
- 主 `invoke()` 方法协调整个流程

**初始化**:
```python
runtime = AgentRuntime(settings)
# 自动创建：LLM、Memory、Tools（如果未提供）
```

**主方法**:
```python
response = runtime.invoke(user_input)
# 返回 agent 响应文本
```

**内部方法**:
- `_build_messages(user_input, memory_result)`: 为 LLM 格式化消息
- `_extract_and_execute_tools(response)`: 检测并执行工具
- `_format_tool_results(tool_results)`: 为 LLM 格式化结果
- `clear_memory()`: 清空会话记忆

**执行流程**:
```
invoke() →
  1. memory.retrieve()
  2. _build_messages()
  3. llm.invoke()
  4. _extract_and_execute_tools() [如果提到工具]
  5. [可选] 再次用工具结果调用 llm.invoke()
  6. memory.write()
  7. return response
```

---

## fi_logging.py - 日志配置

**责任**: 配置结构化日志

**关键类**:
- `DevLogger`: 具有单例模式的日志管理器
- `configure_logging()`: 设置日志
- `get_logger()`: 获取主日志记录器

**关键日志点**:
- `memory.retrieve.{start,done}`
- `llm.invoke.{start,done,error}`
- `tool.execute.{start,done,error}`
- `runtime.invoke.{start,done}`
- `memory.write.{start,done}`

**示例**:
```python
from fi_logging import configure_logging, get_logger

configure_logging(level=logging.INFO, log_to_console=True)
logger = get_logger()
logger.info("Starting agent")
```

---

## 依赖关系图

```
main.py
  ├─ config.Settings
  ├─ logging
  └─ runtime.AgentRuntime
      ├─ config.Settings
      ├─ llm.LLMFactory → llm.BaseLLMClient
      ├─ memory.MemoryManager
      │   ├─ memory.WorkingMemory
      │   ├─ memory.SummaryMemory
      │   │   └─ storage.FileStore
      │   └─ logging
      ├─ tools.ToolExecutor
      │   ├─ tools.ToolRegistry
      │   └─ logging
      └─ logging

examples/
  ├─ config.Settings
  ├─ logging
  └─ runtime.AgentRuntime (same as above)
```

---

## 快速参考：常见模式

### 创建运行时
```python
from config import Settings
from runtime import AgentRuntime

settings = Settings.from_env()
runtime = AgentRuntime(settings)
```

### 获取记忆状态
```python
memory_result = runtime.memory.retrieve()
print(f"最近轮次: {len(memory_result['recent_turns'])}")
print(f"摘要: {memory_result['summary']}")
```

### 清空记忆
```python
runtime.clear_memory()
```

### 自定义 LLM
```python
from llm import OpenAIClient

llm = OpenAIClient(api_key="sk-xxx", model="gpt-4o")
runtime = AgentRuntime(settings, llm_client=llm)
```

### 使用不同会话
```python
settings = Settings.from_env()
settings.session_id = "custom_session_123"
runtime = AgentRuntime(settings)
# 这会创建新会话或加载现有会话
```

### 配置日志
```python
from fi_logging import configure_logging, get_logger
import logging

configure_logging(
    level=logging.DEBUG,
    log_file="logs/agent.log",
    log_to_console=True
)
```

---

## 测试检查表

- [x] Settings 从 .env 加载
- [x] FileStore 保存/加载 JSON
- [x] WorkingMemory 添加轮次和轮换
- [x] SummaryMemory 持久化
- [x] MemoryManager 协调
- [x] OpenAI 客户端调用
- [x] Anthropic 客户端调用
- [x] ToolRegistry 注册/获取
- [x] ToolExecutor 执行 Mock 工具
- [x] AgentRuntime 调用完整流程
- [x] 使用记忆构建消息
- [x] 工具检测和执行
- [x] 日志输出

---

## 结论

fiAgent v0 模块设计为：
- **模块化**：每个模块责任单一
- **可扩展**：抽象基类用于定制
- **简洁**：清晰可读，最少依赖
- **可测试**：易于单元测试每个组件

有关详细的架构和设计决策，请参阅 `v0_DESIGN.md`。
