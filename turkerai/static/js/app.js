// Start: load data, build the frame, follow the address.
import { get } from "./api.js";
import { leaveChat, openChat, stopAnswer } from "./chat.js";
import { loadLanguage, t } from "./i18n.js";
import { leaveImages, openImages } from "./images.js";
import { openAssistants, openProject, openProjects } from "./library.js";
import { leaveModels, openModels } from "./models.js";
import { openSettings } from "./settings.js";
import { buildSidebar, markPlace, searchInput } from "./sidebar.js";
import { applyTheme, loadChats, loadLibrary, loadModels, pollDownloads, state } from "./state.js";
import { button, closeMenu, h } from "./ui.js";

const main = document.getElementById("main");
let turn = 0;

const routes = {
  new: (_, query) => openChat(main, null, { project_id: query.get("project"), assistant_id: query.get("assistant") }),
  chat: (id) => openChat(main, id),
  models: () => openModels(main),
  images: () => openImages(main),
  projects: () => openProjects(main),
  project: (id) => openProject(main, id),
  assistants: () => openAssistants(main),
  settings: (name) => openSettings(main, name),
};

async function go() {
  const mine = ++turn;
  closeMenu();
  leaveChat();
  leaveModels();
  leaveImages();
  document.body.classList.remove("side-open");
  const [path, search] = location.hash.slice(2).split("?");
  const [name, argument] = path.split("/");
  markPlace();
  try {
    await (routes[name] ?? routes.new)(argument, new URLSearchParams(search));
  } catch (error) {
    if (mine !== turn) return;
    console.error(error);
    main.replaceChildren(h("div", { class: "hello" }, h("h1", {}, error.shown ?? t("err.unexpected")), button(t("new_chat"), () => { location.hash = "#/new"; go(); }, "primary")));
  }
}

function toggleSide() {
  const small = matchMedia("(max-width: 820px)").matches;
  document.body.classList.toggle(small ? "side-open" : "no-side");
  if (!small) localStorage.noSide = document.body.classList.contains("no-side") ? "1" : "";
}

function shortcuts(event) {
  const key = event.key.toLowerCase();
  if (event.ctrlKey || event.metaKey) {
    if (key === "b") { event.preventDefault(); toggleSide(); }
    if (key === "k") { event.preventDefault(); searchInput.focus(); }
    if (key === "o" && event.shiftKey) { event.preventDefault(); location.hash = "#/new"; }
  } else if (key === "escape" && !event.defaultPrevented && !document.querySelector("dialog[open]")) stopAnswer();
}

async function start() {
  state.settings = await get("/api/settings");
  await loadLanguage(state.settings.language);
  applyTheme();
  document.body.classList.toggle("no-side", localStorage.noSide === "1");
  buildSidebar();
  await Promise.all([loadModels(), loadChats(), loadLibrary()]);
  addEventListener("hashchange", go);
  addEventListener("toggle-side", toggleSide);
  addEventListener("keydown", shortcuts);
  addEventListener("language", () => { buildSidebar(); go(); });
  document.getElementById("shade").addEventListener("click", toggleSide);
  const hasModels = state.models.length > 0 || state.connections.length > 0;
  if (!location.hash) history.replaceState(null, "", hasModels ? "#/new" : "#/models");
  await go();
  pollDownloads();
}

start().catch((error) => {
  console.error(error);
  main.replaceChildren(h("div", { class: "hello" }, h("h1", {}, error.shown ?? String(error.message))));
});
