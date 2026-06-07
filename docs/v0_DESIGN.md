# fiAgent v0 - 架构和模块设计

**版本**: v0  
**日期**: 2026-06-03  
**状态**: 初始实现

---

## 1. 概述

fiAgent v0 是一个轻量级但功能完整的 Agent 运行时框架，具有**两层记忆系统**、**工具集成**和**模块化架构**。它是构建具有持久记忆和可扩展工具支持的 AI 代理的基础。

### 核心组件

- **记忆系统**: L1（工作）+ L2（压缩）用于对话跟踪
- **LLM 集成**: 支持 OpenAI、Anthropic 和其他兼容 API
- **工具系统**: 工具注册表和执行的 Mock 实现
- **运行时引擎**: 主编排和执行流程
- **配置**: 基于环境的设置管理

### v0 中的关键特性

✅ 具有持久化的两层记忆  
✅ LLM 客户端抽象和工厂模式  
✅ 工具注册表和执行框架  
✅ 交互式 CLI 接口  
✅ 日志和监控  
✅ 多会话支持  

---

## 2. 架构概述

### 2.1 系统流程

```
┌─────────────────┐
│   用户输入      │
└────────┬────────┘
         │
    ┌────▼────────────────┐
    │  AgentRuntime       │
    │  （主编排器）      │
    └────┬────────────────┘
         │
    ┌────▼──────┐      ┌──────────┐      ┌──────────┐
    │  记忆     │      │   LLM    │      │  工具    │
    │ 检索      │      │  客户端  │      │ 执行器   │
    └────┬──────┘      └──────────┘      └──────────┘
         │                   │                   │
    ┌────▼──────────────────┼───────────────────┘
    │  消息构建             │
    └────┬──────────────────┘
         │
    ┌────▼────────────────┐
    │  LLM 调用          │
    │ （带消息）         │
    └────┬────────────────┘
         │
    ┌────▼──────────────────┐
    │  工具检测和           │
    │  执行（如需要）       │
    └────┬──────────────────┘
         │
    ┌────▼────────────────┐
    │  记忆存储           │
    │ （L1 + L2）         │
    └────┬────────────────┘
         │
    ┌────▼─────────────┐
    │  返回响应        │
    └──────────────────┘
```

### 2.2 模块组织

```
fiAgent/
├── config/              # 配置和设置
│   ├── settings.py      # Settings 数据类
│   └── __init__.py
│
├── storage/             # 持久化层
│   └── __init__.py      # FileStore 实现
│
├── memory/              # 记忆系统（L1/L2）
│   ├── base.py          # 基类和数据结构
│   ├── working_memory.py# L1 工作记忆
│   ├── summary_memory.py# L2 摘要记忆
│   ├── manager.py       # MemoryManager 协调器
│   └── __init__.py
│
├── llm/                 # LLM 客户端层
│   ├── client.py        # 基类 + 实现
│   ├── factory.py       # LLMFactory
│   └── __init__.py
│
├── tools/               # 工具集成
│   ├── schemas.py       # 数据结构
│   ├── registry.py      # ToolRegistry
│   ├── executor.py      # ToolExecutor
│   └── __init__.py
│
├── runtime/             # 主运行时引擎
│   ├── context.py       # ExecutionContext
│   ├── agent_runtime.py # AgentRuntime 主类
│   └── __init__.py
│
├── fi_logging.py        # 日志配置
├── main.py              # 交互式 CLI
├── examples/            # 使用示例
└── docs/                # 文档
```

---

## 3. 模块设计详情

### 3.1 配置系统 (`config/`)

**目的**: 从环境变量进行集中式配置管理。

**关键类**:
- `Settings`: 包含所有配置的数据类
- `load_env()`: 从 .env 文件加载
- `build_default_session_id()`: 使用时间戳生成会话 ID
- `resolve_log_level()`: 将字符串转换为日志级别

