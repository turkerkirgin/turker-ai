// Projects (instructions + files) and assistants (a role with its own instructions).
import { del, get, post, put, upload } from "./api.js";
import { t } from "./i18n.js";
import { answerers, loadChats, loadLibrary, state } from "./state.js";
import { act, button, bytes, confirmDelete, dialog, fail, field, h, icon, iconButton, page, pageHead } from "./ui.js";

function projectForm(project, done) {
  const name = h("input", { type: "text", value: project?.name ?? "", required: true, maxlength: 120 });
  const instructions = h("textarea", { rows: 5, value: project?.instructions ?? "" });
  dialog({ title: t(project ? "edit_project" : "new_project"), action: t("save"), body: h("div", { class: "sect" }, field(t("name"), name), field(t("instructions"), instructions, t("project_instructions_help"))), save: async () => {
    const body = { name: name.value.trim(), instructions: instructions.value };
    const saved = project ? await put(`/api/projects/${project.id}`, body) : await post("/api/projects", body);
    await loadLibrary();
    done(saved);
  } });
}

export async function openProjects(main) {
  await loadLibrary();
  const add = button(t("new_project"), () => projectForm(null, (saved) => { location.hash = `#/project/${saved.id}`; }), "primary", "plus");
  const cards = state.projects.map((project) => h("a", { class: "card", href: `#/project/${project.id}` }, icon("folder"), h("h3", {}, project.name), h("p", {}, project.instructions)));
  main.replaceChildren(...page(pageHead(t("projects"), t("projects_text"), add), cards.length ? h("div", { class: "cards" }, cards) : h("div", { class: "panel empty" }, t("no_projects"))));
}

export async function openProject(main, id) {
  const project = await get(`/api/projects/${id}`);
  await Promise.all([loadChats(), loadLibrary()]);
  const reload = () => openProject(main, id).catch(fail);
  const picker = h("input", { type: "file", multiple: true, hidden: true, onchange: act(async () => {
    const status = main.querySelector("[data-upload]");
    status.hidden = false;
    for (const file of [...picker.files]) await upload(file, id).catch(fail);
    reload();
  }) });
  const files = project.files.map((file) => h("div", { class: "item" }, icon("file"), h("div", { class: "grow" }, h("h3", {}, file.name), h("p", {}, bytes(file.size))), iconButton("trash", t("delete"), () => confirmDelete(t("delete_file", { name: file.name }), async () => { await del(`/api/files/${file.id}`); reload(); }))));
  const chats = state.chats.filter((chat) => chat.project_id === id).map((chat) => h("a", { class: "item", href: `#/chat/${chat.id}`, style: "text-decoration:none;color:inherit" }, h("div", { class: "grow" }, h("h3", {}, chat.title))));
  const search = state.settings.embedding ? null : h("p", { class: "help" }, t("smart_search_hint"), " ", h("a", { href: "#/settings/documents" }, t("open_settings")));
  main.replaceChildren(...page(
    pageHead(project.name, project.instructions, button(t("chat_here"), () => { location.hash = `#/new?project=${id}`; }, "primary", "plus"), iconButton("pen", t("edit"), () => projectForm(project, reload)),
      iconButton("trash", t("delete"), () => confirmDelete(t("delete_project", { name: project.name }), async () => { await del(`/api/projects/${id}`); await loadLibrary(); location.hash = "#/projects"; }))),
    h("section", { class: "sect" }, h("div", { class: "sect-head" }, h("h2", {}, t("files")), h("span", { class: "status", "data-upload": true, hidden: true }, h("span", { class: "spin" }), t("reading_file")), button(t("add_files"), () => picker.click(), "small", "plus")), picker,
      files.length ? h("div", { class: "list" }, files) : h("div", { class: "panel empty" }, t("no_files")), search),
    chats.length > 0 && h("section", { class: "sect" }, h("h2", {}, t("chats")), h("div", { class: "list" }, chats))));
}

