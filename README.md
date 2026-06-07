# fiAgent v0 - README

A lightweight, feature-rich Agent Runtime framework with two-layer memory system, LLM integration, and tool support.

## Features

鉁?**Two-Layer Memory**
- L1 Working Memory: Recent conversation history (in-memory, fast)
- L2 Summary Memory: Compressed summary with history (persistent)

馃 **LLM Integration**
- Support for OpenAI, Anthropic, and compatible APIs
- Pluggable LLM client architecture

馃洜锔?**Tool System**
- Extensible tool registry
- Mock tools for demonstration
- Ready for real MCP integration

馃摑 **Conversation Tracking**
- Persistent session storage
- Multi-session support
- Structured logging and monitoring

## Quick Start

### 1. Installation

```bash
# Clone or navigate to fiAgent directory
cd fiAgent

# Install dependencies
pip install -r requirements.txt
```

### 2. Configuration

```bash
# Copy example environment file
cp .env.example .env

# Edit .env with your API key
# LLM_PROVIDER=openai
# LLM_API_KEY=sk-your-api-key
```

### 3. Run Interactive Mode

```bash
python main.py
```

**Commands in interactive mode**:
- `quit` or `exit`: Exit program
- `clear`: Clear memory for current session
- `memory`: Show current memory state

**Example conversation**:
```
You: What is artificial intelligence?
Agent: Artificial intelligence is... [response]

You: Tell me more
Agent: [response includes context from previous turn]

You: memory
[Current Memory State]
Recent turns: 2
Summary: ## Conversation Summary...

You: quit
Goodbye!
```

### 4. Run Examples

```bash
# Basic usage with memory
python examples/basic_usage.py

# Tool integration
python examples/tool_usage.py

# Memory persistence across sessions
python examples/memory_persistence.py
```

## Project Structure

```
fiAgent/
鈹溾攢鈹€ config/              # Configuration management
鈹溾攢鈹€ storage/             # File persistence
鈹溾攢鈹€ memory/              # L1 & L2 memory system
鈹溾攢鈹€ llm/                 # LLM client integration
鈹溾攢鈹€ tools/               # Tool registry and execution
鈹溾攢鈹€ runtime/             # Main runtime engine
鈹溾攢鈹€ fi_logging.py        # Logging configuration
鈹溾攢鈹€ main.py              # Interactive CLI entry point
鈹溾攢鈹€ examples/            # Usage examples
鈹斺攢鈹€ docs/                # Documentation
    鈹溾攢鈹€ v0_DESIGN.md     # Complete design document
    鈹斺攢鈹€ MODULES.md       # Module reference
```

## Architecture Overview

### Execution Flow

```
User Input
    鈫?
Memory Retrieve (L1 + L2)
    鈫?
Build Messages (with context)
    鈫?
LLM Invoke
    鈫?
Tool Detection & Execution (if needed)
    鈫?
Memory Store (save turn + maybe update summary)
    鈫?
Return Response
```

### Two-Layer Memory

**L1 Working Memory**
- Keeps last N turns in memory (default: 6)
- Fast in-memory access
- Cleared on program exit

**L2 Summary Memory**
- Persistent file storage
- Compressed conversation summary
- Updated periodically (default: every 3 turns)
- Survives across sessions

## Configuration

### Environment Variables

```bash
# LLM Configuration
LLM_PROVIDER=openai                    # or "anthropic"
LLM_MODEL=gpt-4o-mini                  # Model identifier
LLM_API_KEY=sk-xxx                     # Your API key
LLM_BASE_URL=                          # Optional: custom endpoint

# Agent Configuration
AGENT_ID=agent_demo                    # Unique agent ID
SESSION_ID=                            # Auto-generated if empty

# Memory Configuration
MEMORY_ROOT=memory_store               # Storage directory
WORKING_MEMORY_TURNS=6                 # L1 max turns
SUMMARY_UPDATE_INTERVAL=3              # L2 update frequency

# Logging Configuration
LOG_ENABLED=false                      # Enable logging
LOG_LEVEL=INFO                         # Log level
LOG_TO_CONSOLE=true                    # Console output
```

## Module Overview

| Module | Purpose |
|--------|---------|
| **config** | Settings and configuration management |
| **storage** | JSON file persistence |
| **memory** | L1 working + L2 summary memory coordination |
| **llm** | LLM client abstraction and factory |
| **tools** | Tool registry and execution (mock in v0) |
| **runtime** | Main orchestration engine |
| **logging** | Structured logging |

See [MODULES.md](docs/MODULES.md) for detailed module documentation.

## Usage Examples

### Basic Usage

