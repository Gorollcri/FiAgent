# fiAgent - Agent Runtime 设计文档

## 1. 概述

fiAgent 是一个金融分析 AI Agent 框架，集成了**多层级记忆系统**、**MCP 工具集成**、**回测引擎**以及**灵活的运行时内核**。

### 核心特性
- **多层级记忆机制**：L1 近期对话 + L2 摘要 + 用户画像
- **MCP 工具集成**：通过 Model Context Protocol 接入金融数据源（AkShare）
- **回测系统 (Actions)**：解耦的策略回测引擎，支持 6 种交易策略
- **多 MCP Server 架构**：支持 finance / backtest 等独立 MCP Server
- **模块化运行时**：可插拔的 LLM 客户端、工具执行引擎

---

## 2. 架构设计

### 2.1 整体架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                      User Application                            │
└────────────────────────┬────────────────────────────────────────┘
                         │
         ┌───────────────┴───────────────┐
         │                               │
┌────────▼─────────┐         ┌───────────▼──────────┐
│  Config/Setup    │         │    AgentRuntime      │
│                  │         │    (Main Engine)     │
└──────────────────┘         └───────────┬──────────┘
                                         │
            ┌────────────────┬───────────┼───────────┬────────────────┐
            │                │           │           │                │
  ┌─────────▼────────┐  ┌────▼─────┐  ┌──▼──────┐  ┌─▼──────────────┐
  │ Memory System    │  │ LLM      │  │ Tool    │  │ Actions        │
  │ (L0/L1/L2/L3)    │  │ Client   │  │ System  │  │ (Backtest)     │
  │                  │  │          │  │ (MCP)   │  │                │
  │ ┌──────────────┐ │  │ ┌──────┐ │  │ ┌─────┐ │  │ ┌────────────┐ │
  │ │ User Profile │ │  │ │OpenAI│ │  │ │Exec │ │  │ │ Strategies │ │
  │ │ (L0 画像)    │ │  │ │Anthro│ │  │ │MCP  │ │  │ │ DataFetch  │ │
  │ └──────────────┘ │  │ │Ollama│ │  │ │Svr  │ │  │ │ RunEngine  │ │
  └──────────────────┘  │ └──────┘ │  │ └─────┘ │  │ └────────────┘ │
                        └──────────┘  └─────────┘  └────────────────┘
```

### 2.2 模块组成

| 模块 | 职责 | 关键类 |
|------|------|--------|
| **memory** | 多层级记忆管理 | `MemoryManager`, `WorkingMemory`, `SessionMemory`, `SummaryMemory`, `ArchiveMemory`, `UserProfile` |
| **tools** | MCP 工具集成与执行 | `ToolRegistry`, `MCPToolClient`, `ToolExecutor`, `MCPToolRegistrar` |
| **actions** | 回测系统与策略管理 | `RunBacktest`, `MACrossStrategy`, `AtrTrendStrategy`, `BollingerBreakoutStrategy`, `TurtleStrategy` |
| **runtime** | 主运行时引擎 | `AgentRuntime`, `ExecutionContext` |
| **llm** | LLM 客户端 | `BaseLLMClient`, `OpenAIClient`, `AnthropicClient`, `LLMFactory` |
| **config** | 配置管理 | `Settings`, `AgentConfig` |
| **storage** | 持久化存储 | `FileStore`, `MemoryStore` |

---

## 3. 核心系统设计

### 3.1 记忆系统（Memory System）

#### 设计理念
参考 agentDesign 的三层设计，fiAgent 扩展为四层记忆架构，支持更长的上下文和更好的召回：

#### 层级设计

```
┌──────────────────────────────────────────────┐
│ L3: Archive Memory (深度归档)                  │
│ - 长期离线存储                                 │
│ - 支持向量检索、语义搜索                       │
│ - 定期压缩与清理                              │
└──────────────────────────────────────────────┘
                    ▲
                    │
        ┌───────────┴────────────┐
        │                        │
