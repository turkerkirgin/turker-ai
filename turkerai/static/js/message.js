// One message on the screen: text, reasoning, tools, files, pictures and buttons.
import { get } from "./api.js";
import { errorText, t } from "./i18n.js";
import { render, speakable } from "./markdown.js";
import { act, bytes, copy, h, icon, iconButton, number, zoom } from "./ui.js";

const TOOL_ICONS = { calculate: "calc", web_search: "globe", read_page: "globe", weather: "sun", remember: "brain", create_image: "image" };
const POLL = 1200;

export function fileChip(file, onremove) {
  const remove = onremove && iconButton("x", t("remove"), onremove);
  if (file.kind === "image" && !onremove) return h("img", { src: `/files/${file.id}`, alt: file.name, onclick: () => zoom(`/files/${file.id}`) });
  const face = file.kind === "image" && file.id ? h("img", { src: `/files/${file.id}`, alt: "" }) : file.id ? icon("file") : h("span", { class: "spin" });
  return h("div", { class: "file", title: `${file.name} · ${bytes(file.size)}` }, face, h("span", {}, file.name), remove);
}

function link(item) {
  return h("div", { class: "src" }, h("a", { href: item.url, target: "_blank", rel: "noopener noreferrer" }, item.title), item.snippet && h("small", {}, item.snippet));
}

function toolBlock(tool) {
  const view = tool.view ?? {};
  const detail = [view.expression && `${view.expression} = ${view.result}`, view.fact, !view.expression && view.result, view.error,
    view.code && errorText(view.code, view.params), ...(view.links ?? []).map(link)].filter(Boolean);
  const name = t(`tool.${tool.name}`) + (view.query ? `: ${view.query}` : "");
  const lead = tool.running ? h("span", { class: "spin" }) : icon(TOOL_ICONS[tool.name] ?? "gear");
  return h("details", { class: `tool ${tool.ok === false ? "bad" : ""}` }, h("summary", {}, lead, name), h("div", {}, ...detail));
}

/** A picture that may still be in the making. */
export function picture(imageId) {
  const box = h("div", { class: "pic" });
  const draw = async () => {
    if (!box.isConnected && box.dataset.drawn) return;
    box.dataset.drawn = "1";
    const image = await get(`/api/images/${imageId}`).catch(() => null);
    if (!image) return box.replaceChildren(h("span", { class: "note" }, t("image_gone")));
    if (image.status === "done") return box.replaceChildren(h("img", { src: `/images/${imageId}`, alt: image.prompt, onclick: () => zoom(`/images/${imageId}`) }));
    if (image.status === "error") return box.replaceChildren(h("span", { class: "note" }, errorText(image.error)));
    box.replaceChildren(h("div", { class: "status" }, h("span", { class: "spin" }), t(image.status === "queued" ? "image_queued" : "image_making")),
      h("div", { class: "bar" }, h("i", { style: `width:${image.progress * 100}%` })));
    setTimeout(draw, POLL);
  };
  draw();
  return box;
}

function speak(source) {
  const wasTalking = speechSynthesis.speaking;
  speechSynthesis.cancel();
  if (wasTalking) return;
  const said = new SpeechSynthesisUtterance(speakable(source));
  said.lang = document.documentElement.lang;
  // Some browser voices send the text to a server; use only the ones on this computer
  const voices = speechSynthesis.getVoices().filter((voice) => voice.localService);
  said.voice = voices.find((voice) => voice.lang.startsWith(said.lang)) ?? voices[0] ?? null;
  if (said.voice) speechSynthesis.speak(said);
}

function branches(message, handlers) {
  const { siblings = [] } = message;
  if (siblings.length < 2) return [];
  const at = siblings.indexOf(message.id);
  return [iconButton("left", t("previous"), () => handlers.branch(siblings[at - 1]), { disabled: at === 0 }), h("span", {}, `${at + 1}/${siblings.length}`),
    iconButton("right", t("next"), () => handlers.branch(siblings[at + 1]), { disabled: at === siblings.length - 1 })];
}

function stats({ stats: numbers, model }) {
  const speed = numbers?.speed && numbers.tokens >= 20 ? t("speed", { n: number(numbers.speed, 0) }) : "";
  return h("span", { class: "meta" }, [model, speed].filter(Boolean).join(" · "));
}

