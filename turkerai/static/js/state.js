// Shared data and a simple "something changed" signal.
import { get, patch } from "./api.js";
import { t } from "./i18n.js";
import { fail, toast } from "./ui.js";

export const state = { settings: {}, models: [], connections: [], runtime: {}, engine: {}, defaultModel: "", chats: [], projects: [], assistants: [], downloads: [] };
const bus = new EventTarget();

export const on = (name, run) => bus.addEventListener(name, (event) => run(event.detail));
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));

export async function saveSettings(changes) {
  state.settings = await patch("/api/settings", changes);
  if ("theme" in changes) applyTheme();
  emit("settings");
}

export function applyTheme() {
  const { theme } = state.settings;
  const dark = theme === "dark" || (theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.getElementById("hljsDark").disabled = !dark;
  document.getElementById("hljsLight").disabled = dark;
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

export async function loadModels() {
  const data = await get("/api/models");
  Object.assign(state, { models: data.models, connections: data.connections, runtime: data.runtime, engine: data.engine, defaultModel: data.default });
  emit("models");
}
export async function loadChats(query = "") {
  state.chats = await get(`/api/chats?q=${encodeURIComponent(query)}`);
  emit("chats");
}
export async function loadLibrary() {
  [state.projects, state.assistants] = await Promise.all([get("/api/projects"), get("/api/assistants")]);
  emit("library");
}

/** Every model that can answer: {id, name, note, vision, local} */
export function answerers() {
  const local = state.models.filter((model) => !model.missing).map((model) => ({
    id: model.id, name: model.name, note: [model.quant, model.vision && t("sees")].filter(Boolean).join(" · "), vision: model.vision, local: true,
  }));
  const remote = state.connections.flatMap((connection) => connection.models.map((name) => ({
    id: `${connection.id}:${name}`, name, note: connection.name, vision: true, local: false,
  })));
  return [...local, ...remote];
}
export const findModel = (id) => answerers().find((model) => model.id === id);
export const currentModel = (id) => findModel(id) ?? findModel(state.defaultModel) ?? answerers()[0];

// ---- downloads: ask every second while something is running ----
const ACTIVE = ["queued", "running", "verifying"];
export const isActive = (job) => ACTIVE.includes(job.status);
let timer = null;

export async function pollDownloads() {
  clearTimeout(timer);
  try {
    const before = new Map(state.downloads.map((job) => [job.id, job.status]));
    state.downloads = await get("/api/downloads");
    const finished = state.downloads.filter((job) => job.status === "done" && before.has(job.id) && before.get(job.id) !== "done");
    if (finished.length) {
      await loadModels();
      finished.filter((job) => job.kind !== "engine").forEach((job) => toast(t("download_ready", { name: job.title })));
      emit("installed");
    }
    emit("downloads");
  } catch (error) { fail(error); }
  if (state.downloads.some(isActive)) timer = setTimeout(pollDownloads, 1000);
}
