// Interface texts. Turkish and English live in /static/i18n.
let texts = {};

export async function loadLanguage(chosen) {
  const language = chosen || (navigator.language.toLowerCase().startsWith("tr") ? "tr" : "en");
  const reply = await fetch(`/static/i18n/${language}.json`);
  texts = await reply.json();
  document.documentElement.lang = language;
}

export function t(key, params = {}) {
  const text = texts[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (whole, name) => params[name] ?? whole);
}
export const has = (key) => key in texts;
export const errorText = (code, params) => has(`err.${code}`) ? t(`err.${code}`, params) : t("err.unexpected");
