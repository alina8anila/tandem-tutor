import { uiCopy } from "./ui-copy.js";

export function langName(code, locale) {
  const names = uiCopy(locale).languages;
  return Object.hasOwn(names, code) ? names[code] : "—";
}

export function levelLabel(level) {
  return level || "A0.0";
}
