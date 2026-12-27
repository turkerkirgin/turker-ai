"""Talk to any OpenAI-compatible server: our own engine or an external connection."""

import json
from collections.abc import AsyncIterator

import httpx

from .errors import AppError

LOCAL_TIMEOUT = httpx.Timeout(15, read=900)    # reading a long prompt on a CPU takes minutes
REMOTE_TIMEOUT = httpx.Timeout(20, read=180)

# Recommended by the model makers. Engines take values stored in newer model files by themselves;
# these cover files without them.
SAMPLING = {
    "qwen35": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5},
    "qwen35/think": {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "presence_penalty": 1.5},
    "qwen3": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.0},
    "qwen3/think": {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "presence_penalty": 1.0},
    "qwen3moe": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "repeat_penalty": 1.05},
    "gpt-oss": {"temperature": 1.0, "top_p": 1.0, "top_k": 0},
}


def local_options(arch: str, think: bool, temperature: float | None) -> dict:
    options = dict(SAMPLING.get(f"{arch}/think" if think else arch) or SAMPLING.get(arch) or {})
    if temperature is not None:
        options["temperature"] = temperature
    template = {"enable_thinking": think}
    if arch == "gpt-oss":  # always reasons; only the amount can be chosen
        template["reasoning_effort"] = "high" if think else "low"
    return {**options, "chat_template_kwargs": template, "cache_prompt": True}


class ThinkSplitter:
    """Separate <think>…</think> from the answer when a server does not do it itself."""

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self):
        self._thinking = False
        self._buffer = ""

    def feed(self, text: str) -> list[tuple[str, str]]:
        self._buffer += text
        found = []
        while True:
            tag = self.CLOSE if self._thinking else self.OPEN
            position = self._buffer.find(tag)
            if position < 0:
                break
            found.append(self._piece(self._buffer[:position]))
            self._buffer = self._buffer[position + len(tag):]
            self._thinking = not self._thinking
        keep = next((n for n in range(len(tag) - 1, 0, -1) if self._buffer.endswith(tag[:n])), 0)
        cut = len(self._buffer) - keep
        found.append(self._piece(self._buffer[:cut]))
        self._buffer = self._buffer[cut:]
        return [piece for piece in found if piece[1]]

    def finish(self) -> list[tuple[str, str]]:
        rest, self._buffer = self._buffer, ""
        return [self._piece(rest)] if rest else []

    def _piece(self, text: str) -> tuple[str, str]:
        return ("think" if self._thinking else "text", text)


async def stream_chat(endpoint: dict, body: dict, *, local: bool) -> AsyncIterator[tuple[str, object]]:
    """Yield ("text"|"think", str), ("tool_calls", list), ("usage", dict), ("finish", str)."""
    headers = {"Authorization": f"Bearer {endpoint['api_key']}"} if endpoint["api_key"] else {}
    body = {**body, "stream": True, "stream_options": {"include_usage": True}}
    calls: dict[int, dict] = {}
    splitter = ThinkSplitter()
    complete_answer = False
    timeout = LOCAL_TIMEOUT if local else REMOTE_TIMEOUT
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=not local) as client, \
                client.stream("POST", f"{endpoint['base_url']}/chat/completions", json=body, headers=headers) as reply:
            if reply.status_code >= 400:
                raise _error(reply.status_code, (await reply.aread()).decode("utf-8", "replace"), local)
            async for line in reply.aiter_lines():
                if not line.startswith("data:"):
                    continue
                if line[5:].strip() == "[DONE]":
                    complete_answer = True
                    continue
                for event in _events(json.loads(line[5:]), calls, splitter):
                    complete_answer = complete_answer or event[0] == "finish"
                    yield event
    except httpx.HTTPError as error:
        raise AppError("engine_crashed" if local else "connection_failed", 502) from error
    if not complete_answer:   # a crash can also look like a normal end of the connection
        raise AppError("engine_crashed" if local else "connection_failed", 502)
    for piece in splitter.finish():
        yield piece
    if calls:
        yield "tool_calls", [calls[index] for index in sorted(calls)]


def _events(data: dict, calls: dict, splitter: ThinkSplitter):
    if data.get("error"):
        raise AppError("model_error", 502, detail=str(data["error"])[:300])
    if data.get("timings") or data.get("usage"):
        yield "usage", {**(data.get("usage") or {}), "timings": data.get("timings") or {}}
    for choice in data.get("choices") or []:
        delta = choice.get("delta") or {}
        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(reasoning, str) and reasoning:
            yield "think", reasoning
        if delta.get("content"):
            yield from splitter.feed(delta["content"])
        for part in delta.get("tool_calls") or []:
            _merge_call(calls, part)
        if choice.get("finish_reason"):
            yield "finish", choice["finish_reason"]


def _merge_call(calls: dict, part: dict) -> None:
    index = part.get("index", len(calls))
    call = calls.setdefault(index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
    function = part.get("function") or {}
    call["id"] = part.get("id") or call["id"] or f"call_{index}"
    call["function"]["name"] += function.get("name") or ""
    call["function"]["arguments"] += function.get("arguments") or ""


def _error(status: int, text: str, local: bool) -> AppError:
    lowered = text.lower()
    if "context" in lowered and ("exceed" in lowered or "length" in lowered):
        return AppError("context_full")
    if status in (401, 403):
        return AppError("connection_refused_key", 502)
    if status == 429:
        return AppError("connection_limit", 502)
    return AppError("model_error" if local else "connection_error", 502, detail=text[:300], status_code=status)


async def complete(endpoint: dict, body: dict, *, local: bool) -> str:
    """Whole answer text, without reasoning."""
    parts = [text async for kind, text in stream_chat(endpoint, body, local=local) if kind == "text"]
    return "".join(parts).strip()


async def list_models(base_url: str, api_key: str) -> list[str]:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(f"{base_url}/models", headers=headers)
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise AppError("connection_failed", 502) from error
    if response.status_code >= 400:
        raise _error(response.status_code, response.text, local=False)
    try:
        return sorted(item["id"] for item in response.json()["data"])
    except (ValueError, KeyError, TypeError) as error:
        raise AppError("connection_not_openai", 502) from error
