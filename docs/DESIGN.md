# fiAgent - Agent Runtime 设计文档

## 1. 概述

fiAgent 是一个基于 agentDesign 设计理念，进阶完善的 Agent Runtime 框架。核心目标是实现一个高效、可扩展的 AI Agent 执行引擎，集成了**多层级记忆系统**、**MCP 工具集成**以及**灵活的运行时内核**。

### 核心特性
- **多层级记忆机制**（L0/L1/L2/L3）：快速访问、相关性检索、智能总结、深度归档
- **MCP 集成**：通过 Model Context Protocol 接入外部工具和数据源
- **模块化运行时**：可插拔的 LLM 客户端、工具执行引擎、事件系统
- **完整的生命周期管理**：初始化、执行、状态管理、清理

---

## 2. 架构设计

### 2.1 整体架构图

```
┌─────────────────────────────────────────────────────────────┐
│                    User Application                          │
└───────────────────────┬─────────────────────────────────────┘
                        │
        ┌───────────────┴───────────────┐
        │                               │
┌───────▼────────┐          ┌──────────▼──────────┐
│  Config/Setup  │          │   AgentRuntime      │
│                │          │   (Main Engine)     │
└────────────────┘          └──────────┬──────────┘
                                   │   │   │
                  ┌────────────────┼───┼───┼────────────────┐
                  │                │   │   │                │
        ┌─────────▼────────┐  │   │   │  ┌───────▼──────────┐
        │ Memory System    │  │   │   │  │  Tool System     │
        │ (L0/L1/L2/L3)    │  │   │   │  │  (MCP Executor)  │
        └──────────────────┘  │   │   │  └──────────────────┘
                              │   │   │
                   ┌──────────┼───┼───┼─────────┐
                   │          │   │   │         │
              ┌────▼──┐  ┌────▼───┐ ▼─────┐  ┌─▼─────┐
              │LLM    │  │Message │Event  │  │Logger │
              │Client │  │Builder │System │  │       │
              └───────┘  └────────┘───────┘  └───────┘
```

### 2.2 模块组成

| 模块 | 职责 | 关键类 |
|------|------|--------|
| **memory** | 多层级记忆管理 | `MemoryManager`, `WorkingMemory`, `SessionMemory`, `SummaryMemory`, `ArchiveMemory` |
| **tools** | MCP 工具集成与执行 | `ToolRegistry`, `MCPClient`, `ToolExecutor` |
| **runtime** | 主运行时引擎 | `AgentRuntime`, `ExecutionContext` |
| **llm** | LLM 客户端 | `BaseLLMClient`, `OpenAIClient`, `AnthropicClient`, `LLMFactory` |
| **config** | 配置管理 | `Settings`, `AgentConfig` |
| **events** | 事件系统 | `EventBus`, `EventHandler` |
| **storage** | 持久化存储 | `FileStorage`, `MemoryStore` |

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
┌──────────────────────────────────────────┐
│      AgentRuntime                        │
│  invoke(user_input) -> response          │
└──────────────────┬───────────────────────┘
                   │
            ┌──────▼───────┐
            │Tool Selector │ (决定用哪个工具)
            └──────┬───────┘
                   │
        ┌──────────┴──────────┐
        │                     │
   ┌────▼────┐         ┌──────▼──────┐
   │ LLM Call │         │MCPExecutor  │
   │          │         │             │
   └──────────┘         └──────┬──────┘
                                │
            ┌───────────────────┼───────────────┐
            │                   │               │
      ┌─────▼────┐        ┌─────▼────┐   ┌─────▼────┐
      │ MCP Tool │        │ MCP Tool │   │ MCP Tool │
      │ Server 1 │        │ Server 2 │   │ Server N │
      └──────────┘        └──────────┘   └──────────┘
```

#### ToolRegistry 设计

```python
class ToolRegistry:
    """工具注册表"""
    
    def register(self, tool_config: ToolConfig) -> None:
        """注册一个 MCP 工具"""
        
    def get_tools(self, category: str = None) -> list[ToolSchema]:
        """获取可用工具列表"""
        
    def invoke_tool(self, tool_name: str, args: dict) -> Any:
        """执行指定工具"""
        
    def get_tool_schema(self, tool_name: str) -> ToolSchema:
        """获取工具的 JSON Schema"""
