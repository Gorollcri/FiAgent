"""Agent Runtime - Main execution engine."""
from __future__ import annotations

import sys
import uuid
import json
from time import perf_counter
from typing import Any
from fi_logging import get_logger, get_message_logger, log_json

from config import Settings
from memory import MemoryManager, WorkingMemory, SummaryMemory
from llm import BaseLLMClient, LLMFactory, LLMToolCall
from tools import MCPToolClient, MCPToolRegistrar, ToolExecutor, ToolRegistry

from .context import ExecutionContext

# Multi-turn tool calling limits
MAX_TOOL_ROUNDS = 5
# Context window warning threshold (rough estimate, in "tokens")
CONTEXT_WINDOW_WARN_TOKENS = 100_000
CONTEXT_WINDOW_CRITICAL_TOKENS = 120_000


class TerminalStatus:
    """Terminal status display with colors and icons."""

    # ANSI color codes
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    CYAN = "\033[96m"
    MAGENTA = "\033[95m"

    # Emoji icons (may fail on Windows GBK terminals)
    ICONS_EMOJI = {
        "thinking": f"{CYAN}🧠{RESET}",
        "tool": f"{YELLOW}🔧{RESET}",
        "retry": f"{YELLOW}🔄{RESET}",
        "success": f"{GREEN}✓{RESET}",
        "error": f"{RED}✗{RESET}",
        "info": f"{BLUE}ℹ{RESET}",
        "llm": f"{MAGENTA}🤖{RESET}",
        "memory": f"{CYAN}📝{RESET}",
    }

    # Safe ASCII fallback icons
    ICONS_SAFE = {
        "thinking": f"{CYAN}[...]{RESET}",
        "tool": f"{YELLOW}[>]{RESET}",
        "retry": f"{YELLOW}[R]{RESET}",
        "success": f"{GREEN}[OK]{RESET}",
        "error": f"{RED}[X]{RESET}",
        "info": f"{BLUE}[i]{RESET}",
        "llm": f"{MAGENTA}[L]{RESET}",
        "memory": f"{CYAN}[M]{RESET}",
    }

    @classmethod
    def print(cls, status: str, detail: str = "", status_type: str = "info") -> None:
        """Print formatted status to terminal.

        Args:
            status: Main status message
            detail: Additional detail text
            status_type: One of 'thinking', 'tool', 'retry', 'success', 'error', 'info', 'llm', 'memory'
        """
        # Try emoji first, fall back to safe icons on encoding error
        for icons in [cls.ICONS_EMOJI, cls.ICONS_SAFE]:
            try:
                icon = icons.get(status_type, icons["info"])
                detail_str = f" {cls.DIM}({detail}){cls.RESET}" if detail else ""
                line = f"\r{icon} {status}{detail_str}"
                print(line, flush=True)
                return
            except UnicodeEncodeError:
                continue

        # Ultimate fallback: plain text
        print(f"\r[{status_type}] {status} ({detail})", flush=True)

    @classmethod
    def clear_line(cls) -> None:
        """Clear the current terminal line."""
        sys.stdout.write("\r\033[K")
        sys.stdout.flush()


