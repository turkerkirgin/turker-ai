// Picture page.
import { del, get, post } from "./api.js";
import { errorText, t } from "./i18n.js";
import { isActive, on, pollDownloads, state } from "./state.js";
import { act, button, bytes, confirmDelete, copy, fail, h, icon, iconButton, page, pageHead, zoom } from "./ui.js";

let root = null;
let grid, setup, prompt, size, timer;

function shot(image) {
  const again = () => { prompt.value = image.prompt; prompt.focus(); };
  const busy = image.status === "queued" || image.status === "running";
  const frame = image.status === "done"
    ? h("button", { type: "button", class: "frame done", onclick: () => zoom(`/images/${image.id}`) }, h("img", { src: `/images/${image.id}`, alt: image.prompt, loading: "lazy" }))
    : h("div", { class: "frame" }, busy ? h("div", { class: "wait" }, t(image.status === "queued" ? "image_queued" : "image_making"), h("div", { class: "bar" }, h("i", { style: `width:${image.progress * 100}%` }))) : h("div", { class: "wait" }, errorText(image.error)));
  const remove = () => confirmDelete(t("delete_image"), async () => { await del(`/api/images/${image.id}`); await refresh(); });
  return h("figure", { class: "shot", style: "margin:0" }, frame, h("p", { title: image.prompt }, image.prompt), h("div", { class: "side" },
    image.status === "done" && h("a", { class: "icon-btn", href: `/images/${image.id}`, download: `turker-ai-${image.id}.png`, title: t("save_image"), "aria-label": t("save_image") }, icon("down")),
    busy ? iconButton("stop", t("stop"), act(async () => { await post(`/api/images/${image.id}/cancel`); await refresh(); })) : iconButton("retry", t("use_again"), again),
    iconButton("copy", t("copy_prompt"), act(() => copy(image.prompt))), !busy && iconButton("trash", t("delete"), remove)));
}

function drawSetup(status) {
  if (status.ready) return setup.replaceChildren(form());
  const busy = state.downloads.some((job) => isActive(job) && (job.kind === "image" || job.payload.kind === "sd"));
  const start = button(t("download_size", { size: bytes(status.size) }), act(async () => { await post("/api/images/install"); await pollDownloads(); await refresh(); }), "primary", "down");
  setup.replaceChildren(h("div", { class: "panel sect" }, h("h2", {}, t("image_setup")), h("p", { class: "help" }, t("image_setup_text", { name: status.model, license: status.license })),
    !status.enough_memory && h("p", {}, h("span", { class: "note" }, t("image_memory"))), h("div", {}, busy ? h("span", { class: "status" }, h("span", { class: "spin" }), t("downloading")) : start)));
}
function form() {
  const go = act(async () => { await post("/api/images", { prompt: prompt.value, size: size.value }); await refresh(); });
  return h("form", { class: "panel sect", onsubmit: (event) => { event.preventDefault(); go(event); } }, prompt, h("div", { class: "search-row", style: "justify-content:flex-end" }, size, h("button", { class: "btn primary" }, t("create"))));
}

async function refresh() {
  clearTimeout(timer);
  if (!root) return;
  const { status, images } = await get("/api/images");
  if (!setup.querySelector("form") || !status.ready) drawSetup(status);
  grid.replaceChildren(...images.map(shot));
  if (!images.length && status.ready) grid.replaceChildren(h("p", { class: "help" }, t("no_images")));
  const busy = images.some((image) => image.status === "queued" || image.status === "running");
  if (busy) timer = setTimeout(() => refresh().catch(fail), 1200);
}

export async function openImages(main) {
  prompt = h("textarea", { rows: 3, placeholder: t("image_placeholder"), "aria-label": t("image_placeholder"), maxlength: 3000, required: true });
  size = h("select", { "aria-label": t("size"), style: "width:auto" }, ["square", "wide", "tall", "small"].map((name) => h("option", { value: name }, t(`size.${name}`))));
  setup = h("div");
  grid = h("div", { class: "shots" });
  main.replaceChildren(...page(pageHead(t("images"), t("images_text")), setup, grid));
  root = main;
  await refresh();
}
export function leaveImages() { root = null; clearTimeout(timer); }
on("installed", () => refresh().catch(fail));