```python
from config import Settings
from runtime import AgentRuntime

# Load settings from .env
settings = Settings.from_env()

# Create runtime
runtime = AgentRuntime(settings)

# Invoke agent
response = runtime.invoke("What is AI?")
print(response)

# Second turn has memory of first
response2 = runtime.invoke("Tell me more")
print(response2)
```

### Custom Configuration

```python
from config import Settings
from runtime import AgentRuntime

# Create settings programmatically
settings = Settings(
    provider="openai",
    model="gpt-4o-mini",
    api_key="sk-xxx",
    agent_id="my_agent",
    session_id="demo_session",
    working_memory_turns=10
)

runtime = AgentRuntime(settings)
response = runtime.invoke("Hello!")
print(response)
```

### Check Memory Status

```python
# After running some turns...
memory_result = runtime.memory.retrieve()

print(f"Recent turns: {len(memory_result['recent_turns'])}")
print(f"Summary: {memory_result['summary']}")
print(f"L1 size: {memory_result['metadata']['l1_chars']} chars")
```

### Clear Memory

```python
runtime.clear_memory()  # Clears current session
```

## Memory Storage

Memory is stored in JSON files under `memory_store/`:

```
memory_store/
鈹斺攢鈹€ {agent_id}/
    鈹斺攢鈹€ {session_id}/
        鈹溾攢鈹€ l1/
        鈹?  鈹斺攢鈹€ working.json          # L1 state
        鈹溾攢鈹€ l2/
        鈹?  鈹溾攢鈹€ summary.json          # L2 summary
        鈹?  鈹斺攢鈹€ history.json          # L2 history
        鈹斺攢鈹€ metadata.json             # Session metadata
```

You can reload a previous session by using the same `agent_id` and `session_id`.

## Tools

Tool execution now uses an MCP-first path. `AgentRuntime` connects to the
configured MCP server, discovers tools, registers them in `ToolRegistry`, and
executes calls through `ToolExecutor`.

Current demo MCP tool:

1. **http_get_baidu**: HTTP GET `https://www.baidu.com`
   - `runtime.execute_tool("http_get_baidu", {})`

The MCP path is available through the runtime and CLI. LLM-native function
calling is still planned as a follow-up.

## Logging

Configure logging via environment or code:

```bash
# Via environment
LOG_ENABLED=true
LOG_LEVEL=DEBUG
LOG_TO_CONSOLE=true
```

```python
# Via code
from fi_logging import configure_logging, get_logger
import logging

configure_logging(
    level=logging.DEBUG,
    log_file="logs/agent.log",
    log_to_console=True
)
```

## Supported LLM Providers

### OpenAI
```bash
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
LLM_API_KEY=sk-xxx
```

### Anthropic
```bash
LLM_PROVIDER=anthropic
LLM_MODEL=claude-3-5-sonnet-20241022
LLM_API_KEY=sk-ant-xxx
```

## Performance

Typical latencies:
- Memory retrieve: 2-5ms
- LLM invoke: 200-1000ms
- Memory write: 5-20ms
- **Total per turn: 210-1035ms**

## Known Limitations

- Tool execution is MCP-backed, but not yet connected to LLM-native tool calling
- No semantic search in L2 (planned for v1)
- Single-threaded (suitable for single-user, not production)
- MCP client currently uses short-lived stdio sessions

## Architecture

For detailed architecture and design documentation, see:
- [v0_DESIGN.md](docs/v0_DESIGN.md) - Complete design document with all details
- [MODULES.md](docs/MODULES.md) - Quick module reference
- [MCP_IMPLEMENTATION.md](docs/MCP_IMPLEMENTATION.md) - Current MCP tool path

## Contributing

To extend fiAgent:

1. **Add LLM Provider**: Extend `BaseLLMClient` in `llm/client.py`
2. **Add Tools**: Register with `ToolRegistry.register()`
3. **Customize Memory**: Extend `BaseMemory` in `memory/base.py`
4. **Add Features**: Follow existing module patterns

## Troubleshooting

**Q: ImportError for openai/anthropic?**  
A: `pip install openai` or `pip install anthropic`

**Q: KeyError for LLM_API_KEY?**  
A: Create/edit `.env` file with your API key

**Q: Memory not persisting?**  
A: Ensure `memory_store` directory is writable and use same `session_id`

**Q: Tools not executing?**  
A: v0 uses mock tools; they're for demonstration. Check logs for details.

## License

MIT License - See LICENSE file (or create as needed)

## Support

For issues, questions, or feature requests, see documentation or examples.

---

**fiAgent v0** - A lightweight foundation for building intelligent agents with memory.