**配置项**:
```python
# LLM
provider: str          # "openai"、"anthropic"
model: str             # 模型标识符
api_key: str           # API 密钥
base_url: str | None   # 自定义 API 端点（可选）
timeout: float         # 请求超时

# Agent
agent_id: str          # 唯一代理标识符
session_id: str        # 会话标识符（如果为空则自动生成）
system_prompt: str     # LLM 的系统提示

# 记忆
memory_root: str                   # 存储目录
working_memory_turns: int          # L1 最大轮次（默认：6）
summary_update_interval: int       # L2 更新频率（默认：3）

# 日志
log_enabled: bool
log_level: str
log_file: str | None
log_to_console: bool
log_messages: bool
```

**示例 .env**:
```bash
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
LLM_API_KEY=sk-xxx
AGENT_ID=agent_demo
WORKING_MEMORY_TURNS=6
SUMMARY_UPDATE_INTERVAL=3
```

---

### 3.2 存储系统 (`storage/`)

**目的**: 使用简单的 JSON 格式将记忆持久化到文件系统。

**关键类**:
- `BaseStore`: 存储后端的抽象基类
- `FileStore`: 使用 JSON 的文件系统实现

**关键方法**:
```python
FileStore.save(key: str, data: Any) -> None
FileStore.load(key: str) -> Any
FileStore.exists(key: str) -> bool
FileStore.delete(key: str) -> None
FileStore.append(key: str, data: dict) -> None  # 追加到数组
```

**存储结构**:
```
memory_store/
└── {agent_id}/
    └── {session_id}/
        ├── l1/
        │   └── working.json         # 当前 L1 状态
        ├── l2/
        │   ├── summary.json         # 当前摘要
        │   └── history.json         # 所有过去的轮次
        └── metadata.json            # 会话元数据
```

**示例文件内容**:
```json
{
  "summary": "## 对话摘要\n总轮次：3\n...",
  "last_update": "2026-06-03T10:30:45.123456",
  "turns_count": 3
}
```

---

### 3.3 记忆系统 (`memory/`)

核心两层记忆系统。

#### 3.3.1 基类 (`base.py`)

**数据结构**:
```python
@dataclass
class ConversationTurn:
    turn_id: str           # 唯一轮次标识符
    timestamp: str         # ISO 格式日期时间
    user_input: str        # 用户消息
    agent_response: str    # Agent 响应
    metadata: dict = None  # 额外元数据

@dataclass
class MemoryRetrievalResult:
    summary: str                          # L2 摘要
    recent_turns: list[ConversationTurn]  # L1 最近轮次
    metadata: dict = None                 # 大小信息、触发器
```

**抽象基类**:
```python
class BaseMemory(ABC):
    @abstractmethod
    def retrieve(self, query: str = "") -> dict
    @abstractmethod
    def write(self, user_input: str, output: str) -> None
    @abstractmethod
    def clear(self) -> None
```

#### 3.3.2 L1 工作记忆 (`working_memory.py`)

**目的**: 最近对话轮次的内存存储。

**配置**:
- `max_turns`: 保留的最大轮次数（默认：6）
- 存储：Python 列表（在程序退出时清空）

**关键方法**:
```python
WorkingMemory.add_turn(user_input, agent_response) -> ConversationTurn
WorkingMemory.get_recent(limit: int | None) -> list[ConversationTurn]
WorkingMemory.get_all() -> list[ConversationTurn]
WorkingMemory.estimate_size() -> int  # 返回字符数
WorkingMemory.clear() -> None
```

**行为**:
- 保持最后 N 轮对话的滑动窗口
- 当新轮次超过 max_turns 时，删除最旧的
- 用于 LLM 上下文构建的快速内存访问

**示例**:
```python
working = WorkingMemory(max_turns=6)
turn = working.add_turn("什么是 AI？", "AI 是人工智能...")
recent = working.get_recent()  # 最后 6 轮
```

#### 3.3.3 L2 摘要记忆 (`summary_memory.py`)

**目的**: 对话历史的压缩摘要。

**配置**:
- `agent_id`: 唯一代理标识符
- `root`: 存储目录
- 存储：文件基础 JSON（持久化）

**关键方法**:
```python
SummaryMemory.load(session_id: str) -> str
SummaryMemory.retrieve(session_id: str, query: str = "") -> str
SummaryMemory.update(session_id, recent_turns, llm_client=None) -> str
SummaryMemory.save_history_entry(session_id, turn) -> None
SummaryMemory.clear(session_id: str) -> None
```