function assistantForm(assistant, done) {
  const input = (value, extra = {}) => h("input", { type: "text", value: value ?? "", ...extra });
  const face = input(assistant?.icon, { maxlength: 8, placeholder: "🧭", style: "width:80px" });
  const name = input(assistant?.name, { required: true, maxlength: 80 });
  const description = input(assistant?.description, { maxlength: 300 });
  const instructions = h("textarea", { rows: 7, value: assistant?.instructions ?? "", placeholder: t("assistant_instructions_example") });
  const model = h("select", {}, h("option", { value: "" }, t("any_model")), answerers().map((item) => h("option", { value: item.id }, item.name)));
  model.value = assistant?.model ?? "";
  const mood = h("select", {}, [["", "auto"], ["0.2", "exact"], ["0.7", "balanced"], ["1.1", "creative"]].map(([value, key]) => h("option", { value }, t(`mood.${key}`))));
  mood.value = assistant?.temperature == null ? "" : String(assistant.temperature);
  const starters = h("textarea", { rows: 3, value: (assistant?.starters ?? []).join("\n") });
  dialog({ title: t(assistant ? "edit_assistant" : "new_assistant"), action: t("save"), body: h("div", { class: "sect" }, h("div", { class: "search-row" }, field(t("icon"), face), h("div", { style: "flex:1" }, field(t("name"), name))), field(t("description"), description), field(t("instructions"), instructions, t("assistant_instructions_help")),
    h("div", { class: "search-row" }, h("div", { style: "flex:1" }, field(t("model"), model)), h("div", { style: "flex:1" }, field(t("mood"), mood))), field(t("starters"), starters, t("starters_help"))), save: async () => {
    const body = { name: name.value.trim(), icon: face.value.trim(), description: description.value.trim(), instructions: instructions.value, model: model.value || null, temperature: mood.value ? Number(mood.value) : null, starters: starters.value.split("\n").map((line) => line.trim()).filter(Boolean).slice(0, 6) };
    await (assistant ? put(`/api/assistants/${assistant.id}`, body) : post("/api/assistants", body));
    await loadLibrary();
    done();
  } });
}

const EXAMPLES = ["tutor", "coder", "translator", "editor"];
const example = (name) => ({ name: t(`ex.${name}.name`), icon: t(`ex.${name}.icon`), description: t(`ex.${name}.description`), instructions: t(`ex.${name}.instructions`), starters: [], model: null, temperature: null });

export async function openAssistants(main) {
  await loadLibrary();
  const reload = () => openAssistants(main).catch(fail);
  const cards = state.assistants.map((assistant) => h("article", { class: "card" }, h("span", { class: "emoji" }, assistant.icon || "✦"), h("h3", {}, assistant.name), h("p", {}, assistant.description), h("div", { class: "side" },
    button(t("chat"), () => { location.hash = `#/new?assistant=${assistant.id}`; }, "small primary"), iconButton("pen", t("edit"), () => assistantForm(assistant, reload)),
    iconButton("trash", t("delete"), () => confirmDelete(t("delete_assistant", { name: assistant.name }), async () => { await del(`/api/assistants/${assistant.id}`); reload(); })))));
  const taken = new Set(state.assistants.map((assistant) => assistant.name));
  const examples = EXAMPLES.map(example).filter((item) => !taken.has(item.name)).map((item) => h("article", { class: "card" }, h("span", { class: "emoji" }, item.icon), h("h3", {}, item.name), h("p", {}, item.description),
    h("div", { class: "side" }, button(t("add"), act(async () => { await post("/api/assistants", item); reload(); }), "small", "plus"))));
  main.replaceChildren(...page(pageHead(t("assistants"), t("assistants_text"), button(t("new_assistant"), () => assistantForm(null, reload), "primary", "plus")), cards.length > 0 && h("div", { class: "cards" }, cards),
    examples.length > 0 && h("section", { class: "sect" }, h("h2", {}, t("ready_assistants")), h("div", { class: "cards" }, examples))));
}