┌───────┴────────┐    ┌─────────▼────────┐
│ L2: Session    │    │ L1: Working      │
│ Memory (相关性)│    │ Memory (近期)    │
│ - 持久化存储   │    │ - 内存缓存       │
│ - 语义相似度   │    │ - 最后 N 轮      │
│ - 限量召回     │    │ - 快速访问       │
└────────────────┘    └──────────────────┘
        ▲                       ▲
        │                       │
        └───────────┬───────────┘
                    │
        ┌───────────┴────────────┐
        │                        │
┌───────▼────────┐    ┌─────────▼────────┐
│ Summary Mem    │    │ L0: Context      │
│ (智能摘要)     │    │ Memory (即时)    │
│ - 压缩总结     │    │ - 本轮对话       │
│ - 定期生成     │    │ - 最新指令       │
└────────────────┘    └──────────────────┘
```

#### 层级详解

| 层级 | 名称 | 容量 | TTL | 访问方式 | 用途 |
|-----|------|------|-----|---------|------|
| L0 | Context Memory | 当前对话 | 1 轮 | 直接访问 | 即时上下文、当前指令 |
| L1 | Working Memory | 最后 N 轮 | 会话期 | 顺序查询 | 近期对话历史、快速回忆 |
| L2 | Session Memory | 相关 K 条 | 持久化 | 语义搜索 | 历史对话检索、相关性匹配 |
| L3 | Archive Memory | 全量 | 持久化 | 向量检索 | 长期知识、归档管理 |

#### 核心接口

```python
class BaseMemory(ABC):
    @abstractmethod
    def store(self, key: str, value: Any, metadata: dict = None) -> None:
        """存储数据"""
        
    @abstractmethod
    def retrieve(self, query: str, limit: int = 10) -> list[dict]:
        """检索数据"""
        
    @abstractmethod
    def search(self, query: str, top_k: int = 5) -> list[tuple[float, dict]]:
        """语义搜索（用于 L2、L3）"""
        
    @abstractmethod
    def clear(self, older_than: datetime = None) -> None:
        """清理过期数据"""
```

### 3.2 MCP 工具系统（Tool System with MCP）

#### MCP 集成架构

```
┌──────────────────────────────────────────────────────────┐
│                    AgentRuntime                           │
│            invoke(user_input) -> response                 │
└─────────────────────────┬────────────────────────────────┘
                          │
                   ┌──────▼───────┐
                   │Tool Executor │ (统一工具执行)
                   └──────┬───────┘
                          │
           ┌──────────────┴──────────────┐
           │                             │
    ┌──────▼──────┐              ┌───────▼───────┐
    │ LLM Client  │              │ ToolRegistry  │
    │             │              │ (统一注册表)   │
    └─────────────┘              └───────┬───────┘
                                         │
                    ┌────────────────────┼────────────────────┐
                    │                    │                    │
            ┌───────▼──────┐    ┌────────▼────────┐   ┌──────▼──────┐
            │ MCP Client   │    │ MCP Client      │   │ MCP Client  │
            │ (finance)    │    │ (backtest)      │   │ (future)    │
            └───────┬──────┘    └────────┬────────┘   └──────┬──────┘
                    │                    │                    │
            ┌───────▼──────┐    ┌────────▼────────┐   ┌──────▼──────┐
            │ MCP Server   │    │ MCP Server      │   │ MCP Server  │
            │ fiagent-     │    │ fiagent-        │   │ (future)    │
            │ finance-tools│    │ backtest-tools  │   │             │
            └──────────────┘    └─────────────────┘   └─────────────┘
```

#### ToolRegistry 设计

```python
class ToolRegistry:
    """工具注册表 - 统一管理所有工具"""

    def register(self, tool: ToolSchema) -> None:
        """注册一个工具"""

    def get_tool(self, name: str) -> ToolSchema | None:
        """按名称获取工具"""

    def get_all_tools(self) -> list[ToolSchema]:
        """获取所有已注册工具"""