export function userMessage(message, handlers) {
  const node = h("div", { class: "msg user" });
  const files = message.meta.files ?? [];
  const show = () => node.replaceChildren(...[
    files.length && h("div", { class: "files" }, files.map((file) => fileChip(file))),
    message.content && h("div", { class: "bubble" }, message.content),
    h("div", { class: "acts" }, ...branches(message, handlers), iconButton("copy", t("copy"), act(() => copy(message.content))), iconButton("pen", t("edit"), edit)),
  ].filter(Boolean));
  const edit = () => {
    const input = h("textarea", { rows: Math.min(12, message.content.split("\n").length + 1), value: message.content });
    const save = act(() => handlers.edit(message, input.value));
    node.replaceChildren(h("div", { class: "edit" }, input, h("div", {}, h("button", { class: "btn small", onclick: show }, t("cancel")), h("button", { class: "btn small primary", onclick: save }, t("send")))));
    input.focus();
  };
  show();
  return node;
}

export class AssistantMessage {
  constructor(message, handlers) {
    this.message = message;
    this.handlers = handlers;
    this.status = null;
    this.thinkOpen = null;
    this.frame = 0;
    this.think = h("details", { class: "think" });
    this.extra = h("div");
    this.body = h("div", { class: "md" });
    this.after = h("div");
    this.node = h("div", { class: "msg assistant" }, this.think, this.extra, this.body, this.after);
    this.thinkText = h("div");
    this.think.append(h("summary", {}, icon("bulb"), h("span")), this.thinkText);
    this.think.addEventListener("click", () => { this.thinkOpen = true; });
    this.drawTools();
    this.draw();
  }

  get writing() { return this.message.status === "writing"; }

  apply(event) {
    const { message } = this;
    if (event.t === "text") { message.content += event.v; this.status = null; }
    else if (event.t === "replace") message.content = event.v;
    else if (event.t === "think") { message.reasoning += event.v; this.status = null; }
    else if (event.t === "status") this.status = t(`status.${event.code}`, { name: event.name });
    else if (event.t === "sources") message.meta.sources = event.sources;
    else if (event.t === "tool") message.meta.tools = [...(message.meta.tools ?? []), { id: event.id, name: event.name, running: true }];
    else if (event.t === "tool_done") message.meta.tools = message.meta.tools.map((tool) => tool.id === event.id && tool.running ? event : tool);
    else if (event.t === "done" || event.t === "error") { message.status = event.status; message.meta = event.meta; this.status = null; this.finished = true; }
    if (["tool", "tool_done", "sources", "done", "error"].includes(event.t)) this.drawTools();
    this.frame ||= setTimeout(() => { this.frame = 0; this.draw(); this.handlers.grew?.(); }, 50);
  }

  drawTools() {
    const { tools = [], sources = [] } = this.message.meta;
    const found = sources.length && h("details", { class: "tool" }, h("summary", {}, icon("file"), t("sources_used", { n: sources.length })),
      h("div", {}, sources.map((item, index) => h("div", { class: "src" }, h("b", {}, `[${index + 1}] ${item.name}`), h("small", {}, item.text)))));
    this.extra.replaceChildren(...[found, ...tools.map(toolBlock)].filter(Boolean));
  }

  draw() {
    const { message } = this;
    const { content, reasoning, meta } = message;
    this.think.hidden = !reasoning.trim();
    this.think.querySelector("summary span").textContent = t(this.writing && !content ? "thinking" : "thoughts");
    this.thinkText.textContent = reasoning.trim();
    this.body.replaceChildren(render(content));
    this.body.classList.toggle("writing", this.writing && Boolean(content));
    if (this.writing) {
      const waiting = !content && !reasoning ? this.status ?? t("status.reading") : this.status;
      this.after.replaceChildren(...(waiting ? [h("div", { class: "status" }, h("span", { class: "spin" }), waiting)] : []));
      return;
    }
    const pictures = (meta.tools ?? []).filter((tool) => tool.view?.image_id).map((tool) => picture(tool.view.image_id));
    const notes = [["trimmed", "note.trimmed"], ["partial_files", "note.partial_files"], ["looped", "note.looped"], ["cut", "note.cut"]]
      .filter(([key]) => meta[key]).map(([, key]) => h("div", {}, h("span", { class: "note" }, t(key))));
    const retry = act(() => this.handlers.retry(message));
    const failure = meta.error && h("div", { class: "fail" }, h("span", {}, errorText(meta.error.code, meta.error.params)), h("button", { class: "btn small", onclick: retry }, t("try_again")));
    this.after.replaceChildren(...[...pictures, ...notes, failure, h("div", { class: "acts" }, ...branches(message, this.handlers),
      iconButton("copy", t("copy"), act(() => copy(message.content))), iconButton("retry", t("retry"), retry),
      iconButton("speak", t("speak"), () => speak(message.content)), stats(meta))].filter(Boolean));
  }
}
