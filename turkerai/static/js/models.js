// Model page: this computer, suggestions, catalog, Hugging Face search, downloads, library.
import { del, get, patch, post } from "./api.js";
import { errorText, t } from "./i18n.js";
import { isActive, loadModels, on, pollDownloads, saveSettings, state } from "./state.js";
import { act, button, bytes, confirmDelete, dialog, fail, field, h, icon, iconButton, memory, menu, number, page, pageHead } from "./ui.js";

let root = null;
let shown = {};       // sections that are redrawn when data changes
let hardware = null;
let catalog = [];
const language = () => document.documentElement.lang;

const speedText = (fit) => t("about_speed", { n: number(fit.speed, 0) });
function fitTag(fit) {
  const place = fit.level === "no" ? "" : ` · ${speedText(fit)}`;
  return h("span", { class: `tag ${fit.level}`, title: t(`place.${fit.place}`) }, t(`fit.${fit.level}`) + place);
}

function computer() {
  const gpu = hardware.best_gpu;
  const facts = [[t("graphics"), gpu ? `${gpu.name} · ${memory(gpu.memory)}` : t("no_graphics")], [t("ram"), memory(hardware.ram)],
    [t("processor"), hardware.cpu.replace(/\((R|TM)\)/gi, "")], [t("disk_free"), bytes(hardware.disk_free)]];
  const { engine } = hardware;
  return h("div", { class: "panel pc" }, h("dl", {}, facts.map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value)))),
    h("span", { class: `tag ${engine.installed ? "great" : ""}` }, engine.installed ? t("engine_ready", { name: engine.variant }) : t("engine_later")),
    iconButton("refresh", t("scan_again"), act(async () => { hardware = await get("/api/hardware?refresh=true"); catalog = await get("/api/catalog"); draw(); })));
}

async function startDownload(body) {
  await post("/api/models/download", body);
  await pollDownloads();
}
const installed = (repo, quant) => state.models.some((model) => model.repo === repo && (!quant || model.quant === quant));
const running = (repo, quant) => state.downloads.some((job) => isActive(job) && job.payload.repo === repo && (!quant || job.payload.quant === quant));

function downloadButton(model, file, kind = "small") {
  if (installed(model.repo, file.quant)) return h("span", { class: "tag great" }, icon("check"), t("installed"));
  if (running(model.repo, file.quant)) return h("span", { class: "tag" }, h("span", { class: "spin" }), t("downloading"));
  const size = file.size + (model.vision?.size ?? 0);
  const node = button(kind.includes("small") ? t("download") : t("download_size", { size: bytes(size) }), act(() => startDownload({ catalog_id: model.id, repo: model.repo, file: file.name })), kind, "down");
  node.disabled = file.fit.level === "no";
  return node;
}

function suggestions() {
  const order = { best: 0, fast: 1, strong: 2 };
  const picks = catalog.filter((model) => model.pick).sort((a, b) => order[a.pick] - order[b.pick]);
  if (!picks.length) return h("div", { class: "panel" }, t("nothing_fits"));
  return h("div", { class: "picks" }, picks.map((model) => {
    const file = model.files.find((item) => item.name === model.best);
    return h("article", { class: `pick ${model.pick}` }, h("span", { class: "why" }, t(`pick.${model.pick}`)), h("h3", {}, model.name), h("p", {}, model.about[language()]),
      h("div", { class: "tags" }, fitTag(file.fit), ...model.tags.map((tag) => h("span", { class: "tag" }, t(`tag.${tag}`)))), downloadButton(model, file, model.pick === "best" ? "primary" : ""));
  }));
}

function quants(model) {
  return h("div", { class: "more" }, [...model.files].sort((a, b) => a.size - b.size).map((file) => h("div", { class: "quant" },
    h("span", {}, h("b", {}, file.quant), file.name === model.best && h("span", { class: "tag good", style: "margin-left:8px" }, t("suggested"))),
    h("span", { class: "num" }, bytes(file.size)), h("span", {}, fitTag(file.fit)), h("span", {}, downloadButton(model, file)))));
}