```

#### MCPToolClient 设计

```python
class MCPToolClient:
    """MCP 客户端 - 通过 stdio 与 MCP server 通信"""

    def __init__(self, server_name: str, command: str, args: list[str]):
        pass

    def list_tools(self, timeout_seconds: float = 90.0) -> list[Tool]:
        """列出 server 暴露的工具"""

    def call_tool(self, tool_name: str, arguments: dict, timeout_seconds: float = 90.0) -> ToolResult:
        """调用工具（短连接模式）"""
```

#### MCPToolRegistrar 设计

```python
class MCPToolRegistrar:
    """MCP 工具注册器 - 将 MCP 工具注册到本地 ToolRegistry"""

    def __init__(self, registry: ToolRegistry):
        pass

    def register_tools(self, server_name: str, tools: list[Tool]) -> list[ToolSchema]:
        """批量注册 MCP 工具"""
```

#### ToolExecutor 设计

```python
class ToolExecutor:
    """工具执行器 - 分发工具调用到对应后端"""

    def __init__(self, registry: ToolRegistry, mcp_clients: dict[str, MCPToolClient]):
        pass

    def execute(self, tool_name: str, args: dict, timeout: float = 30.0) -> ToolResult:
        """执行工具调用"""

    def validate_args(self, tool_name: str, args: dict) -> tuple[bool, str]:
        """验证工具参数"""
```

### 3.3 运行时核心（AgentRuntime）

#### 执行流程

```
user_input
    │
    ▼
┌─────────────────────────────┐
│ 1. Prepare Context          │
│    - 初始化执行上下文       │
│    - 加载配置和系统提示     │
└──────────┬──────────────────┘
           │
    ┌──────▼──────────┐
    │ 2. Retrieve     │
    │ Memory          │
    │ - L1 Working    │
    │ - L2 Summary    │
    │ - User Profile  │ ← 用户画像（L0）
    └──────┬──────────┘
           │
    ┌──────▼──────────────┐
    │ 3. Build Messages   │
    │    - System Prompt  │
    │    - Tool Catalog   │
    │    - History        │
    └──────┬──────────────┘
           │
    ┌──────▼──────────────┐
    │ 4. LLM + Tool Loop  │
    │    ┌────────────┐   │
    │    │ LLM Call   │   │
    │    └─────┬──────┘   │
    │          │          │
    │    ┌─────▼──────┐   │
    │    │ Tool Calls? │───│──→ 执行工具（MCP）
    │    └─────┬──────┘   │       │
    │          │          │       │  ┌─────────────────────┐
    │          │          │       └──│ - finance (数据查询) │
    │          ▼          │          │ - backtest (回测)   │
    │    生成最终响应      │          └─────────────────────┘
    └──────┬──────────────┘
           │
    ┌──────▼──────────────┐
    │ 5. Store Memory     │
    │    - 保存对话       │
    │    - 更新摘要       │
    │    - 更新画像?      │ ← 语义触发检测
    └──────┬──────────────┘
           │
           ▼
       response
```

#### AgentRuntime 核心方法

```python
class AgentRuntime:
    """主运行时引擎"""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.agent_id = settings.agent_id
        self.session_id = settings.session_id
        self.system_prompt = settings.system_prompt

        # 初始化 LLM
        self.llm = LLMFactory.create(settings)

        # 初始化 Memory
        self.memory = MemoryManager(
            agent_id=settings.agent_id,
            session_id=settings.session_id,
            working=WorkingMemory(max_turns=settings.working_memory_turns),
            summary=SummaryMemory(agent_id=settings.agent_id, root=settings.memory_root),
            summary_update_interval=settings.summary_update_interval,
        )

        # 初始化 Tools
        self.tool_executor = self._build_tool_executor()

    def invoke(self, user_input: str) -> str:
        """
        主调用接口 - 完整的 Agent 循环

        流程：
        1. Retrieve Memory (L1 + L2 + User Profile)
        2. Build Messages + Tool Schemas
        3. LLM + Tool Loop (最多 MAX_TOOL_ROUNDS 轮)
        4. Store Memory
        5. Return Response
        """

    def _build_tool_executor(self) -> ToolExecutor:
        """构建工具执行器 - 注册 MCP tools"""

    def _build_messages(self, user_input: str, memory_result: dict) -> list[dict]:
        """构建 LLM 消息 - 注入 system prompt、用户画像、历史"""

    def _build_llm_tools(self) -> list[dict]:
        """构建 tool schemas - 供 LLM function calling"""

    def execute_tool(self, tool_name: str, args: dict, timeout: float = None) -> ToolResult:
        """执行工具调用"""

    def list_tools(self) -> list[ToolSchema]:
        """列出所有已注册工具"""

    def clear_memory(self) -> None:
        """清除当前 session 记忆"""
