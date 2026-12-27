// Model output -> safe page content.
import { post } from "./api.js";
import { t } from "./i18n.js";
import { emit } from "./state.js";
import { act, button, copy, h } from "./ui.js";

const { marked, DOMPurify, hljs, markedKatex } = window;
const PREVIEWABLE = new Set(["html", "svg", "xml", "htm"]);
// Styles are only needed by formulas; elsewhere a page could use them to lay an invisible link over the app
DOMPurify.addHook("uponSanitizeAttribute", (node, data) => { if (data.attrName === "style" && (node.closest("a") || !node.closest(".katex"))) data.keepAttr = false; });
marked.use({ gfm: true, breaks: true }, markedKatex({ throwOnError: false }));

/** Models often write LaTeX as \( \) and \[ \]; turn that into $ outside of code. */
function normalizeMath(source) {
  return source.split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/).map((part, index) => index % 2 ? part : part
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, math) => `\n$$\n${math.trim()}\n$$\n`)
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, math) => `$${math.trim()}$`)).join("");
}

function codeBlock(pre) {
  const code = pre.querySelector("code");
  const language = /language-([\w+#-]+)/.exec(code?.className ?? "")?.[1]?.toLowerCase() ?? "";
  const source = (code ?? pre).textContent;
  const inner = h("code", { class: "hljs" });
  if (language && hljs.getLanguage(language)) inner.innerHTML = hljs.highlight(source, { language }).value;
  else inner.textContent = source;
  const showable = PREVIEWABLE.has(language) && /<(svg|html|body|div|canvas|script|main|section|style)/i.test(source);
  const show = act(async () => emit("preview", (await post("/api/preview", { html: source })).url));
  return h("div", { class: "code" }, h("header", {}, h("span", {}, language || t("code")),
    showable && button(t("preview"), show, "small", "play"), button(t("copy"), act(() => copy(source)), "small", "copy")), h("pre", {}, inner));
}

/** Pictures from the web would reveal the reader's address, so they become links. */
function pictureLink(image) {
  const source = image.getAttribute("src") ?? "";
  if (source.startsWith("data:image/")) return image;
  return /^https?:/.test(source) ? h("a", { href: source }, image.alt || source) : h("span", {}, image.alt);
}

export function render(source) {
  const box = document.createElement("template");
  box.innerHTML = DOMPurify.sanitize(marked.parse(normalizeMath(source)), { FORBID_TAGS: ["style", "form", "button", "textarea", "select", "iframe"], FORBID_ATTR: ["id", "name"] });
  const page = box.content;
  page.querySelectorAll("img").forEach((image) => image.replaceWith(pictureLink(image)));
  page.querySelectorAll("a").forEach((link) => {
    link.setAttribute("target", "_blank");
    link.setAttribute("rel", "noopener noreferrer");
    link.setAttribute("title", link.getAttribute("href") ?? "");
  });
  page.querySelectorAll("pre").forEach((pre) => pre.replaceWith(codeBlock(pre)));
  page.querySelectorAll("table").forEach((table) => { const wide = h("div", { class: "wide" }); table.replaceWith(wide); wide.append(table); });
  return page;
}

/** Plain text for the clipboard-to-speech button. */
export function speakable(source) {
  const box = document.createElement("div");
  box.innerHTML = DOMPurify.sanitize(marked.parse(source.replace(/```[\s\S]*?```/g, ` ${t("code")}. `)));
  return box.textContent.replace(/\s+/g, " ").trim();
}