```

#### MCPClient 设计

```python
class MCPClient:
    """MCP 客户端 - 与 MCP 服务器通信"""
    
    def __init__(self, server_url: str, timeout: float = 30):
        pass
        
    def list_resources(self) -> list[Resource]:
        """列出可用资源"""
        
    def list_tools(self) -> list[Tool]:
        """列出可用工具"""
        
    def call_tool(self, tool_name: str, args: dict) -> str:
        """调用工具"""
```

#### ToolExecutor 设计

```python
class ToolExecutor:
    """工具执行器 - 管理工具的调用和结果"""
    
    def execute(
        self,
        tool_name: str,
        args: dict,
        timeout: float = 30,
        retry_count: int = 3
    ) -> ToolResult:
        """执行工具调用"""
        
    def execute_batch(
        self,
        tools: list[tuple[str, dict]]
    ) -> list[ToolResult]:
        """并行执行多个工具"""
        
    def validate_args(self, tool_name: str, args: dict) -> bool:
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
    │ - L0/L1/L2/L3   │
    └──────┬──────────┘
           │
    ┌──────▼──────────┐
    │ 3. Plan & Tool  │
    │ Selection       │
    │ - 决定是否用工具 │
    └──────┬──────────┘
           │
    ┌──────▼──────────────┐
    │ 4a. Execute Tool    │ (可选)
    │     (if needed)     │
    └──────┬──────────────┘
           │
    ┌──────▼──────────────┐
    │ 4b. Invoke LLM      │
    │     - 构建消息      │
    │     - 调用模型      │
    └──────┬──────────────┘
           │
    ┌──────▼──────────────┐
    │ 5. Post-Process     │
    │     - 提取 JSON     │
    │     - 验证内容      │
    └──────┬──────────────┘
           │
    ┌──────▼──────────────┐
    │ 6. Store Memory     │
    │     - 保存对话      │
    │     - 更新摘要      │
    └──────┬──────────────┘
           │
           ▼
       response
```

#### AgentRuntime 核心方法

```python
class AgentRuntime:
    """主运行时引擎"""
    
    def __init__(self, config: AgentConfig):
        self.config = config
        self.memory = MemoryManager(config)
        self.llm = LLMFactory.create(config.llm_config)
        self.tool_executor = ToolExecutor(config.tool_config)
        self.event_bus = EventBus()
        
    def invoke(self, user_input: str, context: dict = None) -> str:
        """
        主调用接口
        
        Args:
            user_input: 用户输入
            context: 额外上下文
            
        Returns:
            Agent 响应
        """
        
    def plan_and_execute(self, goal: str) -> ExecutionResult:
        """
        规划和执行（高级API）
        
        支持多步任务执行
        """
        
    def run_agentic_loop(
        self,
        max_iterations: int = 10,
        timeout: float = None
    ) -> ExecutionResult:
        """
        运行完整的 Agent 循环
        - 支持工具调用
        - 支持反思和重试
        """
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
class MemoryConfig:
    """记忆配置"""
    working_memory_turns: int = 6
    session_memory_path: str = "./memory_store"
    summary_update_interval: int = 3
    l1_max_chars_warn: int = 12000
    l2_recall_limit: int = 10
    l3_vector_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    enable_compression: bool = True

@dataclass
class LLMConfig:
    """LLM 配置"""
    provider: str  # "openai", "anthropic", "ollama", etc.
    model: str
    api_key: str = ""
    base_url: str = None
    timeout: float = 60.0
    temperature: float = 0.7
    max_tokens: int = 2000

@dataclass
class ToolConfig:
    """工具配置"""
    mcp_servers: list[dict]  # MCP 服务器列表
    enable_tool_use: bool = True
    max_tool_calls_per_turn: int = 5
    tool_timeout: float = 30.0

@dataclass
class AgentConfig:
    """Agent 总配置"""
    agent_id: str
    session_id: str = ""
    system_prompt: str = "You are a helpful AI assistant."
    memory_config: MemoryConfig
    llm_config: LLMConfig
    tool_config: ToolConfig
    logging_config: LoggingConfig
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
    timestamp: datetime
    user_input: str
    user_metadata: dict = None
    agent_response: str = None
    tools_used: list[str] = None
    memory_retrieved: dict = None
    execution_time_ms: float = None

@dataclass
class MemoryRetrievalResult:
    """记忆检索结果"""
    summary: str
    recent_turns: list[ConversationTurn]
    relevant_history: list[ConversationTurn]
    metadata: dict  # L1/L2/L3 触发信息、大小警告等