```

### 3.4 LLM 客户端系统

#### 设计要点

基于 agentDesign 的设计，支持多个 LLM 提供商：

```python
class BaseLLMClient(ABC):
    """LLM 客户端基类"""
    
    @abstractmethod
    def invoke(
        self,
        messages: list[dict[str, str]],
        tools: list[ToolSchema] = None,  # 新增：工具支持
        temperature: float = 0.7,
        max_tokens: int = None
    ) -> LLMResponse:
        """调用 LLM"""

class LLMFactory:
    """工厂模式创建 LLM 客户端"""
    
    @staticmethod
    def create(config: LLMConfig) -> BaseLLMClient:
        if config.provider == "openai":
            return OpenAIClient(config)
        elif config.provider == "anthropic":
            return AnthropicClient(config)
        elif config.provider == "ollama":
            return OllamaClient(config)
        # ... 更多提供商
```

---

## 4. 详细设计

### 4.1 配置系统

```python
@dataclass
class Settings:
    """统一配置 - 从环境变量加载"""

    # LLM 配置
    provider: str = "openai"           # openai | anthropic | ollama
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str = ""
    timeout: float = 60.0

    # Agent 配置
    agent_id: str = "default"
    session_id: str = ""               # 自动生成
    system_prompt: str = ""

    # 记忆配置
    memory_root: str = "memory_store"
    working_memory_turns: int = 6
    summary_update_interval: int = 3

    # MCP 配置
    mcp_enabled: bool = True
    mcp_server_name: str = "fiagent-finance-tools"
    mcp_server_command: str = "python"
    mcp_server_args: list[str] = ["-m", "tools.mcp_server"]
    tool_timeout_seconds: float = 90.0

    # 日志配置
    log_enabled: bool = True
    log_level: str = "INFO"
    log_file: str = "logs/fiagent.log"
    log_to_console: bool = False
    log_messages: bool = False
    log_messages_file: str = "logs/messages.log"

    @classmethod
    def from_env(cls) -> "Settings":
        """从 .env 文件和环境变量加载"""
```

### 4.2 事件系统

```python
class Event:
    """事件基类"""
    timestamp: datetime
    event_type: str
    source: str
    data: dict

class EventBus:
    """事件总线"""
    
    def subscribe(self, event_type: str, handler: Callable) -> None:
        """订阅事件"""
        
    def publish(self, event: Event) -> None:
        """发布事件"""
        
    def unsubscribe(self, event_type: str, handler: Callable) -> None:
        """取消订阅"""

# 关键事件
class Events:
    RUNTIME_START = "runtime.start"
    RUNTIME_END = "runtime.end"
    TOOL_CALL_START = "tool.call.start"
    TOOL_CALL_END = "tool.call.end"
    MEMORY_RETRIEVE = "memory.retrieve"
    MEMORY_STORE = "memory.store"
    LLM_CALL_START = "llm.call.start"
    LLM_CALL_END = "llm.call.end"
```

### 4.3 存储系统

```python
class MemoryStore:
    """记忆存储抽象层"""
    
    def save_turn(
        self,
        agent_id: str,
        session_id: str,
        turn: ConversationTurn
    ) -> None:
        """保存单轮对话"""
        
    def load_turns(
        self,
        agent_id: str,
        session_id: str,
        limit: int = 100
    ) -> list[ConversationTurn]:
        """加载对话历史"""
        
    def search(
        self,
        query: str,
        agent_id: str = None,
        top_k: int = 10
    ) -> list[ConversationTurn]:
        """搜索对话"""

