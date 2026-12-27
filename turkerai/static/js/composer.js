// The box where the user writes: text, files, and the Think and Web switches.
import { del, upload } from "./api.js";
import { t } from "./i18n.js";
import { fileChip } from "./message.js";
import { state } from "./state.js";
import { fail, h, icon, iconButton } from "./ui.js";

const remembered = { think: localStorage.think === "1", web: localStorage.web === "1" };

export class Composer {
  constructor({ onsend, onstop }) {
    this.onsend = onsend;
    this.onstop = onstop;
    this.files = [];
    this.busy = false;
    this.input = h("textarea", { rows: 1, placeholder: t("ask"), "aria-label": t("ask"), oninput: () => this.resize(), onkeydown: (event) => this.key(event), onpaste: (event) => this.paste(event) });
    this.fileRow = h("div", { class: "files" });
    this.picker = h("input", { type: "file", multiple: true, hidden: true, onchange: () => { this.add(this.picker.files); this.picker.value = ""; } });
    this.sendButton = h("button", { type: "button", class: "send", onclick: () => this.busy ? this.onstop() : this.submit() });
    this.box = h("div", { class: "composer" }, this.fileRow, this.input, h("div", { class: "tools-row" },
      iconButton("clip", t("attach"), () => this.picker.click()), this.switch("think", "bulb"), this.switch("web", "globe"), this.sendButton), this.picker);
    this.node = h("div", { class: "composer-wrap" }, this.box, h("div", { class: "under" }, t("under")));
    this.setBusy(false);
  }

  switch(name, iconName) {
    const node = h("button", { type: "button", class: "toggle", title: t(`${name}_help`), "aria-pressed": String(remembered[name]) }, icon(iconName), h("span", {}, t(name)));
    node.addEventListener("click", () => {
      remembered[name] = !remembered[name];
      localStorage[name] = remembered[name] ? "1" : "0";
      node.setAttribute("aria-pressed", String(remembered[name]));
    });
    node.hidden = name === "web" && state.settings.offline;
    return node;
  }

  resize() {
    this.input.style.height = "auto";
    this.input.style.height = `${this.input.scrollHeight}px`;
    this.input.style.overflowY = this.input.scrollHeight > innerHeight * 0.34 ? "auto" : "hidden";
  }

  key(event) {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    if (!this.busy) this.submit();
  }

  paste(event) {
    if (!event.clipboardData.files.length) return;
    event.preventDefault();
    this.add(event.clipboardData.files);
  }

  add(list) {
    for (const file of list) {
      const entry = { name: file.name || "image.png", size: file.size, kind: "" };
      this.files = [...this.files, entry];
      upload(file).then((saved) => Object.assign(entry, saved), (error) => { this.files = this.files.filter((item) => item !== entry); fail(error); }).finally(() => this.drawFiles());
    }
    this.drawFiles();
  }

  drawFiles() {
    this.fileRow.replaceChildren(...this.files.map((file) => fileChip(file, () => this.removeFile(file))));
    this.sendButton.disabled = !this.busy && this.files.some((file) => !file.id);
  }

  removeFile(file) {
    this.files = this.files.filter((item) => item !== file);
    this.drawFiles();
    if (file.id) del(`/api/files/${file.id}`).catch(fail);
  }

  setBusy(busy) {
    this.busy = busy;
    this.sendButton.replaceChildren(icon(busy ? "stop" : "up"));
    this.sendButton.title = t(busy ? "stop" : "send");
    this.sendButton.setAttribute("aria-label", t(busy ? "stop" : "send"));
    this.drawFiles();
  }

  options() { return { think: remembered.think, web: remembered.web && !state.settings.offline }; }

  async submit(text = this.input.value) {
    if ((!text.trim() && !this.files.length) || this.files.some((file) => !file.id)) return;
    const { files } = this;
    this.input.value = "";
    this.files = [];
    this.drawFiles();
    this.resize();
    try {
      await this.onsend(text.trim(), files.map((file) => file.id));
    } catch (error) { // give the text back so that nothing is lost
      this.input.value = text;
      this.files = files;
      this.drawFiles();
      this.resize();
      fail(error);
    }
  }
}