@dataclass
class ToolResult:
    """工具执行结果"""
    tool_name: str
    success: bool
    result: Any
    error: str = None
    execution_time_ms: float = None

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
│
├── config/
│   ├── __init__.py
│   ├── settings.py             # Settings dataclass
│   └── agent_config.py         # AgentConfig dataclass
│
├── memory/
│   ├── __init__.py
│   ├── base.py                 # BaseMemory 抽象类
│   ├── working_memory.py       # L1 工作记忆
│   ├── session_memory.py       # L2 会话记忆
│   ├── summary_memory.py       # 摘要记忆
│   ├── archive_memory.py       # L3 归档记忆（新增）
│   ├── manager.py              # MemoryManager
│   └── utils.py                # 记忆工具函数
│
├── tools/
│   ├── __init__.py
│   ├── base.py                 # BaseTool 抽象类
│   ├── registry.py             # ToolRegistry
│   ├── mcp_client.py           # MCPClient
│   ├── executor.py             # ToolExecutor
│   └── schemas.py              # Tool 数据结构
│
├── runtime/
│   ├── __init__.py
│   ├── agent_runtime.py        # AgentRuntime
│   ├── executor.py             # 任务执行器（新增）
│   ├── context.py              # ExecutionContext
│   └── lifecycle.py            # 生命周期管理
│
├── llm/
│   ├── __init__.py
│   ├── client.py               # BaseLLMClient
│   ├── openai_client.py        # OpenAI 实现
│   ├── anthropic_client.py     # Anthropic 实现
│   ├── factory.py              # LLMFactory
│   └── response.py             # LLM 响应类
│
├── storage/
│   ├── __init__.py
│   ├── base.py                 # BaseStore 抽象类
│   ├── file_store.py           # 文件系统存储
│   ├── vector_store.py         # 向量存储
│   └── schema.py               # 存储数据结构
│
├── events/
│   ├── __init__.py
│   ├── event.py                # Event 基类
│   ├── bus.py                  # EventBus
│   └── handlers.py             # 事件处理器
│
├── logging/
│   ├── __init__.py
│   └── logger.py               # 日志配置（参考 agentDesign）
│
├── tests/
│   ├── __init__.py
│   ├── test_memory.py
│   ├── test_tools.py
│   ├── test_runtime.py
│   └── conftest.py
│
└── examples/
    ├── basic_usage.py          # 基础使用示例
    ├── with_tools.py           # 使用工具示例
    └── agentic_loop.py         # Agent 循环示例
```

---

## 7. 实现优先级

### Phase 1: 基础框架 (Week 1)
- [ ] 配置系统
- [ ] 基础记忆系统（L0/L1）
- [ ] LLM 客户端基础实现
- [ ] AgentRuntime 核心逻辑

### Phase 2: 存储与高级记忆 (Week 2)
- [ ] 文件存储实现
- [ ] L2/L3 记忆实现
- [ ] 摘要生成与更新
- [ ] 向量搜索集成

### Phase 3: MCP 工具系统 (Week 2-3)
- [ ] ToolRegistry 实现
- [ ] MCPClient 实现
- [ ] ToolExecutor 实现
- [ ] MCP 服务器集成示例

### Phase 4: 高级功能 (Week 3-4)
- [ ] 事件系统
- [ ] Agent 循环实现
- [ ] 多步规划与执行
- [ ] 错误处理和重试机制

### Phase 5: 测试与文档 (Week 4)
- [ ] 单元测试
- [ ] 集成测试
- [ ] API 文档
- [ ] 使用示例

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
anthropic>=0.12.0

# 向量与搜索
sentence-transformers>=2.2.0
faiss-cpu>=1.7.0

# 数据处理
pydantic>=2.0.0
msgspec>=0.18.0  # 高性能序列化

# MCP
mcp>=0.0.1  # 待定

# 日志
loguru>=0.7.0

# 异步
aiohttp>=3.8.0
asyncio-contextmanager>=1.0.0

# 其他
python-dotenv>=1.0.0
pyyaml>=6.0
```

### 参考项目
- **agentDesign**: 三层记忆、LLM 客户端管理、事件日志
- **LangChain**: Agent 执行框架、工具集成
- **Anthropic Claude**: 工具使用 API
- **MCP Protocol**: 标准化工具接口

---

## 10. 下一步

1. ✅ 设计文档编写（当前）
2. 编写配置系统和基础框架
3. 实现记忆管理器
4. 集成 LLM 客户端
5. 开发 MCP 工具系统
6. 编写使用文档和示例