# 具体实现
class FileMemoryStore(MemoryStore):
    """基于文件系统的存储"""
    # 文件结构：
    # memory_store/
    #   ├── agent_id1/
    #   │   ├── session_id1/
    #   │   │   ├── turns/
    #   │   │   ├── summary/
    #   │   │   └── metadata.json
    #   │   └── session_id2/
    #   └── agent_id2/

class VectorMemoryStore(MemoryStore):
    """向量数据库存储（用于 L3 Archive）"""
    # 使用 Faiss, Milvus 或其他向量数据库
```

---

## 5. 数据结构

### 5.1 核心数据类

```python
@dataclass
class ConversationTurn:
    """单轮对话"""
    turn_id: str
    timestamp: str           # ISO 格式
    user_input: str
    agent_response: str

@dataclass
class MemoryRetrievalResult:
    """记忆检索结果"""
    summary: str             # L2 摘要
    recent_turns: list[ConversationTurn]  # L1 近期对话
    metadata: dict           # L1 字符数、轮次数等

@dataclass
class ToolResult:
    """工具执行结果"""
    tool_name: str
    success: bool
    result: str | None       # JSON 字符串
    error: str | None
    execution_time_ms: float
    source: str              # "mcp" | "local"
    server_name: str | None  # MCP server 名称

@dataclass
class ToolSchema:
    """工具 Schema"""
    name: str
    description: str
    parameters: dict         # JSON Schema
    required: list[str]
    source: str              # "mcp" | "local"
    server_name: str | None

@dataclass
class LLMResponse:
    """LLM 响应"""
    content: str             # 文本内容
    tool_calls: list[LLMToolCall]  # 工具调用请求
    assistant_message: dict | None  # 原始 assistant message

@dataclass
class LLMToolCall:
    """LLM 工具调用"""
    id: str
    name: str
    arguments: dict

@dataclass
class ExecutionContext:
    """执行上下文"""
    agent_id: str
    session_id: str
    turn_id: str
    user_input: str
    memory: MemoryRetrievalResult
    tools_available: list[ToolSchema]
    executed_tools: list[ToolResult]
    llm_messages: list[dict]
    current_step: str
```

---

## 6. 文件结构

```
fiAgent/
├── DESIGN.md                    # 本文档
├── requirements.txt             # 依赖列表
├── .env.example                 # 环境变量模板
├── main.py                      # 主入口
├── fi_logging.py                # 日志配置
│
├── config/
│   ├── __init__.py
│   └── settings.py              # Settings dataclass
│
├── memory/
│   ├── __init__.py
│   ├── base.py                  # 数据结构 (ConversationTurn, MemoryRetrievalResult)
│   ├── working_memory.py        # L1 工作记忆
│   ├── summary_memory.py        # L2 摘要记忆
│   └── manager.py               # MemoryManager
│
├── tools/
│   ├── __init__.py
│   ├── registry.py              # ToolRegistry
│   ├── mcp_client.py            # MCPToolClient (短连接 stdio)
│   ├── mcp_registry.py          # MCPToolRegistrar
│   ├── executor.py              # ToolExecutor
│   ├── schemas.py               # ToolResult 数据结构
│   └── finance/
│       ├── __init__.py
│       └── akshare_finance.py   # AkShare 财经数据工具
│
├── Actions/                     # 回测系统（解耦模块）
│   ├── __init__.py
│   ├── data/                    # 缓存的股票数据
│   └── scripts/
│       ├── run_backtest.py      # 回测运行器
│       ├── data_fetcher.py      # 数据获取（AkShare）
│       └── strategies/          # 策略库
│           ├── __init__.py
│           ├── ma_cross.py      # 双均线金叉死叉
│           ├── ma_cross_adx.py  # 均线 + ADX 过滤
│           ├── atr_trend.py     # ATR 趋势跟踪
│           ├── bollinger_breakout.py  # 布林带突破
│           ├── momentum_multi.py      # 多因子动量
│           └── turtle.py        # 海龟交易法则
│
├── runtime/
│   ├── __init__.py
│   ├── agent_runtime.py         # AgentRuntime
│   └── context.py               # ExecutionContext
│
├── llm/
│   ├── __init__.py
│   ├── client.py                # BaseLLMClient
│   ├── factory.py               # LLMFactory
│   └── schemas.py               # LLMResponse, LLMToolCall
│
├── storage/
│   └── __init__.py              # FileStore
│
├── tests/
│   ├── __init__.py
│   ├── test_akshare_finance.py
│   └── test_akshare_api.py
│
├── examples/
│   ├── basic_usage.py
│   ├── memory_persistence.py
│   ├── tool_usage.py
│   └── mcp_tool_usage.py
│
├── logs/                        # 日志目录
│   ├── fiagent.log
│   ├── mcp_server.log
│   └── messages.log
│
└── memory_store/                # 记忆存储目录
    └── {agent_id}/
        └── {session_id}/
            └── l2/
                ├── history.json
                └── summary.json