function catalogRow(model) {
  const best = model.files.find((file) => file.name === model.best);
  const box = h("div");
  const toggleQuants = button(t("versions"), () => { box.firstChild ? box.replaceChildren() : box.replaceChildren(quants(model)); }, "small");
  const row = h("div", { class: "item" }, h("div", { class: "grow" }, h("h3", {}, model.name), h("p", {}, model.about[language()]),
    h("div", { class: "tags" }, best ? fitTag(best.fit) : h("span", { class: "tag no" }, t("fit.no")), h("span", { class: "tag" }, model.maker), ...model.tags.map((tag) => h("span", { class: "tag" }, t(`tag.${tag}`))), h("span", { class: "tag" }, model.license))),
  h("div", { class: "side" }, toggleQuants, best && downloadButton(model, best)));
  return [row, box];
}

// ---- Hugging Face search ----
function hubSection() {
  const results = h("div");
  const query = h("input", { type: "text", placeholder: t("hub_placeholder"), "aria-label": t("hub_placeholder") });
  const sort = h("select", { "aria-label": t("sort") }, ["trending", "downloads", "likes", "new"].map((name) => h("option", { value: name }, t(`sort.${name}`))));
  const run = async () => {
    results.replaceChildren(h("div", { class: "empty" }, h("span", { class: "spin" })));
    try {
      const found = await get(`/api/hub/search?q=${encodeURIComponent(query.value)}&sort=${sort.value}`);
      results.replaceChildren(found.length ? h("div", { class: "list" }, found.flatMap(hubRow)) : h("div", { class: "empty" }, t("nothing_found")));
    } catch (error) { results.replaceChildren(h("div", { class: "empty" }, error.shown ?? t("err.unexpected"))); }
  };
  sort.addEventListener("change", run);
  const form = h("form", { class: "search-row", onsubmit: (event) => { event.preventDefault(); run(); } }, query, sort, h("button", { class: "btn primary" }, icon("search"), t("search")));
  run();
  return h("div", { class: "sect" }, h("p", { class: "help" }, t("hub_help")), form, results);
}

function hubRow(model) {
  const box = h("div");
  const open = act(async () => {
    if (box.firstChild) return box.replaceChildren();
    box.replaceChildren(h("div", { class: "more" }, h("span", { class: "spin" })));
    try {
      const details = await get(`/api/hub/model?repo=${encodeURIComponent(model.repo)}`);
      box.replaceChildren(quants(details));
      box.firstChild.prepend(h("p", { class: "help", style: "padding:8px 0" }, t("license", { name: details.license || t("unknown") }), " · ", h("a", { href: `https://huggingface.co/${model.repo}`, target: "_blank", rel: "noopener noreferrer" }, t("model_page"))));
    } catch (error) { box.replaceChildren(); throw error; }
  });
  return [h("div", { class: "item" }, h("div", { class: "grow" }, h("h3", {}, model.repo), h("div", { class: "tags" }, h("span", { class: "tag" }, icon("down"), number(model.downloads)), h("span", { class: "tag" }, `♥ ${number(model.likes)}`), h("span", { class: "tag" }, model.created),
    model.vision && h("span", { class: "tag" }, t("tag.vision")), model.gated && h("span", { class: "tag slow" }, t("gated")))), h("div", { class: "side" }, button(t("versions"), open, "small"))), box];
}

// ---- downloads and library ----
function downloadRow(job) {
  const share = job.total ? job.done / job.total : 0;
  const call = (path) => act(async () => { await post(`/api/downloads/${job.id}/${path}`); await pollDownloads(); });
  const left = job.speed > 0 ? ` · ${number(job.speed / 1e6, 1)} MB/s · ${t("minutes_left", { n: Math.max(1, Math.round((job.total - job.done) / job.speed / 60)) })}` : "";
  const text = job.status === "error" ? errorText(job.error) : `${t(`job.${job.status}`)} · ${bytes(job.done)} / ${bytes(job.total)}${left}`;
  return h("div", { class: "item" }, h("div", { class: "grow" }, h("h3", {}, job.kind === "engine" ? t("engine_download", { name: job.title }) : job.title), h("div", { class: "bar" }, h("i", { style: `width:${share * 100}%` })), h("p", {}, text)),
    h("div", { class: "side" }, isActive(job) ? iconButton("pause", t("pause"), call("pause")) : iconButton("play", t("resume"), call("resume")), iconButton("x", t("cancel"), act(async () => { await del(`/api/downloads/${job.id}`); await pollDownloads(); }))));
}
function downloads() {
  const open = state.downloads.filter((job) => job.status !== "done");
  return open.length ? [h("h2", {}, t("downloads")), h("div", { class: "list" }, open.map(downloadRow))] : [];
}

