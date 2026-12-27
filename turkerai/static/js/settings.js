// Settings page.
import { del, get, post, text } from "./api.js";
import { loadLanguage, t } from "./i18n.js";
import { isActive, loadChats, loadModels, pollDownloads, saveSettings, state } from "./state.js";
import { act, button, bytes, confirmDelete, copy, dialog, field, h, iconButton, page, pageHead, toast, toggle } from "./ui.js";

const SECTIONS = ["general", "personal", "engine", "documents", "web", "connections", "api", "about"];
let main = null;

const row = (title, help, control) => h("div", { class: "set" }, h("div", {}, h("b", {}, title), help && h("p", {}, help)), control);
const tall = (title, help, ...controls) => h("div", { class: "set tall" }, h("div", {}, h("b", {}, title), help && h("p", {}, help)), ...controls);
const switchRow = (key, title, help) => row(title, help, toggle(state.settings[key], title, (value) => saveSettings({ [key]: value })));

function choose(key, options, after) {
  const node = h("select", { "aria-label": t(key), onchange: act(async () => {
    const value = typeof state.settings[key] === "number" ? Number(node.value) : node.value;
    await saveSettings({ [key]: value });
    await after?.();
  }) }, options.map(([value, label]) => h("option", { value }, label)));
  node.value = String(state.settings[key]);
  return node;
}
function textBox(key, { secret = false, rows = 0, placeholder = "", after } = {}) {
  const set = state.settings[key];
  const input = rows ? h("textarea", { rows, value: set, placeholder }) : h("input", { type: secret ? "password" : "text", value: secret ? "" : set, placeholder: secret && set ? t("saved_secret") : placeholder, autocomplete: "off" });
  input.setAttribute("aria-label", t(key));
  const store = async (value) => { await saveSettings({ [key]: value }); toast(t("saved")); await (after ?? (secret ? redraw : null))?.(); };
  const save = act(async () => { if (!secret || input.value.trim()) await store(input.value.trim()); });
  return h("div", { class: rows ? "sect" : "search-row" }, input, h("div", {}, button(t("save"), save, rows ? "small" : "")),
    secret && set && button(t("remove"), act(() => store("")), "danger"));
}