```

---

## 7. 实现状态

### Phase 1: 基础框架 ✅
- [x] 配置系统 (Settings, .env)
- [x] 基础记忆系统 (L1 Working + L2 Summary)
- [x] LLM 客户端 (OpenAI, Anthropic)
- [x] AgentRuntime 核心逻辑

### Phase 2: MCP 工具系统 ✅
- [x] ToolRegistry
- [x] MCPToolClient (stdio 短连接)
- [x] ToolExecutor
- [x] MCP Server (fiagent-finance-tools)
- [x] AkShare 财经数据工具

### Phase 3: 回测系统 (Actions) ✅
- [x] 数据获取 (data_fetcher.py, AkShare)
- [x] 回测引擎 (run_backtest.py, Backtrader)
- [x] 策略库 (6 个策略)
  - ma_cross: 双均线金叉死叉
  - ma_cross_adx: 均线 + ADX 过滤
  - atr_trend: ATR 趋势跟踪
  - bollinger_breakout: 布林带突破
  - momentum_multi: 多因子动量
  - turtle: 海龟交易法则

### Phase 4: 高级记忆功能 🔲
- [ ] User Profile (用户画像, L0)
- [ ] 语义触发更新机制
- [ ] 实体提取器

### Phase 5: Actions MCP Server 🔲
- [ ] 将 Actions 注册为独立 MCP Server
- [ ] list_strategies / run_backtest / create_strategy 工具
- [ ] 多 MCP Server 协同

### Phase 6: 测试与优化 🔲
- [ ] 单元测试
- [ ] 集成测试
- [ ] 性能优化

---

## 8. 关键设计决策

### 8.1 内存 vs 持久化
- **L0/L1**：完全内存，每次 session 清空
- **L2**：混合模式，活跃数据内存，完整数据文件存储
- **L3**：完全持久化，向量数据库存储

### 8.2 同步 vs 异步
- 核心 `invoke()` 使用同步 API（便于集成）
- 支持异步版本 `ainvoke()` 供高级用户
- 工具执行使用可选的异步执行

### 8.3 MCP 集成策略
- 支持多个并行的 MCP 服务器
- 工具调用前验证 JSON Schema
- 失败自动降级到不使用工具

### 8.4 扩展性
- 所有核心功能基于抽象基类
- 支持自定义存储、LLM、工具实现
- 插件化的事件处理系统

---

## 9. 参考与依赖

### 依赖库
```
# LLM
openai>=1.0.0

# MCP
mcp>=1.0.0

# 金融数据
akshare>=1.10.0

# 回测框架
backtrader>=1.9.78
pandas>=2.0.0

# 数据处理
python-dotenv>=1.0.0
```

### 参考项目
- **MCP Protocol**: 标准化工具接口 (modelcontextprotocol.io)
- **Backtrader**: Python 回测框架
- **AkShare**: 开源金融数据接口

---

## 10. 下一步

1. ✅ 设计文档编写（当前）
2. 编写配置系统和基础框架
3. 实现记忆管理器
4. 集成 LLM 客户端
5. 开发 MCP 工具系统
6. 编写使用文档和示例

