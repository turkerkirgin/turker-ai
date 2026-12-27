// Navigation, chat list and download progress.
import { del, patch } from "./api.js";
import { t } from "./i18n.js";
import { isActive, loadChats, on, state } from "./state.js";
import { confirmDelete, dialog, fail, field, h, icon, iconButton, logo, menu, number } from "./ui.js";

const DAY = 86400000;
const NAV = [["models", "cpu"], ["images", "image"], ["projects", "folder"], ["assistants", "mask"]];
let list, nav, foot, searchTimer;
export let searchInput;

const place = () => location.hash.split("/")[1]?.split("?")[0] ?? "";
const openId = () => location.hash.match(/^#\/chat\/(\w+)/)?.[1];

function groupOf(chat) {
  if (chat.pinned) return t("pinned");
  const today = new Date().setHours(0, 0, 0, 0);
  const time = chat.updated * 1000;
  if (time >= today) return t("today");
  if (time >= today - DAY) return t("yesterday");
  return time >= today - 7 * DAY ? t("this_week") : t("older");
}

function rename(chat) {
  const input = h("input", { type: "text", value: chat.title, maxlength: 200 });
  dialog({ title: t("rename"), body: field(t("name"), input), action: t("save"), save: async () => { await patch(`/api/chats/${chat.id}`, { title: input.value.trim() }); await loadChats(); } });
}

function chatMenu(event, chat) {
  const change = (changes) => async () => { await patch(`/api/chats/${chat.id}`, changes); await loadChats(searchInput.value); };
  menu(event.currentTarget, [
    { label: t(chat.pinned ? "unpin" : "pin"), icon: "pin", run: change({ pinned: !chat.pinned }) },
    { label: t("rename"), icon: "pen", run: () => rename(chat) },
    { label: t("export_md"), icon: "down", run: () => { location.href = `/api/chats/${chat.id}/export?form=md`; } },
    ...(state.projects.length ? [{ title: t("move_to") }, ...state.projects.map((project) => ({ label: project.name, icon: "folder", checked: project.id === chat.project_id, run: change({ project_id: project.id === chat.project_id ? null : project.id }) }))] : []),
    "-", { label: t("delete"), icon: "trash", danger: true, run: () => confirmDelete(t("delete_chat", { name: chat.title }), async () => {
      await del(`/api/chats/${chat.id}`);
      if (openId() === chat.id) location.hash = "#/new";
      await loadChats(searchInput.value);
    }) }]);
}

function drawChats() {
  const nodes = [];
  let last = "";
  for (const chat of state.chats) {
    const group = groupOf(chat);
    if (group !== last) nodes.push(h("div", { class: "group" }, last = group));
    nodes.push(h("div", { class: `chat-row ${openId() === chat.id ? "on" : ""}` },
      h("a", { href: `#/chat/${chat.id}`, title: chat.title }, h("span", {}, chat.title || t("new_chat")), chat.snippet && h("small", {}, chat.snippet)),
      iconButton("dots", t("options"), (event) => chatMenu(event, chat))));
  }
  if (!nodes.length) nodes.push(h("div", { class: "group" }, t(searchInput.value ? "nothing_found" : "no_chats")));
  list.replaceChildren(...nodes);
}

function drawFoot() {
  const running = state.downloads.filter(isActive);
  const total = running.reduce((sum, job) => sum + job.total, 0);
  const done = running.reduce((sum, job) => sum + job.done, 0);
  const speed = running.reduce((sum, job) => sum + job.speed, 0);
  const share = total ? done / total : 0;
  foot.replaceChildren(...[running.length && h("a", { class: "dl-mini", href: "#/models", style: "display:grid" },
    h("div", {}, h("b", {}, running.length === 1 ? running[0].title : t("downloads_n", { n: running.length })), h("span", {}, `${number(share * 100)}%`)),
    h("div", { class: "bar" }, h("i", { style: `width:${share * 100}%` })), speed > 0 && h("span", {}, `${number(speed / 1e6, 1)} MB/s`)),
  h("a", { href: "#/settings", class: place() === "settings" ? "on" : "" }, icon("gear"), t("settings"))].filter(Boolean));
}

export function markPlace() {
  nav.replaceChildren(h("a", { href: "#/new", class: place() === "new" ? "on" : "" }, icon("plus"), t("new_chat")),
    ...NAV.map(([name, image]) => h("a", { href: `#/${name}`, class: place() === name ? "on" : "" }, icon(image), t(name))));
  drawChats();
  drawFoot();
}

export function buildSidebar() {
  searchInput = h("input", { type: "text", placeholder: t("search_chats"), "aria-label": t("search_chats"), oninput: () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => loadChats(searchInput.value).catch(fail), 200);
  } });
  nav = h("nav", { class: "nav" });
  list = h("div", { id: "chatList" });
  foot = h("div", { class: "side-foot" });
  document.getElementById("sidebar").replaceChildren(
    h("div", { class: "side-top" }, logo(), h("span", {}, "Türker AI"), iconButton("panel", t("hide_sidebar"), () => dispatchEvent(new Event("toggle-side")))),
    nav, h("div", { class: "side-search" }, icon("search"), searchInput), list, foot);
  markPlace();
}
on("chats", () => list && drawChats());
on("downloads", () => foot && drawFoot());