**v0 中的行为**:
- 基于规则的摘要（演示不需要 LLM）
- 从最近的轮次中提取要点
- 持久化到 `{memory_root}/{agent_id}/{session_id}/l2/summary.json`
- 在 `history.json` 中也维护完整历史（仅追加）

**摘要格式**:
```markdown
## 对话摘要
总轮次：5

**轮 1：**
- 用户：法国的首都是什么？

**轮 2：**
- 用户：你能告诉我更多吗？
```

**更新触发**:
- 自动：每 N 轮（可配置，默认：3）
- 手动：可通过 `update()` 按需触发

#### 3.3.4 记忆管理器 (`manager.py`)

**目的**: 协调 L1 和 L2，管理检索和存储。

**关键方法**:
```python
MemoryManager.retrieve(query: str = "") -> dict
    # 返回: {"summary": str, "recent_turns": list, "metadata": dict}

MemoryManager.write(user_input: str, output: str) -> None
    # 写入 L1，保存到 L2 历史，可能触发摘要更新

MemoryManager.load_session() -> None
    # 从存储加载现有会话

MemoryManager.clear() -> None
    # 清空所有记忆
```

**工作流**:
```
retrieve():
  L1.get_recent() → recent_turns
  L2.retrieve(session_id) → summary
  return {summary, recent_turns, metadata}

write(user_input, output):
  L1.add_turn(user_input, output)
  L2.save_history_entry(turn)
  if (turn_count % interval == 0):
    L2.update(L1.get_all())
```

---

### 3.4 LLM 客户端系统 (`llm/`)

**目的**: 抽象 LLM 提供商并提供工厂模式。

#### 3.4.1 基础客户端 (`client.py`)

**抽象基类**:
```python
class BaseLLMClient(ABC):
    def __init__(self, model: str, provider_name: str)
    
    @abstractmethod
    def invoke(self, messages: list[dict[str, str]]) -> str
        # messages: [{"role": "user", "content": "..."}, ...]
        # 返回: 响应文本
```

#### 3.4.2 OpenAI 客户端

**特性**:
- 使用官方 `openai` Python 库
- 支持自定义 base_url 用于自托管 API
- 可配置超时

**实现**:
```python
client = OpenAIClient(
    api_key="sk-xxx",
    model="gpt-4o-mini",
    base_url=None,  # 可选
    timeout=60.0
)
response = client.invoke([
    {"role": "system", "content": "你是有帮助的..."},
    {"role": "user", "content": "你好！"}
])
```

#### 3.4.3 Anthropic 客户端

**特性**:
- 使用官方 `anthropic` Python 库
- Claude 模型支持

**实现**:
```python
client = AnthropicClient(
    api_key="sk-ant-xxx",
    model="claude-3-5-sonnet-20241022",
    timeout=60.0
)
response = client.invoke([...])
```

#### 3.4.4 LLM 工厂 (`factory.py`)

**目的**: 根据配置创建合适的 LLM 客户端。

**使用**:
```python
settings = Settings.from_env()
llm = LLMFactory.create(settings)
# 根据提供商自动创建 OpenAIClient 或 AnthropicClient
```

---

### 3.5 工具系统 (`tools/`)

**目的**: 可扩展的工具注册表和执行框架（v0 中为 Mock）。

#### 3.5.1 数据结构 (`schemas.py`)

**ToolSchema**:
```python
@dataclass
class ToolSchema:
    name: str                # 工具名称（例如 "calculator"）
    description: str         # 人类可读的描述
    parameters: dict         # 参数的 JSON Schema
    required: list[str]      # 必需参数名称
```

**ToolResult**:
```python
@dataclass
class ToolResult:
    tool_name: str
    success: bool
    result: Any
    error: str = None
    execution_time_ms: float = None
```

#### 3.5.2 工具注册表 (`registry.py`)

**目的**: 注册和管理可用工具。

