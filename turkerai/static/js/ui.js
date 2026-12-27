// Small helpers for building the page. Text always goes in as text, never as HTML.
import { t } from "./i18n.js";

const ICONS = {
  plus: "M12 5v14M5 12h14", search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM20 20l-4-4", panel: "M4 5h16v14H4zM9 5v14",
  cpu: "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4", image: "M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 5M15.5 9.5h.01",
  folder: "M3 6h6l2 2h10v11H3z", mask: "M12 3a5 5 0 1 0 0 10 5 5 0 0 0 0-10ZM4 21c1-4 4-6 8-6s7 2 8 6", gear: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2",
  dots: "M5 12h.01M12 12h.01M19 12h.01", chev: "m6 9 6 6 6-6", left: "m15 6-6 6 6 6", right: "m9 6 6 6-6 6", up: "M12 19V5M6 11l6-6 6 6", stop: "M7 7h10v10H7z",
  clip: "M20 11.5 12 19.5a5 5 0 0 1-7-7l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7L9.7 17.2a1.7 1.7 0 0 1-2.4-2.4L15 7", bulb: "M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.8.8 1 1.5 1 2.5h6c0-1 .2-1.700 1-2.500A6 6 0 0 0 12 3Z",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18", copy: "M9 9h11v11H9zM5 15H4V4h11v1", check: "m5 13 4 4L19 7", x: "M6 6l12 12M18 6 6 18",
  pen: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4", retry: "M4 12a8 8 0 1 0 2.500-5.800M4 4v5h5", speak: "M4 10v4h4l5 4V6l-5 4zM16.500 9a4 4 0 0 1 0 6M19 6.500a8 8 0 0 1 0 11", trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5",
  pin: "M9 4h6l-1 6 3 3H7l3-3zM12 13v7", down: "M12 4v11M7 11l5 5 5-5M5 20h14", play: "M8 5v14l11-7z", pause: "M9 5v14M15 5v14", calc: "M6 3h12v18H6zM9 7h6M9 12h.01M12 12h.01M15 12h.01M9 16h.01M12 16h.01M15 16h.01",
  file: "M6 3h8l4 4v14H6zM14 3v4h4", brain: "M9 4a3 3 0 0 0-3 3 3 3 0 0 0-1 5.500A3 3 0 0 0 7 18a3 3 0 0 0 5 1V5a3 3 0 0 0-3-1ZM15 4a3 3 0 0 1 3 3 3 3 0 0 1 1 5.500A3 3 0 0 1 17 18a3 3 0 0 1-5 1", eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500 19 19M19 5l-1.500 1.500M6.500 17.500 5 19", refresh: "M20 12a8 8 0 0 1-14 5M4 12a8 8 0 0 1 14-5M18 3v4h-4M6 21v-4h4",
};
const SVG = "http://www.w3.org/2000/svg";

export function icon(name) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "i");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

export const logo = () => h("img", { class: "logo", src: "/static/icon.svg", alt: "" });

/** Create an element: h("button", {class, onclick, title}, child, "text", …) */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value" || key === "checked" || key === "disabled" || key === "hidden") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

export const iconButton = (name, label, onclick, extra = {}) =>
  h("button", { type: "button", class: "icon-btn", title: label, "aria-label": label, onclick, ...extra }, icon(name));

export const button = (label, onclick, kind = "", iconName = null) =>
  h("button", { type: "button", class: `btn ${kind}`, onclick }, iconName && icon(iconName), label);

