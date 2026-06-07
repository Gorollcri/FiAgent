from __future__ import annotations

import os
import json
import logging
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from datetime import datetime


DEFAULT_SYSTEM_PROMPT = "You are a helpful AI assistant with memory capabilities."


def build_default_session_id() -> str:
    """Generate a default session ID with timestamp."""
    return datetime.now().strftime("session_%Y%m%d_%H%M%S")


def load_env(env_path: str = ".env") -> None:
    """Load environment variables from .env file."""
    path = Path(env_path)
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def resolve_log_level(level_str: str) -> int:
    """Convert log level string to logging level."""
    level_map = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }
    return level_map.get(level_str.upper(), logging.INFO)


def parse_args(value: str) -> list[str]:
    """Parse env args from JSON array or shell-style text."""
    value = value.strip()
    if not value:
        return []
    if value.startswith("["):
        parsed = json.loads(value)
        return [str(item) for item in parsed]
    return shlex.split(value)


@dataclass
class Settings:
    """Global configuration for fiAgent."""

    # LLM Configuration
    provider: str = "openai"
    model: str = "gpt-4o-mini"
    api_key: str = ""
    base_url: str | None = None
    timeout: float = 60.0

    # Agent Configuration
    agent_id: str = "agent_demo"
    session_id: str = ""
    system_prompt: str = DEFAULT_SYSTEM_PROMPT

    # Memory Configuration
    memory_root: str = "memory_store"
    working_memory_turns: int = 6
    summary_update_interval: int = 3

    # Logging Configuration
    log_enabled: bool = False
    log_level: str = "INFO"
    log_file: str | None = "logs/fiagent.log"
    log_to_console: bool = False
    log_messages: bool = False
    log_messages_file: str | None = "logs/messages.log"

    # MCP Configuration
    mcp_enabled: bool = True
    mcp_server_name: str = "local_demo"
    mcp_server_command: str = sys.executable
    mcp_server_args: list[str] = None
    tool_timeout_seconds: float = 90.0

    @classmethod
    def from_env(cls, env_path: str = ".env") -> "Settings":
        """Load settings from environment variables."""
        load_env(env_path)

        provider = os.getenv("LLM_PROVIDER", "openai").strip().lower()
        model = os.getenv("LLM_MODEL", "").strip()
        if not model:
            if provider == "anthropic":
                model = "claude-3-5-sonnet-20241022"
            else:
                model = "gpt-4o-mini"

        api_key = os.getenv("LLM_API_KEY", "").strip()
        base_url = os.getenv("LLM_BASE_URL", "").strip() or None

        agent_id = os.getenv("AGENT_ID", "agent_demo").strip()
        session_id = os.getenv("SESSION_ID", "").strip()
        if not session_id:
            session_id = build_default_session_id()

        memory_root = os.getenv("MEMORY_ROOT", "memory_store").strip()
        working_memory_turns = int(os.getenv("WORKING_MEMORY_TURNS", "6"))
        summary_update_interval = int(os.getenv("SUMMARY_UPDATE_INTERVAL", "3"))

        log_enabled = os.getenv("LOG_ENABLED", "false").lower() in ("true", "1")
        log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
        log_file = os.getenv("LOG_FILE", "").strip() or "logs/fiagent.log"
        log_to_console = os.getenv("LOG_TO_CONSOLE", "false").lower() in ("true", "1")
        log_messages = os.getenv("LOG_MESSAGES", "false").lower() in ("true", "1")
        log_messages_file = (
            os.getenv("LOG_MESSAGES_FILE", "").strip() or "logs/messages.log"
        )

        mcp_enabled = os.getenv("MCP_ENABLED", "true").lower() in ("true", "1")
        mcp_server_name = os.getenv("MCP_SERVER_NAME", "local_demo").strip()
        mcp_server_command = os.getenv("MCP_SERVER_COMMAND", "").strip() or sys.executable
        mcp_server_args = parse_args(
            os.getenv("MCP_SERVER_ARGS", '["-m", "tools.mcp_server"]')
        )
        tool_timeout_seconds = float(os.getenv("TOOL_TIMEOUT_SECONDS", "90"))

        system_prompt = os.getenv("SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT).strip()

        return cls(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout=60.0,
            agent_id=agent_id,
            session_id=session_id,
            system_prompt=system_prompt,
            memory_root=memory_root,
            working_memory_turns=working_memory_turns,
            summary_update_interval=summary_update_interval,
            log_enabled=log_enabled,
            log_level=log_level,
            log_file=log_file,
            log_to_console=log_to_console,
            log_messages=log_messages,
            log_messages_file=log_messages_file,
            mcp_enabled=mcp_enabled,
            mcp_server_name=mcp_server_name,
            mcp_server_command=mcp_server_command,
            mcp_server_args=mcp_server_args,
            tool_timeout_seconds=tool_timeout_seconds,
        )
