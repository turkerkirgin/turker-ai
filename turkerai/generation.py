"""Write one answer: load the model, gather context, stream, run tools, save.

An answer is a background task that records its events. Browsers only watch it, so closing
the window, reloading, or opening a second tab never loses a reply.
"""

import asyncio
import logging
import time

from . import llm, prompts, tools, websearch
from .errors import AppError
from .services import Services
from .textutil import is_looping, shorten

log = logging.getLogger(__name__)
MAX_ROUNDS = 6
SAVE_EVERY = 1.5
LOOP_CHECK_CHARS = 400
KEEP_FINISHED = 120
SMALL_MODEL = 6_000_000_000   # bytes; about 8 billion parameters at the usual compression
TITLE_SECONDS = 15
REMOTE_CONTEXT = 32768


class Generation:
    """Events of one answer and everyone who is watching."""

    def __init__(self, chat_id: str, message_id: str):
        self.chat_id = chat_id
        self.message_id = message_id
        self.events: list[dict] = []
        self.finished = False
        self.task: asyncio.Task | None = None
        self._changed = asyncio.Condition()

    async def emit(self, kind: str, **data) -> None:
        async with self._changed:
            self.events.append({"t": kind, **data})
            if kind in ("done", "error"):
                self.finished = True
            self._changed.notify_all()

    async def watch(self, start: int = 0):
        position = start
        while True:
            async with self._changed:
                await self._changed.wait_for(lambda seen=position: seen < len(self.events) or self.finished)
                fresh = self.events[position:]
            for event in fresh:
                yield event
            position += len(fresh)
            if self.finished and position >= len(self.events):
                return


class Generations:
    def __init__(self, services: Services):
        self._s = services
        self._active: dict[str, Generation] = {}

    def of_chat(self, chat_id: str) -> Generation | None:
        found = self._active.get(chat_id)
        return found if found and not found.finished else None

    def by_message(self, message_id: str) -> Generation | None:
        return next((g for g in self._active.values() if g.message_id == message_id), None)

    def start(self, chat_id: str, parent_id: str, options: dict) -> dict:
        if self.of_chat(chat_id):
            raise AppError("already_writing", 409)
        chat = self._s.chats.get(chat_id)
        target = self._s.resolve_model(options.get("model") or chat["model"])
        message = self._s.chats.add_message(chat_id, parent_id, "assistant", status="writing",
                                            meta={"model": target["label"]})
        generation = Generation(chat_id, message["id"])
        self._active[chat_id] = generation
        generation.task = asyncio.create_task(Answer(self._s, generation, chat, target, options).run())
        generation.task.add_done_callback(lambda _: self._forget_later(chat_id, generation))
        return message

    def _forget_later(self, chat_id: str, generation: Generation) -> None:
        def forget():
            if self._active.get(chat_id) is generation:
                del self._active[chat_id]
        asyncio.get_running_loop().call_later(KEEP_FINISHED, forget)

    async def stop(self, chat_id: str) -> None:
        generation = self.of_chat(chat_id)
        if generation:
            generation.task.cancel()
            await asyncio.gather(generation.task, return_exceptions=True)

    async def close(self) -> None:
        for chat_id in list(self._active):
            await self.stop(chat_id)