const redraw = () => openSettings(main, location.hash.split("/")[2]);
const views = {
  general: () => [
    row(t("language"), "", choose("language", [["", t("automatic")], ["tr", "Türkçe"], ["en", "English"]], async () => { await loadLanguage(state.settings.language); dispatchEvent(new Event("language")); })),
    row(t("theme"), "", choose("theme", [["system", t("theme.system")], ["light", t("theme.light")], ["dark", t("theme.dark")]])),
    switchRow("offline", t("offline"), t("offline_help")),
    row(t("delete_chats"), t("delete_chats_help"), button(t("delete_all"), () => confirmDelete(t("delete_chats_sure"), async () => { await del("/api/chats"); await loadChats(); }), "danger")),
    row(t("quit"), t("quit_help"), button(t("quit"), act(async () => { await post("/api/quit"); document.body.replaceChildren(h("div", { class: "hello", style: "width:100%" }, h("h1", {}, t("closed")), h("p", {}, t("closed_text")))); window.close(); })))],
  personal: async () => {
    const memories = await get("/api/memories");
    const input = h("input", { type: "text", maxlength: 300, placeholder: t("memory_example"), "aria-label": t("add_memory") });
    const add = act(async () => { if (input.value.trim()) { await post("/api/memories", { text: input.value }); redraw(); } });
    return [tall(t("about_me"), t("about_me_help"), textBox("about_me", { rows: 4 })), tall(t("answer_style"), t("answer_style_help"), textBox("answer_style", { rows: 3 })), switchRow("memory_enabled", t("memory"), t("memory_help")),
      h("div", { class: "set tall" }, memories.length > 0 && h("div", { class: "list" }, memories.map((item) => h("div", { class: "item" }, h("div", { class: "grow" }, item.text), iconButton("trash", t("delete"), act(async () => { await del(`/api/memories/${item.id}`); redraw(); }))))), h("div", { class: "search-row" }, input, button(t("add"), add)))];
  },
  engine: async () => {
    const { engine } = await get("/api/hardware");
    const install = button(t("install"), act(async () => { await post("/api/engine/install"); await pollDownloads(); toast(t("downloading")); }));
    const newest = engine.installed && engine.variant === engine.wanted;
    return [row(t("engine"), engine.installed ? `llama.cpp ${engine.version} · ${engine.variant}` : t("engine_later"), newest ? null : install),
      row(t("backend"), t("backend_help"), choose("backend", [["auto", t("automatic")], ["cuda13", "NVIDIA CUDA 13"], ["cuda12", "NVIDIA CUDA 12"], ["vulkan", "Vulkan"], ["metal", "Metal"], ["cpu", t("processor")]], redraw)),
      row(t("context_size"), t("context_size_help"), choose("context_size", [["0", t("automatic")], ...[4096, 8192, 16384, 32768, 65536, 131072].map((size) => [String(size), size.toLocaleString(document.documentElement.lang)])], loadModels)),
      row(t("idle_minutes"), t("idle_minutes_help"), choose("idle_minutes", [[5, t("minutes", { n: 5 })], [15, t("minutes", { n: 15 })], [60, t("minutes", { n: 60 })], [0, t("never")]])),
      tall(t("models_dir"), t("models_dir_help", { path: state.settings.effective_models_dir }), textBox("models_dir", { placeholder: "D:\\TurkerAI-models" })), tall(t("hf_token"), t("hf_token_help"), textBox("hf_token", { secret: true }))];
  },
  documents: () => {
    const busy = state.downloads.some((job) => job.kind === "embedding" && isActive(job));
    const install = button(t("download_size", { size: bytes(309855456) }), act(async () => { await post("/api/embedding/install"); await pollDownloads(); redraw(); }), "primary", "down");
    return [row(t("smart_search"), t("smart_search_help"), state.settings.embedding ? h("span", { class: "tag great" }, t("installed")) : busy ? h("span", { class: "tag" }, t("downloading")) : install)];
  },
  web: () => {
    const { search_provider: provider } = state.settings;
    return [row(t("search_provider"), t("search_provider_help"), choose("search_provider", [["auto", t("search.auto")], ["brave", "Brave Search API"], ["tavily", "Tavily"], ["searxng", "SearXNG"]], redraw)),
      ["brave", "tavily"].includes(provider) && tall(t("search_key"), t("search_key_help"), textBox("search_key", { secret: true })), provider === "searxng" && tall(t("search_url"), t("search_url_help"), textBox("search_url", { placeholder: "http://127.0.0.1:8080" }))];
  },
  connections: () => {
    const list = state.connections.map((item) => h("div", { class: "item" }, h("div", { class: "grow" }, h("h3", {}, item.name), h("p", {}, `${item.base_url} · ${t("models_n", { n: item.models.length })}`)), h("div", { class: "side" },
      iconButton("refresh", t("refresh"), act(async () => { await post(`/api/connections/${item.id}/refresh`); await loadModels(); redraw(); })), iconButton("trash", t("delete"), () => confirmDelete(t("delete_connection", { name: item.name }), async () => { await del(`/api/connections/${item.id}`); await loadModels(); redraw(); })))));
    return [h("p", { class: "help" }, t("connections_text")), list.length > 0 && h("div", { class: "list", style: "margin-top:14px" }, list), h("div", { class: "set" }, button(t("new_connection"), connectionForm, "", "plus"))];
  },
  api: () => {
    const address = `${location.origin}/v1`;
    const line = (label, value) => tall(label, "", h("div", { class: "copy" }, h("input", { type: "text", readonly: true, value, "aria-label": label }), iconButton("copy", t("copy"), act(() => copy(value)))));
    return [row(t("api_enabled"), t("api_help"), toggle(state.settings.api_enabled, t("api_enabled"), async (value) => { await saveSettings({ api_enabled: value }); redraw(); })),
      ...(state.settings.api_enabled ? [line(t("address"), address), line(t("key"), state.settings.api_key), row(t("new_key"), t("new_key_help"), button(t("new_key"), act(async () => { state.settings = await post("/api/settings/api-key"); redraw(); })))] : [])];
  },
  about: () => {
    const report = h("pre", { class: "report", hidden: true });
    const make = act(async () => { report.textContent = await text("/api/diagnostics"); report.hidden = false; await copy(report.textContent); });
    const check = act(async () => { const found = await get("/api/update"); toast(found.newer ? t("update_found", { version: found.latest }) : t("update_none")); if (found.newer) open(found.url, "_blank", "noopener"); });
    return [row(`Türker AI ${state.settings.version}`, t("about_text"), button(t("check_update"), check)), row(t("source_code"), t("license_text"), h("a", { href: "https://github.com/turkerkirgin/turker-ai", target: "_blank", rel: "noopener noreferrer" }, "GitHub")),
      row(t("data_dir"), state.settings.data_dir, iconButton("copy", t("copy"), act(() => copy(state.settings.data_dir)))), row(t("report"), t("report_help"), button(t("make_report"), make)), report];
  },
};

function connectionForm() {
  const name = h("input", { type: "text", required: true, maxlength: 60, placeholder: "Ollama" });
  const address = h("input", { type: "text", required: true, placeholder: "http://127.0.0.1:11434/v1" });
  const key = h("input", { type: "password", autocomplete: "off" });
  dialog({ title: t("new_connection"), action: t("connect"), body: h("div", { class: "sect" }, field(t("name"), name), field(t("address"), address, t("address_help")), field(t("key"), key, t("key_help"))), save: async () => {
    await post("/api/connections", { name: name.value.trim(), base_url: address.value, api_key: key.value });
    await loadModels();
    redraw();
  } });
}

export async function openSettings(target, name) {
  main = target;
  const section = SECTIONS.includes(name) ? name : "general";
  const content = await views[section]();
  const nav = h("nav", {}, SECTIONS.map((item) => h("button", { type: "button", "aria-current": String(item === section), onclick: () => { location.hash = `#/settings/${item}`; } }, t(`set.${item}`))));
  main.replaceChildren(...page(pageHead(t("settings")), h("div", { class: "settings" }, nav, h("div", { class: "panel" }, content))));
}