**关键方法**:
```python
ToolRegistry.register(tool: ToolSchema) -> None
ToolRegistry.unregister(tool_name: str) -> None
ToolRegistry.get_tool(tool_name: str) -> ToolSchema | None
ToolRegistry.get_all_tools() -> list[ToolSchema]
ToolRegistry.list_tool_names() -> list[str]
ToolRegistry.has_tool(tool_name: str) -> bool
ToolRegistry.clear() -> None
```

**示例**:
```python
registry = ToolRegistry()
registry.register(ToolSchema(
    name="calculator",
    description="简单的数学计算器",
    parameters={
        "type": "object",
        "properties": {
            "expression": {"type": "string"}
        }
    },
    required=["expression"]
))
```

#### 3.5.3 工具执行器 (`executor.py`)

**目的**: 执行工具调用并管理结果。

**关键方法**:
```python
ToolExecutor.execute(
    tool_name: str,
    args: dict,
    timeout: float = 30.0
) -> ToolResult

ToolExecutor.validate_args(tool_name: str, args: dict) -> tuple[bool, str]
```

**v0 中的 Mock 工具**:

1. **calculator**: 算术表达式
   ```python
   result = executor.execute("calculator", {"expression": "2+2"})
   # ToolResult.result = "计算器结果：2+2 = 4"
   ```

2. **web_search**: Mock 网页搜索
   ```python
   result = executor.execute("web_search", {"query": "python"})
   # 返回 Mock 搜索结果
   ```

3. **get_weather**: Mock 天气
   ```python
   result = executor.execute("get_weather", {"location": "东京"})
   # 返回 Mock 天气数据
   ```

---

### 3.6 运行时引擎 (`runtime/`)

**目的**: 主编排和执行流程。

#### 3.6.1 执行上下文 (`context.py`)

**数据类**:
```python
@dataclass
class ExecutionContext:
    agent_id: str
    session_id: str
    turn_id: str
    user_input: str
    memory_result: dict                # 记忆检索结果
    executed_tools: list[ToolResult] = []
    llm_response: str = ""
    metadata: dict = {}
```

#### 3.6.2 Agent 运行时 (`agent_runtime.py`)

**目的**: 主编排引擎。

**初始化**:
```python
runtime = AgentRuntime(
    settings: Settings,
    llm_client: BaseLLMClient = None,      # 如果未提供则自动创建
    memory_manager: MemoryManager = None,  # 如果未提供则自动创建
    tool_executor: ToolExecutor = None     # 如果未提供则自动创建
)
```

**主接口**:
```python
def invoke(self, user_input: str) -> str:
    """主调用接口。
    
    返回:
        Agent 响应文本
    """
```

**内部流程**（在 `invoke()` 中）:

1. **记忆检索** (~1-10ms)
   ```
   memory_result = memory.retrieve(user_input)
   # 返回: {summary, recent_turns, metadata}
   ```

2. **消息构建** (~1-5ms)
   ```
   messages = self._build_messages(user_input, memory_result)
   # 格式:
   # [
   #   {role: "system", content: system_prompt},
   #   {role: "system", content: "📋 历史摘要: ..."},
   #   {role: "user", content: "轮 1 用户输入"},
   #   {role: "assistant", content: "轮 1 响应"},
   #   ...
   #   {role: "user", content: 当前用户输入}
   # ]
   ```

3. **LLM 调用** (100-2000ms 典型)
   ```
   response = llm.invoke(messages)
   ```

4. **工具检测和执行** (0-100ms)
   ```
   tool_results = self._extract_and_execute_tools(response)
   # 在 v0 中：简单的名称匹配启发式
   # 如果响应中出现工具名称 → 执行它
   ```

5. **工具感知的重新调用** (如果执行了工具)
   ```
   if tool_results:
       messages.append({role: "assistant", content: response})
       messages.append({role: "user", content: formatted_tool_results})
       response = llm.invoke(messages)  # 用工具结果重新调用
   ```

6. **记忆存储** (~5-20ms)
   ```
   memory.write(user_input, response)
   # 保存到 L1、L2 历史
   # 可能触发 L2 摘要更新
   ```