function renameModel(model) {
  const input = h("input", { type: "text", value: model.name, maxlength: 120 });
  dialog({ title: t("rename"), body: field(t("name"), input), action: t("save"), save: async () => { await patch(`/api/models/${model.id}`, { name: input.value.trim() }); await loadModels(); } });
}
function libraryRow(model) {
  const isDefault = (state.defaultModel || state.models[0]?.id) === model.id;
  const more = (event) => menu(event.currentTarget, [{ label: t("make_default"), icon: "check", run: async () => { await saveSettings({ default_model: model.id }); await loadModels(); } }, { label: t("rename"), icon: "pen", run: () => renameModel(model) }, "-",
    { label: t(model.managed ? "delete" : "remove_from_list"), icon: "trash", danger: true, run: () => confirmDelete(t(model.managed ? "delete_model" : "forget_model", { name: model.name, size: bytes(model.size) }), async () => { await del(`/api/models/${model.id}`); await loadModels(); }) }]);
  return h("div", { class: "item" }, h("div", { class: "grow" }, h("h3", {}, model.name), h("div", { class: "tags" }, model.missing ? h("span", { class: "tag no" }, t("file_missing")) : isDefault && h("span", { class: "tag good" }, t("default")), h("span", { class: "tag" }, `${model.quant || "GGUF"} · ${bytes(model.size)}`),
    h("span", { class: "tag", title: t("context_help") }, t("context_n", { n: number(model.context) })), model.vision && h("span", { class: "tag" }, t("tag.vision")), h("span", { class: "tag" }, model.speed ? t("measured", { n: number(model.speed, 0) }) : speedText(model.fit)))),
  h("div", { class: "side" }, button(t("chat"), act(async () => { await saveSettings({ default_model: model.id }); await loadModels(); location.hash = "#/new"; }), "small primary"), iconButton("dots", t("options"), more)));
}
function importDialog() {
  const input = h("input", { type: "text", placeholder: "D:\\models" });
  dialog({ title: t("import"), body: field(t("import_path"), input, t("import_help")), action: t("add"), save: async () => { await post("/api/models/import", { path: input.value }); await loadModels(); } });
}
function library() {
  if (!state.models.length) return [];
  return [h("div", { class: "sect-head" }, h("h2", {}, t("my_models")), button(t("import"), importDialog, "small")), h("div", { class: "list" }, state.models.map(libraryRow))];
}

function draw() {
  if (!root) return;
  shown.computer.replaceChildren(computer());
  shown.picks.replaceChildren(h("h2", {}, t("suggestions")), suggestions());
  shown.downloads.replaceChildren(...downloads());
  shown.library.replaceChildren(...library());
  if (shown.tab === "catalog") shown.browse.replaceChildren(h("div", { class: "list" }, [...catalog].sort((a, b) => a.rank - b.rank).flatMap(catalogRow)));
}

export async function openModels(main) {
  [hardware, catalog] = await Promise.all([get("/api/hardware"), get("/api/catalog")]);
  shown = Object.fromEntries(["computer", "picks", "downloads", "library", "browse"].map((name) => [name, h("div", { class: "sect" })]));
  shown.tab = "catalog";
  const tabs = h("div", { class: "tabs", role: "tablist" }, ["catalog", "hub"].map((name) => h("button", { type: "button", role: "tab", "aria-selected": String(name === "catalog"), onclick: (event) => {
    shown.tab = name;
    tabs.querySelectorAll("button").forEach((tab) => tab.setAttribute("aria-selected", String(tab === event.currentTarget)));
    if (name === "hub") shown.browse.replaceChildren(hubSection()); else draw();
  } }, t(`tab.${name}`))));
  const actions = state.models.length ? [] : [button(t("import"), importDialog)];
  main.replaceChildren(...page(pageHead(t("models"), t("models_text"), ...actions), shown.computer, shown.downloads, shown.library, shown.picks, h("div", { class: "sect" }, tabs, shown.browse)));
  root = main;
  draw();
  pollDownloads();
}
export function leaveModels() { root = null; }

on("models", draw);
on("installed", () => { if (root) get("/api/hardware").then((found) => { hardware = found; draw(); }).catch(fail); });
let lastStates = "";
on("downloads", () => {
  if (!root) return;
  shown.downloads.replaceChildren(...downloads());
  const states = state.downloads.map((job) => job.id + isActive(job)).join();
  if (states !== lastStates) { lastStates = states; draw(); }
});
