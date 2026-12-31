"""One small interface over the model providers. The assistant only knows Chat, Turn and AIError."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Protocol

import anthropic
import openai

from app.config import get_settings

TIMEOUT_SECONDS = 120
MAX_TOKENS = 16_000
DEFAULT_CLAUDE = "claude-opus-5-6"
OLLAMA_URL = "http://localhost:11434/v1"
# US dollars per million tokens: input, output, cache read. Writing to the cache costs 1.25x input.
# From Anthropic's price list, December 2026. A model that is not listed reports no cost.
PRICES = {"claude-opus-5-6": (4.0, 20.0, 0.2), "claude-sonnet-5-6": (2.0, 10.0, 0.1)}


class AIError(Exception):
    """The provider could not answer. The message is safe to show."""


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False


@dataclass
class Turn:
    text: str
    calls: list[ToolCall]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    # None once any part of the exchange has no known price.
    cost_usd: float | None = 0.0

    def add(self, input_tokens: int, output_tokens: int, cost_usd: float | None) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        known = self.cost_usd is not None and cost_usd is not None
        self.cost_usd = (self.cost_usd or 0) + (cost_usd or 0) if known else None


@dataclass
class Request:
    system: str
    tools: list[Tool]
    schema: dict[str, Any]
    # Earlier (question, answer) pairs of the conversation.
    history: list[tuple[str, str]] = field(default_factory=list)


class Chat(Protocol):
    usage: Usage

    def ask(self, question: str) -> Turn: ...
    def give(self, results: list[ToolResult]) -> Turn: ...


class Provider(Protocol):
    name: str
    model: str

    def start(self, request: Request) -> Chat: ...


def _call[T](sdk: Any, provider: str, send: Callable[[], T]) -> T:
    """Both SDKs name their errors alike, so one translation serves them."""
    try:
        return send()
    except (sdk.AuthenticationError, sdk.PermissionDeniedError) as error:
        raise AIError(f"{provider} rejected the credentials. Check NEXUS_AI_API_KEY.") from error
    except sdk.NotFoundError as error:
        raise AIError(f"{provider} does not know this model. Check NEXUS_AI_MODEL.") from error
    except sdk.RateLimitError as error:
        raise AIError(f"{provider} is rate limiting requests. Try again in a minute.") from error
    except sdk.APIStatusError as error:
        raise AIError(f"{provider} returned an error ({error.status_code}).") from error
    except sdk.APIConnectionError as error:
        raise AIError(f"Can't reach {provider}.") from error


class ClaudeChat:
    def __init__(self, client: anthropic.Anthropic, model: str, request: Request) -> None:
        self.usage = Usage()
        self._client = client
        self._model = model
        self._request = request
        self._messages: list[Any] = [
            {"role": role, "content": content}
            for pair in request.history
            for role, content in zip(("user", "assistant"), pair, strict=True)
        ]

    def ask(self, question: str) -> Turn:
        return self._send(question)

    def give(self, results: list[ToolResult]) -> Turn:
        return self._send(
            [
                {
                    "type": "tool_result",
                    "tool_use_id": r.call_id,
                    "content": r.content,
                    "is_error": r.is_error,
                }
                for r in results
            ]
        )

    def _send(self, content: Any) -> Turn:
        self._messages.append({"role": "user", "content": content})
        options: dict[str, Any] = {}
        if self._model in PRICES:
            # If a safety filter declines, the API retries on the model Anthropic recommends.
            options = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            reply = _call(
                anthropic,
                "Claude",
                lambda: self._client.beta.messages.create(
                    model=self._model,
                    max_tokens=MAX_TOKENS,
                    system=self._request.system,
                    messages=self._messages,
                    tools=[
                        {"name": t.name, "description": t.description, "input_schema": t.parameters}
                        for t in self._request.tools
                    ],
                    output_config={
                        "effort": "medium",
                        "format": {"type": "json_schema", "schema": self._request.schema},
                    },
                    cache_control={"type": "ephemeral"},
                    **options,
                ),
            )
        except TypeError as error:
            # The SDK raises this when it finds no credentials anywhere.
            raise AIError("No Claude credentials found. Set NEXUS_AI_API_KEY.") from error
        self._count(reply)
        # Sent back unchanged, as the API requires for the model's own reasoning blocks.
        self._messages.append({"role": "assistant", "content": reply.content})
        text = next((b.text for b in reversed(reply.content) if b.type == "text"), "")
        if reply.stop_reason == "end_turn":
            return Turn(text, [])
        if reply.stop_reason == "tool_use":
            # Tool calls are only safe to run at this stop reason; at others they may be cut off.
            calls = [
                ToolCall(b.id, b.name, dict(b.input)) for b in reply.content if b.type == "tool_use"
            ]
            return Turn(text, calls)
        reasons = {
            "refusal": "The model declined this question.",
            "max_tokens": "The answer was too long to finish. Ask something narrower.",
        }
        raise AIError(
            reasons.get(str(reply.stop_reason), "The model stopped before finishing. Try again.")
        )

    def _count(self, reply: Any) -> None:
        usage = reply.usage
        read = usage.cache_read_input_tokens or 0
        written = usage.cache_creation_input_tokens or 0
        fell_back = any(i.type == "fallback_message" for i in usage.iterations or [])
        cost = None
        if self._model in PRICES and not fell_back:
            input_price, output_price, read_price = PRICES[self._model]
            cost = (
                (usage.input_tokens + 1.25 * written) * input_price
                + usage.output_tokens * output_price
                + read * read_price
            ) / 1_000_000
        self.usage.add(usage.input_tokens + read + written, usage.output_tokens, cost)


class Claude:
    name = "Claude"

    def __init__(self, model: str, client: anthropic.Anthropic) -> None:
        self.model = model
        self._client = client

    def start(self, request: Request) -> Chat:
        return ClaudeChat(self._client, self.model, request)


class OpenAIChat:
    def __init__(self, client: openai.OpenAI, name: str, model: str, request: Request) -> None:
        self.usage = Usage()
        self._client = client
        self._name = name
        self._model = model
        self._request = request
        self._messages: list[Any] = [{"role": "system", "content": request.system}]
        for question, answer in request.history:
            self._messages.append({"role": "user", "content": question})
            self._messages.append({"role": "assistant", "content": answer})

    def ask(self, question: str) -> Turn:
        self._messages.append({"role": "user", "content": question})
        return self._send()

    def give(self, results: list[ToolResult]) -> Turn:
        for r in results:
            content = f"Error: {r.content}" if r.is_error else r.content
            self._messages.append({"role": "tool", "tool_call_id": r.call_id, "content": content})
        return self._send()

    def _send(self) -> Turn:
        if self._request.tools:
            message = self._create(tools=self._tools())
            if message.tool_calls:
                return Turn("", [self._parse(call) for call in message.tool_calls])
            # Many compatible servers can't combine tools with a fixed output format, so the
            # answer is asked for in that format once the tool calls are over.
            self._messages.append({"role": "user", "content": "Now give that answer as JSON."})
        answer = self._create(
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": self._request.schema},
            }
        )
        return Turn(answer.content or "", [])

    def _tools(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._request.tools
        ]

    def _create(self, **options: Any) -> Any:
        reply = _call(
            openai,
            self._name,
            lambda: self._client.chat.completions.create(
                model=self._model, messages=self._messages, **options
            ),
        )
        if reply.usage:
            self.usage.add(reply.usage.prompt_tokens, reply.usage.completion_tokens, None)
        choice = reply.choices[0]
        if choice.finish_reason not in ("stop", "tool_calls"):
            raise AIError("The model stopped before finishing. Try again.")
        self._messages.append(choice.message.model_dump(exclude_none=True))
        return choice.message

    @staticmethod
    def _parse(call: Any) -> ToolCall:
        try:
            arguments = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            arguments = None
        if not isinstance(arguments, dict):
            # No tool accepts this key, so the model is told its arguments were invalid.
            arguments = {"invalid_json": call.function.arguments}
        return ToolCall(call.id, call.function.name, arguments)


class OpenAICompatible:
    def __init__(self, name: str, model: str, client: openai.OpenAI) -> None:
        self.name = name
        self.model = model
        self._client = client

    def start(self, request: Request) -> Chat:
        return OpenAIChat(self._client, self.name, self.model, request)


@lru_cache
def get_provider(model: str | None = None) -> Provider | None:
    """The configured provider, or None when NEXUS runs without a model."""
    settings = get_settings()
    key = settings.ai_api_key.get_secret_value() if settings.ai_api_key else None
    if settings.ai_provider == "anthropic":
        return Claude(
            model or settings.ai_model or DEFAULT_CLAUDE,
            anthropic.Anthropic(
                api_key=key, base_url=settings.ai_base_url or None, timeout=TIMEOUT_SECONDS
            ),
        )
    if settings.ai_provider in ("openai", "ollama"):
        local = settings.ai_provider == "ollama"
        return OpenAICompatible(
            "Ollama" if local else "OpenAI-compatible API",
            model or settings.ai_model or "",
            openai.OpenAI(
                api_key=key or "ollama",
                base_url=settings.ai_base_url or (OLLAMA_URL if local else None),
                timeout=TIMEOUT_SECONDS,
            ),
        )
    return None