**消息构建示例**:
```python
messages = [
    {"role": "system", "content": "你是一个有帮助的 AI 助手..."},
    {"role": "system", "content": "📋 历史摘要：\n## 对话摘要\n总轮次：2\n..."},
    {"role": "user", "content": "法国的首都是什么？"},
    {"role": "assistant", "content": "法国的首都是巴黎..."},
    {"role": "user", "content": "告诉我更多关于巴黎的信息"}
]
```

**时序示例**:
```
用户输入：「2+2 是多少？」
├─ 记忆检索：2.5ms（L1：2 轮，L2：空）
├─ 构建消息：1.2ms
├─ LLM 调用：485.3ms
├─ 工具检测/执行：12.1ms（计算器工具）
│  └─ 工具结果：「4」
├─ 重新调用 LLM：352.8ms
└─ 记忆写入：8.2ms
总计：约 862ms
```

---

### 3.7 日志系统

**目的**: 用于调试和监控的结构化日志。

**配置** (`fi_logging.py`):
```python
from fi_logging import configure_logging, get_logger

# 配置
configure_logging(
    level=logging.INFO,
    log_file="logs/fiagent.log",
    log_to_console=True
)

# 使用
logger = get_logger()
logger.info("消息")
```

**关键日志点**:
- `config.load_env` - 配置加载
- `memory.retrieve.start/done` - 记忆操作
- `llm.invoke.start/done` - LLM 调用及时序
- `tool.execute.start/done` - 工具执行
- `runtime.invoke.start/done` - 完整调用生命周期

**日志输出示例**:
```
2026-06-03 10:30:45 - fiagent - INFO - runtime.invoke.start agent_id=agent_demo turn=a1b2c3d4 user_chars=42
2026-06-03 10:30:45 - fiagent - INFO - memory.retrieve.done elapsed_ms=2.35 recent_turns=2 l1_chars=156
2026-06-03 10:30:46 - fiagent - INFO - llm.invoke.done provider=openai elapsed_ms=485.23 response_chars=128
2026-06-03 10:30:46 - fiagent - INFO - memory.write.done elapsed_ms=5.12 turn_count=5
2026-06-03 10:30:46 - fiagent - INFO - runtime.invoke.done agent_id=agent_demo turn=a1b2c3d4 elapsed_ms=862.15
```

---

## 4. 数据流图

### 单次轮次执行

```
用户输入
    │
    ├─→ [MemoryManager.retrieve()]
    │   ├─→ WorkingMemory.get_recent()    # L1：最后 N 轮
    │   ├─→ SummaryMemory.retrieve()      # L2：摘要
    │   └─→ 返回: {summary, recent_turns, metadata}
    │
    ├─→ [AgentRuntime._build_messages()]
    │   ├─→ 系统提示
    │   ├─→ L2 摘要（如果存在）
    │   ├─→ L1 最近轮次
    │   ├─→ 当前用户输入
    │   └─→ 返回：消息列表
    │
    ├─→ [LLMClient.invoke()]
    │   ├─→ 将消息发送到 LLM
    │   └─→ 返回：响应文本
    │
    ├─→ [ToolExecutor._extract_and_execute_tools()]  (如果提到工具)
    │   ├─→ 检测响应中的工具名称
    │   ├─→ 执行每个检测到的工具
    │   └─→ 返回：ToolResult 列表
    │
    ├─→ [MemoryManager.write()]
    │   ├─→ 创建 ConversationTurn
    │   ├─→ 添加到 WorkingMemory（L1）
    │   ├─→ 保存到 SummaryMemory 历史（L2）
    │   ├─→ 检查：if (turn_count % interval == 0)
    │   │       ├─→ SummaryMemory.update()  # 生成摘要
    │   │       └─→ 保存到存储
    │   └─→ 返回：None
    │
    └─→ 返回响应给用户
```

---

## 5. 会话和状态管理

### 会话生命周期

