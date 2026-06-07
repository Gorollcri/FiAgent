"""Main entry point for fiAgent."""
from __future__ import annotations

import sys
import json
import logging
from pathlib import Path

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import Settings, resolve_log_level
from fi_logging import configure_logging, get_logger, DevLogger
from runtime import AgentRuntime


def _audit_config(settings: Settings) -> None:
    """Log sanitized configuration at INFO level for diagnostics.

    Masks sensitive fields (API keys) so the log is safe to share.
    """
    logger = logging.getLogger("fiagent")
    api_key = settings.api_key
    masked_key = (api_key[:4] + "****" + api_key[-4:]) if len(api_key) > 8 else "****"

    fields = {
        "provider": settings.provider,
        "model": settings.model,
        "api_key": masked_key,
        "base_url": settings.base_url or "default",
        "timeout": settings.timeout,
        "agent_id": settings.agent_id,
        "session_id": settings.session_id,
        "system_prompt_chars": len(settings.system_prompt),
        "memory_root": settings.memory_root,
        "working_memory_turns": settings.working_memory_turns,
        "summary_update_interval": settings.summary_update_interval,
        "log_enabled": settings.log_enabled,
        "log_level": settings.log_level,
        "log_file": settings.log_file,
        "log_to_console": settings.log_to_console,
        "log_messages": settings.log_messages,
        "mcp_enabled": settings.mcp_enabled,
        "mcp_server_name": settings.mcp_server_name,
        "tool_timeout_seconds": settings.tool_timeout_seconds,
    }
    pairs = " ".join(f"{k}={v}" for k, v in fields.items())
    logger.info(f"config.audit {pairs}")


def main():
    """Main entry point."""
    # Load settings
    settings = Settings.from_env()

    # Configure logging
    if settings.log_enabled:
        log_level = resolve_log_level(settings.log_level)
        configure_logging(
            level=log_level,
            log_file=settings.log_file,
            log_to_console=settings.log_to_console,
        )
        if settings.log_messages:
            DevLogger.configure_message_logger(settings.log_messages_file)

    logger = get_logger()
    logger.info("=" * 50)
    logger.info(f"fiAgent v0.2.0 - Starting")
    logger.info(f"Agent ID: {settings.agent_id}")
    logger.info(f"Session ID: {settings.session_id}")
    logger.info(f"LLM Provider: {settings.provider}")
    logger.info(f"LLM Model: {settings.model}")
    logger.info("=" * 50)

    # Audit log: print sanitized configuration (hide sensitive fields)
    _audit_config(settings)

    # Create runtime
    try:
        runtime = AgentRuntime(settings)
    except Exception as e:
        logger.error(f"Failed to initialize runtime: {e}")
        return 1

    # Interactive loop
    print("\n" + "=" * 50)
    print("fiAgent v0 - Interactive Mode")
    print("=" * 50)
    print("Type 'quit' or 'exit' to exit")
    print("Type 'clear' to clear memory")
    print("Type 'memory' to show current memory")
    print("Type 'tools' to list registered tools")
    print('Type \'tool <name> <json_args>\' to execute a registered tool')
    print("-" * 50 + "\n")

    while True:
        try:
            user_input = input("You: ").strip()

            if not user_input:
                continue

            if user_input.lower() in ("quit", "exit"):
                print("Goodbye!")
                break

            if user_input.lower() == "clear":
                runtime.clear_memory()
                print("[Memory cleared]\n")
                continue

            if user_input.lower() == "memory":
                memory_result = runtime.memory.retrieve()
                print("\n[Current Memory State]")
                print(f"Recent turns: {len(memory_result['recent_turns'])}")
                print(
                    f"Summary: {memory_result['summary'][:100]}...\n"
                    if memory_result["summary"]
                    else "Summary: (empty)\n"
                )
                continue

            if user_input.lower() == "tools":
                print("\n[Registered Tools]")
                for tool in runtime.list_tools():
                    print(
                        f"- {tool.name} ({tool.source}"
                        f"{':' + tool.server_name if tool.server_name else ''})"
                    )
                    if tool.description:
                        print(f"  {tool.description}")
                print()
                continue

            if user_input.lower().startswith("tool "):
                parts = user_input.split(" ", 2)
                tool_name = parts[1] if len(parts) > 1 else ""
                raw_args = parts[2] if len(parts) > 2 else "{}"
                try:
                    args = json.loads(raw_args)
                    if not isinstance(args, dict):
                        raise ValueError("tool args must be a JSON object")
                except Exception as e:
                    print(f"Invalid tool args: {e}\n")
                    continue

                result = runtime.execute_tool(tool_name, args)
                print("\n[Tool Result]")
                if result.success:
                    print(result.result)
                else:
                    print(f"Error: {result.error}")
                print()
                continue

            # Invoke agent
            print("\nAgent: ", end="", flush=True)
            response = runtime.invoke(user_input)
            print(response)
            print()

        except KeyboardInterrupt:
            print("\nInterrupt received. Exiting...")
            break
        except Exception as e:
            logger.error(f"Error during invocation: {e}")
            print(f"Error: {e}\n")
            continue

    return 0


if __name__ == "__main__":
    sys.exit(main())
