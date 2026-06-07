"""LLM Client implementations."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
from time import perf_counter, sleep
from typing import Any, Optional
from fi_logging import get_logger

# Retry configuration for LLM API calls
LLM_MAX_RETRIES = 3
LLM_RETRY_BASE_DELAY = 1.0  # seconds; doubles each retry (1s, 2s, 4s)
LLM_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


@dataclass
class LLMToolCall:
    """Provider-neutral tool call request returned by an LLM."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    """Provider-neutral LLM response with optional tool calls."""

    content: str
    tool_calls: list[LLMToolCall]
    assistant_message: dict[str, Any] | None = None
    raw: Any = None


class BaseLLMClient(ABC):
    """Abstract base class for LLM clients."""

    def __init__(self, model: str, provider_name: str) -> None:
        """Initialize LLM client.

        Args:
            model: Model identifier
            provider_name: Provider name for logging
        """
        self.model = model
        self.provider_name = provider_name
        self.logger = get_logger()

    @abstractmethod
    def invoke(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
    ) -> str:
        """Invoke LLM with messages.

        Args:
            messages: List of messages in format [{"role": "user", "content": "..."}]
            tools: Optional provider-neutral tool schemas

        Returns:
            LLM response text
        """
        raise NotImplementedError

    def invoke_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        """Invoke LLM and return structured tool-call metadata when available."""
        content = self.invoke(messages, tools=tools)
        return LLMResponse(
            content=content,
            tool_calls=[],
            assistant_message={"role": "assistant", "content": content},
        )


class OpenAIClient(BaseLLMClient):
    """OpenAI API client."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        """Initialize OpenAI client.

        Args:
            api_key: OpenAI API key
            model: Model name (e.g., gpt-4o-mini)
            base_url: Base URL for API (optional, for self-hosted)
            timeout: Request timeout in seconds
        """
        super().__init__(model=model, provider_name="openai")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ImportError(
                "OpenAI client is not installed. Run: pip install openai"
            ) from exc

        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
        )
        self.base_url = base_url

    def invoke(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> str:
        """Invoke OpenAI API.

        Args:
            messages: Message list
            tools: Optional provider-neutral tool schemas

        Returns:
            Response text
        """
        response = self.invoke_with_tools(messages, tools=tools)
        return response.content

    def invoke_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        """Invoke OpenAI API with retry and preserve native tool calls."""
        self.logger.info(
            f"llm.invoke.start provider={self.provider_name} model={self.model} "
            f"base_url={self.base_url or 'default'} message_count={len(messages)} "
            f"tool_count={len(tools or [])}"
        )
        started_at = perf_counter()
        last_error: Exception | None = None

        for attempt in range(LLM_MAX_RETRIES + 1):
            try:
                request: dict[str, Any] = {
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.7,
                }
                if tools:
                    request["tools"] = self._format_tools(tools)

                response = self.client.chat.completions.create(**request)
                message = response.choices[0].message
                content = message.content or ""
                tool_calls = self._extract_tool_calls(message)
                assistant_message = self._build_assistant_message(message, content)
                elapsed_ms = (perf_counter() - started_at) * 1000

                # Token usage tracking
                usage = getattr(response, "usage", None)
                prompt_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
                completion_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
                total_tokens = getattr(usage, "total_tokens", 0) if usage else 0

                self.logger.info(
                    f"llm.invoke.done provider={self.provider_name} "
                    f"elapsed_ms={elapsed_ms:.2f} response_chars={len(content)} "
                    f"tool_call_count={len(tool_calls)} "
                    f"prompt_tokens={prompt_tokens} completion_tokens={completion_tokens} "
                    f"total_tokens={total_tokens}"
                )
                return LLMResponse(
                    content=content,
                    tool_calls=tool_calls,
                    assistant_message=assistant_message,
                    raw=response,
                )
            except Exception as e:
                last_error = e
                elapsed_ms = (perf_counter() - started_at) * 1000
                should_retry = self._should_retry(e) and attempt < LLM_MAX_RETRIES

                if should_retry:
                    delay = LLM_RETRY_BASE_DELAY * (2 ** attempt)
                    self.logger.warning(
                        f"llm.retry.attempt provider={self.provider_name} "
                        f"attempt={attempt + 1}/{LLM_MAX_RETRIES} "
                        f"delay_s={delay:.1f} error={type(e).__name__}: {e}"
                    )
                    sleep(delay)
                else:
                    self.logger.error(
                        f"llm.invoke.error provider={self.provider_name} "
                        f"elapsed_ms={elapsed_ms:.2f} "
                        f"attempts={attempt + 1} error={str(e)}"
                    )
                    raise

        # Should not reach here, but just in case
        raise last_error  # type: ignore[misc]

    @staticmethod
    def _should_retry(error: Exception) -> bool:
        """Determine if an error is retryable."""
        status_code = getattr(error, "status_code", None)
        if status_code in LLM_RETRYABLE_STATUS_CODES:
            return True
        error_str = str(error).lower()
        if "timeout" in error_str or "connection" in error_str or "rate limit" in error_str:
            return True
        return False

    def _extract_tool_calls(self, message: Any) -> list[LLMToolCall]:
        tool_calls = []
        for call in getattr(message, "tool_calls", None) or []:
            function = getattr(call, "function", None)
            name = getattr(function, "name", "") if function else ""
            raw_arguments = getattr(function, "arguments", "{}") if function else "{}"
            try:
                arguments = json.loads(raw_arguments or "{}")
                if not isinstance(arguments, dict):
                    arguments = {}
            except json.JSONDecodeError:
                arguments = {}

            tool_calls.append(
                LLMToolCall(
                    id=getattr(call, "id", ""),
                    name=name,
                    arguments=arguments,
                )
            )
        return tool_calls

    def _build_assistant_message(self, message: Any, content: str) -> dict[str, Any]:
        assistant_message: dict[str, Any] = {
            "role": "assistant",
            "content": content,
        }
        raw_tool_calls = []
        for call in getattr(message, "tool_calls", None) or []:
            if hasattr(call, "model_dump"):
                raw_tool_calls.append(call.model_dump())
            else:
                raw_tool_calls.append(call)
        if raw_tool_calls:
            assistant_message["tool_calls"] = raw_tool_calls
        return assistant_message

    def _format_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert provider-neutral tools to OpenAI Chat Completions format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get("parameters")
                    or {"type": "object", "properties": {}},
                },
            }
            for tool in tools
        ]


class AnthropicClient(BaseLLMClient):
    """Anthropic Claude API client."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 60.0,
    ) -> None:
        """Initialize Anthropic client.

        Args:
            api_key: Anthropic API key
            model: Model name (e.g., claude-3-5-sonnet-20241022)
            timeout: Request timeout in seconds
        """
        super().__init__(model=model, provider_name="anthropic")
        try:
            from anthropic import Anthropic
        except ImportError as exc:
            raise ImportError(
                "Anthropic client is not installed. Run: pip install anthropic"
            ) from exc

        self.client = Anthropic(
            api_key=api_key,
            timeout=timeout,
        )

    def invoke(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> str:
        """Invoke Anthropic API with retry.

        Args:
            messages: Message list
            tools: Optional provider-neutral tool schemas

        Returns:
            Response text
        """
        self.logger.info(
            f"llm.invoke.start provider={self.provider_name} model={self.model} "
            f"message_count={len(messages)} tool_count={len(tools or [])}"
        )
        started_at = perf_counter()
        last_error: Exception | None = None

        for attempt in range(LLM_MAX_RETRIES + 1):
            try:
                request: dict[str, Any] = {
                    "model": self.model,
                    "max_tokens": 2048,
                    "messages": messages,
                }
                if tools:
                    request["tools"] = self._format_tools(tools)

                response = self.client.messages.create(**request)
                content = response.content[0].text if response.content else ""
                elapsed_ms = (perf_counter() - started_at) * 1000

                # Token usage tracking
                usage = getattr(response, "usage", None)
                input_tokens = getattr(usage, "input_tokens", 0) if usage else 0
                output_tokens = getattr(usage, "output_tokens", 0) if usage else 0

                self.logger.info(
                    f"llm.invoke.done provider={self.provider_name} "
                    f"elapsed_ms={elapsed_ms:.2f} response_chars={len(content)} "
                    f"input_tokens={input_tokens} output_tokens={output_tokens} "
                    f"total_tokens={input_tokens + output_tokens}"
                )
                return content
            except Exception as e:
                last_error = e
                elapsed_ms = (perf_counter() - started_at) * 1000
                should_retry = self._should_retry(e) and attempt < LLM_MAX_RETRIES

                if should_retry:
                    delay = LLM_RETRY_BASE_DELAY * (2 ** attempt)
                    self.logger.warning(
                        f"llm.retry.attempt provider={self.provider_name} "
                        f"attempt={attempt + 1}/{LLM_MAX_RETRIES} "
                        f"delay_s={delay:.1f} error={type(e).__name__}: {e}"
                    )
                    sleep(delay)
                else:
                    self.logger.error(
                        f"llm.invoke.error provider={self.provider_name} "
                        f"elapsed_ms={elapsed_ms:.2f} "
                        f"attempts={attempt + 1} error={str(e)}"
                    )
                    raise

        raise last_error  # type: ignore[misc]

    @staticmethod
    def _should_retry(error: Exception) -> bool:
        """Determine if an error is retryable."""
        status_code = getattr(error, "status_code", None)
        if status_code in LLM_RETRYABLE_STATUS_CODES:
            return True
        error_str = str(error).lower()
        if "timeout" in error_str or "connection" in error_str or "rate limit" in error_str:
            return True
        return False

    def _format_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert provider-neutral tools to Anthropic Messages format."""
        return [
            {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "input_schema": tool.get("parameters")
                or {"type": "object", "properties": {}},
            }
            for tool in tools
        ]