```
┌─────────────────────────────────────────┐
│  创建会话                                │
│ （session_id 生成或提供）                │
└────────────┬────────────────────────────┘
             │
      ┌──────▼──────┐
      │  L1 记忆     │  (内存)
      │  (空)       │
      └──────┬──────┘
             │
      ┌──────▼──────────────────┐
      │  L2 存储准备             │
      │ （目录创建）            │
      └──────┬──────────────────┘
             │
      ┌──────▼───────────────────┐
      │  多个轮次                │
      │ （每轮更新 L1）          │
      └──────┬───────────────────┘
             │
      ┌──────▼──────────────────────┐
      │  定期 L2 摘要更新            │
      │ （每 N 轮）                 │
      └──────┬──────────────────────┘
             │
      ┌──────▼──────────┐
      │ 会话结束         │
      │ (L1 清空,        │
      │  L2 持久化)      │
      └─────────────────┘
```

### 多会话支持

```
memory_store/
└── agent_demo/
    ├── session_001/          # 会话 1
    │   ├── l1/
    │   │   └── working.json
    │   └── l2/
    │       ├── summary.json
    │       └── history.json
    │
    └── session_002/          # 会话 2（隔离）
        ├── l1/
        │   └── working.json
        └── l2/
            ├── summary.json
            └── history.json
```

**关键点**:
- 每个 session_id 是隔离的
- L1 是按会话的（退出时清空）
- L2 是持久的（在相同 agent_id + session_id 的会话间共享）
- 可通过使用相同 session_id 重新加载先前的会话

---

## 6. 使用指南

### 快速开始

1. **安装依赖**:
   ```bash
   pip install -r requirements.txt
   ```

2. **配置环境** (.env):
   ```bash
   cp .env.example .env
   # 编辑 .env 并设置你的 API 密钥
   LLM_PROVIDER=openai
   LLM_API_KEY=sk-xxx
   ```

3. **运行交互模式**:
   ```bash
   python main.py
   ```

4. **或运行示例**:
   ```bash
   python examples/basic_usage.py
   python examples/tool_usage.py
   python examples/memory_persistence.py
   ```

### 示例：基础使用

```python
from config import Settings
from runtime import AgentRuntime

# 从 .env 加载设置
settings = Settings.from_env()

# 创建运行时
runtime = AgentRuntime(settings)

# 调用 agent
response = runtime.invoke("什么是 AI？")
print(response)

# 如果有任何的响应包括先前轮次的记忆
response2 = runtime.invoke("告诉我更多")
print(response2)
```

### 示例：自定义配置

```python
from config import Settings
from runtime import AgentRuntime

# 以编程方式创建设置
settings = Settings(
    provider="openai",
    model="gpt-4o-mini",
    api_key="sk-xxx",
    agent_id="my_agent",
    session_id="my_session_001",
    working_memory_turns=10,
    summary_update_interval=5
)

runtime = AgentRuntime(settings)
response = runtime.invoke("你好！")
```

---

## 7. 文件存储详情

### 目录结构

```
memory_store/
└── agent_id/
    └── session_id/
        ├── l1/
        │   └── working.json         # 当前 L1 状态
        │
        ├── l2/
        │   ├── summary.json         # 摘要 + 元数据
        │   └── history.json         # 所有轮次（数组）
        │
        └── metadata.json            # 会话信息
```

### 文件格式

**working.json** (L1):
```json
{
  "max_turns": 6,
  "turns": [
    {
      "turn_id": "turn_0",
      "timestamp": "2026-06-03T10:30:45.123456",
      "user_input": "什么是 AI？",
      "agent_response": "AI 是人工智能...",
      "metadata": {}
    },
    ...
  ]
}
```

**summary.json** (L2):
```json
{
  "summary": "## 对话摘要\n总轮次：3\n\n**轮 1：**\n- 用户：什么是 AI？",
  "last_update": "2026-06-03T10:35:12.654321",
  "turns_count": 3
}
```

**history.json** (L2):
```json
[
  {
    "turn_id": "turn_0",
    "timestamp": "2026-06-03T10:30:45.123456",
    "user_input": "什么是 AI？",
    "agent_response": "AI 是人工智能...",
    "metadata": {}
  },
  ...
]
```

---

## 8. 已知限制和未来工作

### 当前限制 (v0)

