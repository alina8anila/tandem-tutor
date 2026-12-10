/* Результат калібрування: рівень, словник, фокус і рекомендована тема. */

import { copyText } from "../clipboard.js";
import { langName } from "../labels.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function renderResult({ user, session, onHome, onRecalibrate }) {
  const result = session?.result || {};
  const level = result.cefr_level || user.cefr_level || "A0.0";
  const words = Array.isArray(result.known_words) ? result.known_words : [];
  const room = user.room || {};

  const screen = document.createElement("section");
  screen.className = "screen result";

  const intro = el("header", "result__intro");
  intro.append(
    el("p", "eyebrow", "Калібрування завершено"),
    el("div", "result__level", level),
    el(
      "p",
      "result__lead",
      `Твій стартовий рівень у ${langName(user.target_lang).toLowerCase()}.`
    )
  );
  screen.append(intro);

  const factsCard = el("section", "card");
  factsCard.append(el("h2", "", "Що це означає"));
  const facts = el("dl", "facts");
  const rows = [
    ["Рівень", level],
    ["Слів уже знаю", String(words.length)],
    ["Стартовий фокус", result.starting_focus || user.starting_focus || "—"],
    ["Рекомендована тема", result.recommended_topic || user.recommended_topic || "—"],
  ];
  for (const [term, value] of rows) {
    const row = el("div", "facts__row");
    row.append(el("dt", "", term), el("dd", "", value));
    facts.append(row);
  }
  factsCard.append(facts);
  if (result.placement_notes) {
    factsCard.append(el("p", "result__notes", result.placement_notes));
  }
  screen.append(factsCard);

  if (words.length) {
    const vocab = el("section", "card");
    vocab.append(el("h2", "", "Слова з твоєї відповіді"));
    const list = el("ul", "word-list");
    for (const word of words.slice(0, 12)) {
      const item = el("li", "word-list__item");
      item.append(el("span", "word-list__target", word.word_target));
      if (word.word_native) {
        item.append(el("span", "word-list__native", word.word_native));
      }
      if (word.transliteration) {
        item.append(el("span", "word-list__translit", word.transliteration));
      }
      list.append(item);
    }
    vocab.append(list);
    vocab.append(
      el("p", "muted", "Словник уже збережено — повторимо ці слова в уроках.")
    );
    screen.append(vocab);
  }

  if (!room.is_full) {
    const inviteCard = el("section", "card card--flat");
    inviteCard.append(
      el("h2", "", "Запроси партнера"),
      el(
        "p",
        "muted",
        "Калібрування можна пройти соло. Для спільних уроків і місій потрібен партнер."
      )
    );
    const invite = el("div", "invite");
    invite.append(el("code", "invite__code", room.invite_code || "—"));
    const copyBtn = el("button", "btn btn--ghost", "Скопіювати код");
    copyBtn.type = "button";
    copyBtn.addEventListener("click", async () => {
      const ok = await copyText(room.invite_code || "");
      copyBtn.textContent = ok ? "Скопійовано ✓" : "Не вдалося";
      setTimeout(() => {
        copyBtn.textContent = "Скопіювати код";
      }, 1800);
    });
    invite.append(copyBtn);
    inviteCard.append(invite);
    screen.append(inviteCard);
  }

  const homeBtn = el("button", "btn btn--primary btn--wide", "На головну");
  homeBtn.type = "button";
  homeBtn.addEventListener("click", onHome);

  const againBtn = el(
    "button",
    "btn btn--quiet btn--wide",
    "Пройти калібрування ще раз"
  );
  againBtn.type = "button";
  againBtn.addEventListener("click", onRecalibrate);

  screen.append(homeBtn, againBtn);

  return screen;
}
