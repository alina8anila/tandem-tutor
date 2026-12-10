/* Спільні підписи для мов і рівнів. */

export const LANG_NAMES = {
  uk: "Українська",
  ka: "Грузинська",
  en: "English",
};

export function langName(code) {
  return LANG_NAMES[code] || code || "—";
}

export function levelLabel(level) {
  return level || "A0.0";
}