class AgentRuntime:
    """Main Agent Runtime engine."""

    def __init__(
        self,
        settings: Settings,
        llm_client: BaseLLMClient = None,
        memory_manager: MemoryManager = None,
        tool_executor: ToolExecutor = None,
    ):
        """Initialize Agent Runtime.

        Args:
            settings: Settings configuration
            llm_client: LLM client (auto-created if not provided)
            memory_manager: Memory manager (auto-created if not provided)
            tool_executor: Tool executor (auto-created if not provided)
        """
        self.settings = settings
        self.agent_id = settings.agent_id
        self.session_id = settings.session_id
        self.system_prompt = settings.system_prompt
        self.logger = get_logger()
        self.message_logger = get_message_logger()

        # Initialize LLM
        self.llm = llm_client or LLMFactory.create(settings)
        self.logger.info(f"Using LLM: {self.llm.provider_name} / {self.llm.model}")

        # Initialize Memory
        if memory_manager is None:
            working_memory = WorkingMemory(max_turns=settings.working_memory_turns)
            summary_memory = SummaryMemory(
                agent_id=settings.agent_id,
                root=settings.memory_root,
            )
            memory_manager = MemoryManager(
                agent_id=settings.agent_id,
                session_id=settings.session_id,
                working=working_memory,
                summary=summary_memory,
                summary_update_interval=settings.summary_update_interval,
            )
            # Load existing session
            memory_manager.load_session()

        self.memory = memory_manager
        self.logger.info(f"Memory initialized for session {self.session_id}")

        # Initialize Tools
        if tool_executor is None:
            tool_executor = self._build_tool_executor()

        self.tool_executor = tool_executor
        self.logger.info(
            f"Tool executor initialized with {len(tool_executor.registry.get_all_tools())} tools"
        )

    def _build_tool_executor(self) -> ToolExecutor:
        """Build registry, discover MCP tools, and create the executor."""
        registry = ToolRegistry()
        mcp_clients: dict[str, MCPToolClient] = {}

        if self.settings.mcp_enabled:
            client = MCPToolClient(
                server_name=self.settings.mcp_server_name,
                command=self.settings.mcp_server_command,
                args=self.settings.mcp_server_args or [],
            )
            try:
                tools = client.list_tools(
                    timeout_seconds=self.settings.tool_timeout_seconds
                )
                MCPToolRegistrar(registry).register_tools(
                    server_name=self.settings.mcp_server_name,
                    tools=tools,
                )
                mcp_clients[self.settings.mcp_server_name] = client
            except Exception as exc:
                self.logger.error(
                    f"mcp.discovery.failed server={self.settings.mcp_server_name} "
                    f"timeout_seconds={self.settings.tool_timeout_seconds:.1f} "
                    f"error={type(exc).__name__}: {exc}"
                )

        return ToolExecutor(registry, mcp_clients=mcp_clients)

    def invoke(self, user_input: str) -> str:
        """Main invocation interface.

        Args:
            user_input: User's input text

        Returns:
            Agent's response text
        """
        started_at = perf_counter()
        turn_id = str(uuid.uuid4())[:8]

        self.logger.info(
            f"runtime.invoke.start agent_id={self.agent_id} "
            f"turn={turn_id} user_chars={len(user_input)}"
        )

        TerminalStatus.print("Processing your request...", f"turn={turn_id}", "thinking")

        # 1. Retrieve memory
        memory_started = perf_counter()
        self.logger.info(f"runtime.memory.retrieve.start turn={turn_id}")
        TerminalStatus.print("Retrieving memory...", "", "memory")
        memory_result = self.memory.retrieve(user_input)
        memory_time = (perf_counter() - memory_started) * 1000
        self.logger.info(
            f"runtime.memory.retrieve.done turn={turn_id} elapsed_ms={memory_time:.2f} "
            f"recent_turns={len(memory_result.get('recent_turns', []))} "
            f"summary_chars={len(memory_result.get('summary', ''))}"
        )

        # 2. Build messages and tool schemas
        messages_started = perf_counter()
        messages = self._build_messages(user_input, memory_result)
        llm_tools = self._build_llm_tools()
        messages_time = (perf_counter() - messages_started) * 1000
        self.logger.info(
            f"runtime.messages.build.done turn={turn_id} elapsed_ms={messages_time:.2f} "
            f"message_count={len(messages)} tool_count={len(llm_tools)}"
        )
        log_json(
            self.message_logger,
            "runtime.messages.payload",
            {
                "turn_id": turn_id,
                "messages": messages,
                "tools": llm_tools,
            },
        )

        # 3. Call LLM with multi-round tool execution loop
        llm_started = perf_counter()
        tool_round = 0
        seen_tool_calls: set[str] = set()  # for loop detection
        response = ""

        try:
            # Context window pre-check
            self._check_context_window(messages, turn_id)

            self.logger.info(
                f"runtime.llm.invoke.start turn={turn_id} phase=initial "
                f"message_count={len(messages)} tool_count={len(llm_tools)}"
            )
            TerminalStatus.print(
                "LLM thinking...",
                f"{len(messages)} messages, {len(llm_tools)} tools",
                "llm"
            )
            llm_response = self.llm.invoke_with_tools(messages, tools=llm_tools)
            self.logger.info(
                f"runtime.llm.invoke.done turn={turn_id} phase=initial "
                f"response_chars={len(llm_response.content)} "
                f"tool_call_count={len(llm_response.tool_calls)} "
                f"response_preview={self._preview(llm_response.content)}"
            )
            log_json(
                self.message_logger,
                "runtime.llm.response",
                {
                    "turn_id": turn_id,
                    "phase": "initial",
                    "content": llm_response.content,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "name": call.name,
                            "arguments": call.arguments,
                        }
                        for call in llm_response.tool_calls
                    ],
                },
            )

            # Multi-round tool execution loop
            while llm_response.tool_calls and tool_round < MAX_TOOL_ROUNDS:
                tool_round += 1
                self.logger.info(
                    f"runtime.tool_calls.detected turn={turn_id} "
                    f"count={len(llm_response.tool_calls)} round={tool_round}/{MAX_TOOL_ROUNDS}"
                )
                TerminalStatus.print(
                    "Tool call requested",
                    f"{len(llm_response.tool_calls)} tool(s), round {tool_round}/{MAX_TOOL_ROUNDS}",
                    "tool"
                )

                # Loop detection: check if LLM is repeating the same tool call
                loop_detected = False
                for tc in llm_response.tool_calls:
                    tc_key = f"{tc.name}:{json.dumps(tc.arguments, sort_keys=True, ensure_ascii=False)}"
                    if tc_key in seen_tool_calls:
                        loop_detected = True
                        self.logger.warning(
                            f"runtime.tool_loop.detected turn={turn_id} "
                            f"tool={tc.name} round={tool_round}"
                        )
                        break
                    seen_tool_calls.add(tc_key)

                if loop_detected:
                    self.logger.warning(
                        f"runtime.tool_loop.break turn={turn_id} "
                        f"reason=repeated_tool_call round={tool_round}"
                    )
                    break

                if llm_response.assistant_message:
                    messages.append(llm_response.assistant_message)

                for tool_call in llm_response.tool_calls:
                    self.logger.info(
                        f"runtime.tool.execute.start turn={turn_id} "
                        f"tool_call_id={tool_call.id} tool={tool_call.name} "
                        f"round={tool_round} "
                        f"timeout_seconds={self.settings.tool_timeout_seconds:.1f} "
                        f"args={tool_call.arguments}"
                    )
                    TerminalStatus.print(
                        f"Executing {tool_call.name}...",
                        f"timeout={self.settings.tool_timeout_seconds:.0f}s, round {tool_round}",
                        "tool"
                    )
                    tool_result = self.execute_tool(
                        tool_call.name,
                        tool_call.arguments,
                        timeout=self.settings.tool_timeout_seconds,
                    )
                    self.logger.info(
                        f"runtime.tool.execute.done turn={turn_id} "
                        f"tool_call_id={tool_call.id} tool={tool_call.name} "
                        f"success={tool_result.success} "
                        f"elapsed_ms={tool_result.execution_time_ms} "
                        f"result_chars={len(str(tool_result.result)) if tool_result.result else 0} "
                        f"result_preview={self._preview(tool_result.result)} "
                        f"error_preview={self._preview(tool_result.error)}"
                    )
                    if tool_result.success:
                        TerminalStatus.print(
                            f"{tool_call.name} completed",
                            f"{tool_result.execution_time_ms:.0f}ms",
                            "success"
                        )
                    else:
                        TerminalStatus.print(
                            f"{tool_call.name} failed",
                            self._preview(tool_result.error, 80),
                            "error"
                        )
                    log_json(
                        self.message_logger,
                        "runtime.tool.result",
                        {
                            "turn_id": turn_id,
                            "tool_call_id": tool_call.id,
                            "tool": tool_call.name,
                            "round": tool_round,
                            "result": tool_result.to_dict(),
                        },
                    )
                    messages.append(
                        self._build_tool_result_message(tool_call, tool_result)
                    )

                # Context window check before next LLM call
                self._check_context_window(messages, turn_id)

                # Ask LLM again with tool results
                self.logger.info(
                    f"runtime.llm.invoke.start turn={turn_id} phase=round_{tool_round + 1} "
                    f"message_count={len(messages)}"
                )
                TerminalStatus.print(
                    "LLM thinking (with tool results)...",
                    f"{len(messages)} messages, round {tool_round + 1}",
                    "llm"
                )
                llm_response = self.llm.invoke_with_tools(messages, tools=llm_tools)
                self.logger.info(
                    f"runtime.llm.invoke.done turn={turn_id} phase=round_{tool_round + 1} "
                    f"response_chars={len(llm_response.content)} "
                    f"tool_call_count={len(llm_response.tool_calls)} "
                    f"response_preview={self._preview(llm_response.content)}"
                )
                log_json(
                    self.message_logger,
                    "runtime.llm.response",
                    {
                        "turn_id": turn_id,
                        "phase": f"round_{tool_round + 1}",
                        "content": llm_response.content,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "name": call.name,
                                "arguments": call.arguments,
                            }
                            for call in llm_response.tool_calls
                        ],
                    },
                )

            # Final response
            if tool_round >= MAX_TOOL_ROUNDS and llm_response.tool_calls:
                self.logger.warning(
                    f"runtime.tool.max_rounds turn={turn_id} "
                    f"max_rounds={MAX_TOOL_ROUNDS} "
                    f"remaining_tool_calls={len(llm_response.tool_calls)}"
                )

            response = llm_response.content or ""

            # If we had tool rounds, do one final text-only LLM call
            if tool_round > 0 and not response:
                self.logger.info(
                    f"runtime.llm.invoke.start turn={turn_id} phase=final "
                    f"message_count={len(messages)}"
                )
                TerminalStatus.print(
                    "Generating final response...",
                    f"{len(messages)} messages",
                    "llm"
                )
                response = self.llm.invoke(messages)
                self.logger.info(
                    f"runtime.llm.invoke.done turn={turn_id} phase=final "
                    f"response_chars={len(response)} "
                    f"response_preview={self._preview(response)}"
                )
                log_json(
                    self.message_logger,
                    "runtime.llm.response",
                    {
                        "turn_id": turn_id,
                        "phase": "final",
                        "content": response,
                    },
                )

            self.logger.info(
                f"runtime.tool.rounds_summary turn={turn_id} "
                f"total_rounds={tool_round} response_chars={len(response)}"
            )
        except Exception as e:
            self.logger.error(f"LLM invocation failed: {e}")
            raise
        llm_time = (perf_counter() - llm_started) * 1000

        # 4. Store in memory
        write_started = perf_counter()
        self.logger.info(
            f"runtime.memory.write.start turn={turn_id} "
            f"user_chars={len(user_input)} response_chars={len(response)}"
        )
        TerminalStatus.print("Saving to memory...", "", "memory")
        self.memory.write(user_input, response)
        write_time = (perf_counter() - write_started) * 1000
        self.logger.info(
            f"runtime.memory.write.done turn={turn_id} elapsed_ms={write_time:.2f}"
        )

        elapsed_ms = (perf_counter() - started_at) * 1000

        self.logger.info(
            f"runtime.invoke.done agent_id={self.agent_id} turn={turn_id} "
            f"elapsed_ms={elapsed_ms:.2f} "
            f"memory_ms={memory_time:.2f} messages_ms={messages_time:.2f} "
            f"llm_ms={llm_time:.2f} write_ms={write_time:.2f} "
            f"response_chars={len(response)} tool_rounds={tool_round}"
        )

        TerminalStatus.print(
            "Response ready",
            f"{elapsed_ms:.0f}ms total",
            "success"
        )

        return response

    def _preview(self, value: Any, limit: int = 240) -> str:
        """Return a single-line preview for log records."""
        if value is None:
            return ""
        text = str(value).replace("\r", "\\r").replace("\n", "\\n")
        if len(text) <= limit:
            return text
        return text[:limit] + "..."

    @staticmethod
    def _estimate_tokens(messages: list[dict[str, Any]]) -> int:
        """Rough token estimate for a message list.

        Heuristic: ~3.5 chars per token on average (mix of English/Chinese/code).
        This is intentionally simple — a precise count would require tiktoken.
        """
        total_chars = 0
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, str):
                total_chars += len(content)
            # Also count tool call arguments if present
            for tc in msg.get("tool_calls", []):
                if isinstance(tc, dict):
                    total_chars += len(json.dumps(tc, ensure_ascii=False, default=str))
        return int(total_chars / 3.5)

    def _check_context_window(self, messages: list[dict[str, Any]], turn_id: str) -> None:
        """Emit a warning if estimated tokens approach the context window limit."""
        estimated = self._estimate_tokens(messages)
        if estimated >= CONTEXT_WINDOW_CRITICAL_TOKENS:
            self.logger.error(
                f"context.window.critical turn={turn_id} "
                f"estimated_tokens={estimated} "
                f"critical_threshold={CONTEXT_WINDOW_CRITICAL_TOKENS}"
            )
        elif estimated >= CONTEXT_WINDOW_WARN_TOKENS:
            self.logger.warning(
                f"context.window.warning turn={turn_id} "
                f"estimated_tokens={estimated} "
                f"warn_threshold={CONTEXT_WINDOW_WARN_TOKENS}"
            )

    def _build_messages(
        self, user_input: str, memory_result: dict
    ) -> list[dict[str, Any]]:
        """Build message list for LLM.

        Args:
            user_input: User's current input
            memory_result: Memory retrieval result

        Returns:
            List of messages in OpenAI format
        """
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
        ]

        tool_catalog = self._build_tool_catalog_message()
        if tool_catalog:
            messages.append({"role": "system", "content": tool_catalog})

        # Add L2 summary if available
        summary = memory_result.get("summary", "")
        if summary:
            messages.append(
                {
                    "role": "system",
                    "content": f"📋 Historical Summary:\n{summary}",
                }
            )

        # Add L1 recent turns
        recent_turns = memory_result.get("recent_turns", [])
        for turn in recent_turns:
            messages.append({"role": "user", "content": turn.user_input})
            messages.append({"role": "assistant", "content": turn.agent_response})

        # Add current input
        messages.append({"role": "user", "content": user_input})

        return messages

    def _build_llm_tools(self) -> list[dict]:
        """Build provider-neutral tool schemas from the local registry."""
        tools = []
        for tool in self.list_tools():
            tools.append(
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.parameters
                    or {"type": "object", "properties": {}},
                }
            )
        return tools

    def _build_tool_catalog_message(self) -> str:
        """Build a compact system-visible catalog of registered tools."""
        tools = self.list_tools()
        if not tools:
            return ""

        lines = [
            "Available tools are registered with the runtime and may be called "
            "through native tool/function calling when useful. Use the tool "
            "descriptions and JSON schemas below to decide whether a tool is "
            "appropriate.",
        ]
        for tool in tools:
            parameters = tool.parameters or {"type": "object", "properties": {}}
            lines.extend(
                [
                    f"\nTool: {tool.name}",
                    f"Source: {tool.source}"
                    f"{':' + tool.server_name if tool.server_name else ''}",
                    f"Description: {tool.description or '(no description)'}",
                    "Parameters JSON Schema:",
                    json.dumps(parameters, ensure_ascii=False),
                ]
            )
        return "\n".join(lines)

    def _format_tool_results(self, tool_results: list) -> str:
        """Format tool results for LLM.

        Args:
            tool_results: List of ToolResult objects

        Returns:
            Formatted string
        """
        lines = []
        for result in tool_results:
            lines.append(f"Tool: {result.tool_name}")
            if result.success:
                lines.append(f"Result: {result.result}")
            else:
                lines.append(f"Error: {result.error}")
        return "\n".join(lines)

    def _build_tool_result_message(
        self,
        tool_call: LLMToolCall,
        tool_result,
    ) -> dict[str, Any]:
        """Build an OpenAI-compatible tool result message."""
        content = json.dumps(
            tool_result.to_dict(),
            ensure_ascii=False,
            default=str,
        )
        return {
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": content,
        }

    def list_tools(self) -> list:
        """List tools registered in the runtime."""
        return self.tool_executor.registry.get_all_tools()

    def execute_tool(
        self,
        tool_name: str,
        args: dict | None = None,
        timeout: float | None = None,
    ):
        """Execute a registered tool through the runtime's tool executor."""
        return self.tool_executor.execute(
            tool_name,
            args or {},
            timeout=timeout or self.settings.tool_timeout_seconds,
        )

    def clear_memory(self) -> None:
        """Clear all memory for this session."""
        self.memory.clear()
        self.logger.warning(f"Cleared memory for {self.session_id}")