export function toggle(on, label, onchange) {
  const node = h("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(on), "aria-label": label });
  node.addEventListener("click", async () => {
    const next = node.getAttribute("aria-checked") !== "true";
    node.setAttribute("aria-checked", String(next));
    try { await onchange(next); } catch (error) { node.setAttribute("aria-checked", String(!next)); fail(error); }
  });
  return node;
}

export function toast(text, bad = false) {
  const node = h("div", { class: `toast ${bad ? "bad" : ""}` }, text);
  document.getElementById("toasts").append(node);
  setTimeout(() => node.remove(), bad ? 7000 : 3200);
}

export function fail(error) {
  if (error?.name === "AbortError") return;
  console.error(error);
  toast(error?.shown ?? t("err.unexpected"), true);
}

/** Run an async action from a click: blocks double clicks and shows errors. */
export const act = (work) => async (event) => {
  const source = event?.currentTarget;
  if (source) source.disabled = true;
  try { await work(event); } catch (error) { fail(error); } finally { if (source) source.disabled = false; }
};

let openMenu = null;
export function closeMenu() { openMenu?.remove(); openMenu = null; }

/** items: {label, note, icon, danger, checked, run} | {title} | "-" */
export function menu(anchor, items) {
  closeMenu();
  const node = h("div", { class: "menu", role: "menu" }, items.filter(Boolean).map((item) => {
    if (item === "-") return h("hr");
    if (item.title) return h("h4", {}, item.title);
    return h("button", { type: "button", role: "menuitem", class: item.danger ? "danger" : "", onclick: () => { closeMenu(); Promise.resolve(item.run()).catch(fail); } },
      item.icon && icon(item.icon), h("span", { class: "txt" }, item.label, item.note && h("small", {}, item.note)), item.checked && icon("check"));
  }));
  document.body.append(node);
  const box = anchor.getBoundingClientRect();
  const left = Math.min(box.left, innerWidth - node.offsetWidth - 8);
  const below = box.bottom + 5 + node.offsetHeight < innerHeight;
  node.style.left = `${Math.max(8, left)}px`;
  node.style.top = `${below ? box.bottom + 5 : Math.max(8, box.top - node.offsetHeight - 5)}px`;
  openMenu = node;
  node.querySelector("button")?.focus();
}
addEventListener("pointerdown", (event) => { if (openMenu && !openMenu.contains(event.target)) closeMenu(); });
addEventListener("keydown", (event) => {
  if (!openMenu) return;
  if (event.key === "Escape") { event.preventDefault(); closeMenu(); }
  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
  event.preventDefault();
  const buttons = [...openMenu.querySelectorAll("button")];
  const step = event.key === "ArrowDown" ? 1 : -1;
  buttons[(buttons.indexOf(document.activeElement) + step + buttons.length) % buttons.length]?.focus();
});

/** Show a form in a dialog. `save` may throw: the dialog stays open and shows the error. */
export function dialog({ title, body, action, danger = false, save }) {
  const submit = h("button", { class: `btn ${danger ? "danger" : "primary"}` }, action);
  const node = h("dialog", { "aria-label": title }, h("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      submit.disabled = true;
      try { await save?.(); node.close(); } catch (error) { fail(error); } finally { submit.disabled = false; }
    },
  }, h("h2", {}, title), body, h("div", { class: "row-end" }, button(t("cancel"), () => node.close()), submit)));
  node.addEventListener("close", () => node.remove());
  document.body.append(node);
  node.showModal();
  return node;
}

export const confirmDelete = (text, run) => dialog({ title: t("sure"), body: h("p", {}, text), action: t("delete"), danger: true, save: run });

export function zoom(source) {
  const node = h("dialog", { class: "zoom", onclick: () => node.close() }, h("img", { src: source, alt: "" }));
  node.addEventListener("close", () => node.remove());
  document.body.append(node);
  node.showModal();
}

export const field = (label, input, help) => h("label", { class: "field" }, h("span", {}, label), input, help && h("small", {}, help));
export const bytes = (size) => size >= 1e9 ? `${number(size / 1e9, 1)} GB` : `${number(size / 1e6, 0)} MB`;
export const memory = (size) => `${number(size / 2 ** 30, 0)} GB`;
export const number = (value, digits = 0) => value.toLocaleString(document.documentElement.lang, { maximumFractionDigits: digits });
export async function copy(text) { await navigator.clipboard.writeText(text); toast(t("copied")); }

export function pageHead(title, text, ...actions) {
  return h("div", { class: "page-head" }, h("div", {}, h("h1", {}, title), text && h("p", {}, text)), ...actions);
}
export function page(...content) { // falsy parts are skipped
  const top = h("div", { class: "top" }, iconButton("panel", t("show_sidebar"), () => dispatchEvent(new Event("toggle-side")), { class: "icon-btn show-side" }));
  return [top, h("div", { class: "page" }, h("div", { class: "in" }, content))];
}
