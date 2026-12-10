import { localeFor, uiCopy } from "./ui-copy.js";

try {
  const profile = JSON.parse(localStorage.getItem("tandem.offline-profile"));
  const language = localeFor(profile?.native_lang);
  const [title, message] = uiCopy(language).offline;
  document.documentElement.lang = language;
  document.title = `${title} · Tandem Tutor`;
  document.querySelector("h1").textContent = title;
  document.querySelector("main p").textContent = message;
} catch {
  // The static English copy remains available when storage is disabled.
}