class Answer:
    def __init__(self, services: Services, generation: Generation, chat: dict, target: dict, options: dict):
        self._s = services
        self._out = generation
        self._chat = chat
        self._target = target
        self._think = bool(options.get("think"))
        self._web = bool(options.get("web"))
        self.text = ""
        self.reasoning = ""
        self.meta: dict = {"model": target["label"], "tools": [], "sources": []}
        self._saved_at = 0.0
        self._checked_at = 0
        self._stats = {"tokens": 0, "seconds": 0.0, "speed": 0.0, "prompt": 0}

    async def run(self) -> None:
        status, failure = "done", None
        try:
            if self._target["local"]:
                async with self._gpu():
                    await self._answer()
            else:
                await self._answer()
        except asyncio.CancelledError:
            status = "stopped"
        except AppError as error:
            status, failure = "error", error.as_dict()
        except Exception:
            log.exception("answer %s", self._out.message_id)
            status, failure = "error", {"code": "unexpected", "params": {}}
        if self._target["local"]:
            self._s.runtime.chat.touch()   # the idle time starts now, not when the answer began
        self._finish_meta(failure)
        self._save(status)
        if not self._s.chats.get(self._chat["id"])["title"]:
            await self._set_title(self._plain_title())
        if failure:
            await self._out.emit("error", **failure, status=status, meta=self.meta)
        else:
            await self._out.emit("done", status=status, meta=self.meta)

    def _gpu(self):
        return _Waiting(self._s.runtime.gpu, self._out)

    def _finish_meta(self, failure: dict | None) -> None:
        if self._stats["tokens"]:
            self.meta["stats"] = {**self._stats, "speed": round(self._stats["speed"], 1),
                                  "seconds": round(self._stats["seconds"], 1)}
        if failure:
            self.meta["error"] = failure

    def _save(self, status: str) -> None:
        self._saved_at = time.monotonic()
        self._s.chats.save_answer(self._out.message_id, self.text, self.reasoning, self.meta, status)

    async def _answer(self) -> None:
        endpoint, context = await self._connect()
        toolbox = self._toolbox()
        messages = await self._messages(context, toolbox)
        for round_number in range(MAX_ROUNDS):
            offer_tools = toolbox.specs() if self._target["tools"] and round_number < MAX_ROUNDS - 1 else []
            calls, spoken, thought = await self._stream(endpoint, messages, offer_tools)
            if not calls:
                break
            # Reasoning models lose the thread after a tool call unless they see their own thoughts
            messages.append({"role": "assistant", "content": spoken, "reasoning_content": thought, "tool_calls": calls}
                            if self._target["local"] else
                            {"role": "assistant", "content": spoken, "tool_calls": calls})
            messages.extend([await self._call_tool(toolbox, call) for call in calls])
        await self._remove_leaked_calls()
        await self._make_title(endpoint)

    async def _remove_leaked_calls(self) -> None:
        """Some models write a tool call as text when no tool is offered any more."""
        cleaned = tools.LEAKED_CALL.sub("", self.text)
        if cleaned != self.text:
            self.text = cleaned
            await self._out.emit("replace", v=cleaned)

    async def _connect(self) -> tuple[dict, int]:
        if not self._target["local"]:
            return self._target["endpoint"], REMOTE_CONTEXT
        model = self._target["model"]
        if not self._s.runtime.is_loaded(model):
            await self._out.emit("status", code="loading", name=model["name"])
        endpoint = await self._s.runtime.load(model)
        await self._out.emit("status", code="reading")
        return endpoint, self._s.runtime.chat.context

    def _toolbox(self) -> tools.ToolBox:
        enabled = {"calculate"}
        if self._web and not self._s.settings.get("offline"):
            enabled |= tools.WEB_TOOLS
        if self._s.settings.get("memory_enabled"):
            enabled.add("remember")
        if self._s.images.ready:
            enabled.add("create_image")
        path = self._s.chats.path(self._chat["id"])
        said = "\n".join(message["content"] for message in path if message["role"] == "user")
        if self._target["local"] and self._target["model"]["size"] < SMALL_MODEL:
            enabled = tools.fitting(enabled, next(m["content"] for m in reversed(path) if m["role"] == "user"))
        return tools.ToolBox(enabled, said, remember=self._s.memories.add, create_image=self._create_image,
                             search=self._search)

    async def _search(self, query: str) -> list[dict]:
        setting = self._s.settings.get
        return await websearch.search(query, setting("search_provider"), setting("search_key"), setting("search_url"))

    async def _create_image(self, prompt: str) -> dict:
        return self._s.images.create(prompt)

    # ---- what the model reads ------------------------------------------------------------

    async def _messages(self, context: int, toolbox: tools.ToolBox) -> list[dict]:
        path = [m for m in self._s.chats.path(self._chat["id"]) if m["id"] != self._out.message_id]
        question = path[-1]["content"]
        passages = await self._passages(question, context)
        reserve = min(4096, context // 4)
        share = int((context - reserve) * prompts.CHARS_PER_TOKEN * 0.55)
        history = []
        for message in path:
            if message["role"] == "assistant" and not message["content"]:
                continue
            is_last = message is path[-1]
            history.append(await self._history_item(message, share if is_last else share // 4))
        system = self._system(toolbox, passages)
        messages, trimmed = prompts.fit_history(system, history, context, reserve)
        if trimmed:
            self.meta["trimmed"] = True
            await self._out.emit("notice", code="trimmed")
        return messages

    async def _passages(self, question: str, context: int) -> list[dict]:
        if not self._chat["project_id"]:
            return []
        hits = await self._s.knowledge.search(question, project_id=self._chat["project_id"],
                                              limit=8 if context > 8192 else 5)
        if hits:
            self.meta["sources"] = [{"name": hit["name"], "text": shorten(hit["text"], 400)} for hit in hits]
            await self._out.emit("sources", sources=self.meta["sources"])
        return hits

    def _system(self, toolbox: tools.ToolBox, passages: list[dict]) -> str:
        settings = self._s.settings
        assistant = self._s.assistants.find(self._chat["assistant_id"])
        project = self._s.projects.find(self._chat["project_id"])
        return prompts.system_prompt(
            assistant=assistant["instructions"] if assistant else "", project=project["instructions"] if project else "",
            about_me=settings.get("about_me"), style=settings.get("answer_style"),
            memories=self._s.memories.texts() if settings.get("memory_enabled") else [],
            has_tools=bool(self._target["tools"] and toolbox.specs()), passages=passages)

    async def _history_item(self, message: dict, share: int) -> dict:
        """One stored message in the form the model expects, with its files."""
        texts, pictures = [], []
        for item in message["meta"].get("files", []):
            row = self._s.knowledge.find(item["id"])
            if not row:
                continue
            if row["kind"] != "image":
                texts.append(row)
            elif self._target["vision"]:
                pictures.append(await asyncio.to_thread(prompts.image_part, self._s.knowledge.path_of(row)))
        attached = [await self._document(row, message["content"], share // max(1, len(texts))) for row in texts]
        content = prompts.with_documents(message["content"], attached)
        if pictures:
            return {"role": message["role"], "content": [*pictures, {"type": "text", "text": content}]}
        return {"role": message["role"], "content": content}

    async def _document(self, row: dict, question: str, share: int) -> dict:
        """The whole text when it fits, otherwise the beginning and the passages that match."""
        if len(row["text"]) <= share:
            return {"name": row["name"], "text": row["text"], "partial": False}
        count = max(1, share // 1500)
        hits = await self._s.knowledge.search(question, document_ids=[row["id"]], limit=count)
        ordered = "\n[…]\n".join(hit["text"] for hit in sorted(hits, key=lambda hit: hit["ord"]))
        text = f"{row['text'][:max(800, share // 5)]}\n[…]\n{ordered}"
        self.meta["partial_files"] = True
        await self._out.emit("notice", code="partial_files")
        return {"name": row["name"], "text": text[:share], "partial": True}

    # ---- streaming -----------------------------------------------------------------------

    def _body(self, messages: list[dict], specs: list[dict]) -> dict:
        assistant = self._s.assistants.find(self._chat["assistant_id"])
        temperature = assistant["temperature"] if assistant else None
        body = {"model": self._target["name"], "messages": messages}
        if self._target["local"]:
            body |= llm.local_options(self._target["model"]["meta"].get("arch", ""), self._think, temperature)
        elif temperature is not None:
            body["temperature"] = temperature
        return {**body, "tools": specs} if specs else body

    async def _stream(self, endpoint: dict, messages: list[dict], specs: list[dict]) -> tuple[list, str, str]:
        spoken = thought = ""
        calls: list[dict] = []
        if self.text and not self.text.endswith("\n"):
            self.text += "\n\n"
            await self._out.emit("text", v="\n\n")
        async for kind, value in llm.stream_chat(endpoint, self._body(messages, specs), local=self._target["local"]):
            if kind == "text":
                spoken += value
                self.text += value
                await self._out.emit("text", v=value)
            elif kind == "think":
                thought += value
                self.reasoning += value
                await self._out.emit("think", v=value)
            elif kind == "tool_calls":
                calls = value
            elif kind == "usage":
                self._count(value)
            elif kind == "finish" and value == "length":
                self.meta["cut"] = True
            if kind in ("text", "think") and self._check(spoken if kind == "text" else thought):
                self.meta["looped"] = True
                await self._out.emit("notice", code="looped")
                return [], spoken, thought
        return calls, spoken, thought

    def _check(self, latest: str) -> bool:
        """Save now and then; True when the model is stuck repeating itself."""
        if time.monotonic() - self._saved_at > SAVE_EVERY:
            self._save("writing")
        length = len(self.text) + len(self.reasoning)
        if length - self._checked_at < LOOP_CHECK_CHARS:
            return False
        self._checked_at = length
        return is_looping(latest)

    def _count(self, usage: dict) -> None:
        timings = usage.get("timings") or {}
        count = usage.get("completion_tokens") or timings.get("predicted_n") or 0
        self._stats["tokens"] += count
        self._stats["prompt"] = usage.get("prompt_tokens") or self._stats["prompt"]
        self._stats["seconds"] += (timings.get("predicted_ms") or 0) / 1000
        speed = timings.get("predicted_per_second") or 0
        if speed:
            self._stats["speed"] = speed
        if self._target["local"] and speed and count >= 40:
            self._s.library.record_speed(self._target["model"]["id"], speed)

    async def _call_tool(self, toolbox: tools.ToolBox, call: dict) -> dict:
        name, arguments = call["function"]["name"], call["function"]["arguments"]
        await self._out.emit("tool", name=name, id=call["id"])
        result = await toolbox.run(name, arguments)
        record = {"id": call["id"], "name": name, "ok": result["ok"], "view": result["view"]}
        self.meta["tools"].append(record)
        await self._out.emit("tool_done", **record)
        self._save("writing")
        return {"role": "tool", "tool_call_id": call["id"], "name": name, "content": result["text"]}

    async def _make_title(self, endpoint: dict) -> None:
        if self._chat["title"]:
            return
        question = self._first_words()
        title = self._plain_title()
        body = {"model": self._target["name"], "max_tokens": 40, "temperature": 0.3, "messages": [{
            "role": "user", "content": "Write a title of 2 to 5 words for a chat that starts with the message below. "
            f"Use the language of the message. Reply with the title only.\n\n{shorten(question, 600)}"}]}
        if self._target["local"]:
            body["chat_template_kwargs"] = {"enable_thinking": False, "reasoning_effort": "low"}
        try:
            written = await asyncio.wait_for(llm.complete(endpoint, body, local=self._target["local"]), TITLE_SECONDS)
            first = written.strip().splitlines()[0].strip(" \"'“”*#.") if written.strip() else ""
            title = shorten(first, 60) or title
        except (AppError, TimeoutError, asyncio.CancelledError):   # the answer itself is already complete
            log.info("no title from the model; using the question")
        await self._set_title(title)

    def _first_words(self) -> str:
        first = self._s.chats.path(self._chat["id"])[0]
        return first["content"] or next((item["name"] for item in first["meta"].get("files", [])), "")

    def _plain_title(self) -> str:
        return shorten(self._first_words(), 48)

    async def _set_title(self, title: str) -> None:
        self._s.chats.update(self._chat["id"], {"title": title})
        await self._out.emit("title", title=title)


class _Waiting:
    """Hold the graphics card, telling the user when another job has it."""

    def __init__(self, lock: asyncio.Lock, out: Generation):
        self._lock = lock
        self._out = out

    async def __aenter__(self):
        if self._lock.locked():
            await self._out.emit("status", code="waiting")
        await self._lock.acquire()

    async def __aexit__(self, *_):
        self._lock.release()
