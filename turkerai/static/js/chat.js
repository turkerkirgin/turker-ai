// The conversation page.
import { get, patch, post, watch } from "./api.js";
import { Composer } from "./composer.js";
import { t } from "./i18n.js";
import { AssistantMessage, userMessage } from "./message.js";
import { answerers, currentModel, emit, loadChats, loadModels, on, saveSettings, state } from "./state.js";
import { act, button, fail, h, icon, iconButton, logo, menu } from "./ui.js";

let view = null;

class ChatView {
  constructor(main, chat, draft) {
    this.chat = chat;
    this.draft = draft;
    this.abort = new AbortController();
    this.follow = true;
    this.composer = new Composer({ onsend: (text, files) => this.send(text, files), onstop: act(() => post(`/api/chats/${this.chat.id}/stop`)) });
    this.jump = iconButton("chev", t("to_end"), () => this.toEnd(true), { class: "icon-btn jump", hidden: true });
    this.composer.node.prepend(this.jump);
    this.thread = h("div", { class: "thread" });
    this.scroll = h("div", { class: "scroll", onscroll: () => this.scrolled() }, this.thread);
    this.hello = h("div", { class: "hello" });
    this.column = h("div", { class: "chat-col" }, this.scroll, this.hello, this.composer.node);
    this.side = h("div", { class: "chat-body" }, this.column);
    this.modelButton = h("button", { type: "button", class: "model-btn", "aria-haspopup": "menu", onclick: () => this.pickModel() });
    this.top = h("div", { class: "top" });
    main.replaceChildren(this.top, this.side);
    this.dropZone();
    this.drawTop();
    this.show();
    this.composer.input.focus();
  }

  get modelId() { return currentModel(this.chat?.model ?? this.draft.model ?? this.assistant?.model)?.id; }
  get assistant() { return state.assistants.find((item) => item.id === (this.chat?.assistant_id ?? this.draft.assistant_id)); }
  get project() { return state.projects.find((item) => item.id === (this.chat?.project_id ?? this.draft.project_id)); }

  drawTop() {
    const model = currentModel(this.modelId);
    const loaded = model?.id === state.runtime.model;
    this.modelButton.replaceChildren(h("i", { class: `dot ${loaded ? "on" : ""}`, title: t(loaded ? "model_loaded" : "model_sleeping") }), h("span", {}, model?.name ?? t("no_model")), icon("chev"));
    this.top.replaceChildren(...[iconButton("panel", t("show_sidebar"), () => dispatchEvent(new Event("toggle-side")), { class: "icon-btn show-side" }), this.modelButton, h("div", { class: "grow" }),
      this.project && h("a", { class: "tag", href: `#/project/${this.project.id}` }, icon("folder"), this.project.name),
      this.chat && iconButton("down", t("export"), (event) => menu(event.currentTarget, ["md", "json"].map((form) => ({ label: t(`export_${form}`), icon: "file", run: () => { location.href = `/api/chats/${this.chat.id}/export?form=${form}`; } })))),
      iconButton("plus", t("new_chat"), () => { location.hash = "#/new"; })].filter(Boolean));
  }

  pickModel() {
    const models = answerers();
    const choose = (model) => async () => {
      if (this.chat) this.chat = { ...this.chat, ...(await patch(`/api/chats/${this.chat.id}`, { model: model.id })) };
      else this.draft.model = model.id;
      await saveSettings({ default_model: model.id });
      await loadModels();
    };
    const row = (model) => ({ label: model.name, note: model.note, checked: model.id === this.modelId, run: choose(model) });
    const remote = models.filter((model) => !model.local);
    menu(this.modelButton, [...models.filter((model) => model.local).map(row), ...(remote.length ? [{ title: t("connections") }, ...remote.map(row)] : []), "-",
      state.runtime.model && { label: t("unload"), note: t("unload_help"), icon: "pause", run: async () => { await post("/api/runtime/unload"); await loadModels(); } },
      { label: t("get_models"), icon: "down", run: () => { location.hash = "#/models"; } }]);
  }

  drawHello() {
    const { assistant } = this;
    const starters = assistant ? assistant.starters : [1, 2, 3, 4].map((n) => t(`starter${n}`));
    const face = assistant?.icon ? h("div", { style: "font-size:46px;line-height:1.2" }, assistant.icon) : logo();
    const none = !answerers().length;
    this.hello.replaceChildren(...[face, h("h1", {}, assistant?.name ?? this.project?.name ?? t("hello")), h("p", {}, none ? t("hello_no_model") : assistant?.description || t("hello_text")),
      none ? button(t("get_models"), () => { location.hash = "#/models"; }, "primary", "down")
        : h("div", { class: "starters" }, starters.map((text) => h("button", { type: "button", onclick: () => { this.composer.input.value = text; this.composer.resize(); this.composer.input.focus(); } }, text)))]);
  }