1. **工具执行**：使用简单启发式（名称匹配）而非 LLM 函数调用
2. **记忆搜索**：无语义搜索或向量相似性（仅追加顺序）
3. **LLM 支持**：仅 OpenAI 和 Anthropic（更多可轻松添加）
4. **错误处理**：基本错误消息，可改进
5. **并发**：单线程，不适合高并发生产环境

### 未来改进 (v1+)

- [ ] 为工具实现适当的 LLM 函数调用
- [ ] 向 L2 添加向量嵌入和语义搜索
- [ ] 添加 L3 存档层用于长期存储
- [ ] 支持更多 LLM 提供商（Ollama、DeepSeek 等）
- [ ] 异步/等待支持并发操作
- [ ] 高级错误恢复和重试机制
- [ ] 记忆压缩和修剪策略
- [ ] 与真实 MCP 服务器的集成

---

## 9. 故障排查

### 常见问题

**问题**：`ImportError: No module named 'openai'`
- **解决方案**：`pip install openai`

**问题**：`KeyError: 'LLM_API_KEY'`
- **解决方案**：创建 .env 文件并设置 LLM_API_KEY
- **检查**：`cp .env.example .env` 然后编辑

**问题**：记忆不持久化
- **检查**：确保 MEMORY_ROOT 目录可写
- **检查**：验证 session_id 在会话间是否一致

**问题**：工具执行失败
- **注意**：v0 使用 Mock 工具；如果参数错误则失败是预期的
- **调试**：检查日志了解工具验证错误

---

## 10. 性能特性

### 典型延迟（本地测试）

| 操作 | 典型 | 范围 |
|-----------|---------|-------|
| 记忆检索 | 2-5ms | 1-10ms |
| LLM 调用 | 200-1000ms | 100-3000ms |
| 记忆写入 | 5-20ms | 2-50ms |
| 工具执行 | 1-10ms | 1-100ms |
| **总计** | **210-1035ms** | **104-3160ms** |

### 记忆使用

| 组件 | 大小 | 备注 |
|-----------|------|-------|
| L1（6 轮） | 约 50KB | 内存 |
| L2 摘要 | 约 5KB | 基于文件 |
| 存储（100 轮） | 约 500KB | JSON 文件 |

---

## 11. API 参考

### AgentRuntime

```python
class AgentRuntime:
    def __init__(
        self,
        settings: Settings,
        llm_client: BaseLLMClient = None,
        memory_manager: MemoryManager = None,
        tool_executor: ToolExecutor = None
    )
    
    def invoke(self, user_input: str) -> str
        """主调用 - 返回 agent 响应"""
    
    def clear_memory(self) -> None
        """清空当前会话的所有记忆"""
```

### MemoryManager

```python
class MemoryManager:
    def retrieve(self, query: str = "") -> dict
        """返回: {summary: str, recent_turns: list, metadata: dict}"""
    
    def write(self, user_input: str, output: str) -> None
        """将轮次写入记忆"""
    
    def load_session(self) -> None
        """从存储加载现有会话"""
    
    def clear(self) -> None
        """清空所有记忆"""
```

### ToolExecutor

```python
class ToolExecutor:
    def execute(
        self,
        tool_name: str,
        args: dict,
        timeout: float = 30.0
    ) -> ToolResult
        """执行工具，返回 ToolResult"""
    
    def validate_args(self, tool_name: str, args: dict) -> tuple[bool, str]
        """根据工具 Schema 验证参数"""
```

---

## 12. 贡献

要扩展 fiAgent v0：

1. **添加新 LLM 提供商**：在 `llm/client.py` 中扩展 `BaseLLMClient`
2. **添加新工具**：使用 `ToolRegistry.register()` 并配置正确的 Schema
3. **自定义记忆**：在 `memory/base.py` 中扩展 `BaseMemory`
4. **自定义日志**：通过 `fi_logging.py` 配置

---

## 结论

fiAgent v0 为构建具有记忆和工具集成的 AI 代理提供了坚实的基础。虽然相比完整的生产系统有所简化，但它演示了所有关键的架构模式，可扩展用于生产使用。

有关问题或问题，请参考 `examples/` 目录中的示例。