  show() {
    const messages = this.chat?.messages ?? [];
    this.hello.hidden = messages.length > 0;
    this.scroll.hidden = messages.length === 0;
    if (!messages.length) return this.drawHello();
    const handlers = { branch: (id) => this.branch(id).catch(fail), edit: (message, text) => this.edit(message, text), retry: (message) => this.retry(message), grew: () => this.toEnd() };
    const shown = messages.map((message) => message.role === "user" ? { node: userMessage(message, handlers) } : new AssistantMessage(message, handlers));
    shown.at(-1).node.classList.add("last");
    this.thread.replaceChildren(...shown.map((item) => item.node));
    this.composer.setBusy(Boolean(this.chat.writing));
    if (this.chat.writing) this.listen(shown.at(-1));
    this.toEnd(true);
  }

  async listen(answer) {
    answer.message.content = "";
    answer.message.reasoning = "";
    answer.message.meta = { ...answer.message.meta, tools: [], sources: [] };
    try {
      await watch(answer.message.id, (event) => {
        if (event.t === "title") { this.chat.title = event.title; loadChats().catch(fail); }
        if (event.t === "status" && event.code === "reading") loadModels().catch(fail);
        answer.apply(event);
      }, this.abort.signal);
    } catch (error) { fail(error); }
    if (this.abort.signal.aborted) return;
    this.composer.setBusy(false);
    this.chat.writing = null;
    if (!answer.finished) this.replace(await get(`/api/chats/${this.chat.id}`)); // the end was missed
    loadModels().catch(fail);
  }

  replace(chat) {
    this.chat = chat;
    this.follow = true;
    this.show();
    this.drawTop();
  }

  async send(text, files) {
    if (!this.modelId) { location.hash = "#/models"; throw Object.assign(new Error("no model"), { shown: t("err.no_model") }); }
    const isNew = !this.chat;
    if (isNew) this.chat = await post("/api/chats", { ...this.draft, model: this.modelId });
    const parent = this.chat.messages?.at(-1)?.id ?? null;
    try {
      this.replace(await post(`/api/chats/${this.chat.id}/ask`, { text, files, parent_id: parent, model: this.modelId, ...this.composer.options() }));
    } catch (error) {
      if (isNew) { await fetch(`/api/chats/${this.chat.id}`, { method: "DELETE" }); this.chat = null; }
      throw error;
    }
    if (isNew) history.replaceState(null, "", `#/chat/${this.chat.id}`);
    loadChats().catch(fail);
  }

  async edit(message, text) {
    const files = (message.meta.files ?? []).map((file) => file.id);
    this.replace(await post(`/api/chats/${this.chat.id}/ask`, { text, files, parent_id: message.parent_id, model: this.modelId, ...this.composer.options() }));
  }

  async retry(message) { this.replace(await post(`/api/messages/${message.id}/retry`, { model: this.modelId, ...this.composer.options() })); }
  async branch(id) { this.replace(await post(`/api/chats/${this.chat.id}/branch/${id}`)); }

  scrolled() {
    const gap = this.scroll.scrollHeight - this.scroll.scrollTop - this.scroll.clientHeight;
    this.follow = gap < 60;
    this.jump.hidden = this.follow;
  }
  toEnd(force = false) { if (force || this.follow) this.scroll.scrollTop = this.scroll.scrollHeight; }

  preview(url) {
    this.side.querySelector(".preview")?.remove();
    const close = iconButton("x", t("close"), () => pane.remove());
    const pane = h("section", { class: "preview" }, h("div", { class: "top" }, h("b", { class: "grow" }, t("preview")), close), h("iframe", { src: url, title: t("preview"), sandbox: "allow-scripts" }));
    this.side.append(pane);
  }

  dropZone() {
    const mark = (on) => (event) => { if (event.dataTransfer?.types.includes("Files")) { event.preventDefault(); this.column.classList.toggle("dropping", on); } };
    this.column.addEventListener("dragover", mark(true));
    this.column.addEventListener("dragleave", mark(false));
    this.column.addEventListener("drop", (event) => { mark(false)(event); if (event.dataTransfer.files.length) this.composer.add(event.dataTransfer.files); });
  }

  close() { this.abort.abort(); speechSynthesis.cancel(); }
}

export async function openChat(main, chatId, draft = {}) {
  const chat = chatId ? await get(`/api/chats/${chatId}`) : null;
  view = new ChatView(main, chat, draft);
  emit("chats");
}
export function leaveChat() { view?.close(); view = null; }
export const stopAnswer = () => view?.composer.busy && view.composer.onstop();

on("models", () => { if (!view) return; view.drawTop(); if (!view.hello.hidden) view.drawHello(); });
on("library", () => view?.drawTop());
on("preview", (url) => view?.preview(url));
