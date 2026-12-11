/* Результат калібрування: рівень, словник, фокус і рекомендована тема. */

import { copyText } from "../clipboard.js";
import { langName } from "../labels.js";
import { localizedText, uiCopy } from "../ui-copy.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function renderResult({ user, session, onHome, onRecalibrate }) {
  const language = user.native_lang;
  const { result: t, common } = uiCopy(language);
  const result = session?.result || {};
  const level = result.cefr_level || user.cefr_level || "A0.0";
  const words = Array.isArray(result.known_words) ? result.known_words : [];
  const room = user.room || {};

  const screen = document.createElement("section");
  screen.className = "screen result";

  const intro = el("header", "result__intro");
  intro.append(
    el("p", "eyebrow", t.complete),
    el("div", "result__level", level),
    el(
      "p",
      "result__lead",
      t.levelIn(langName(user.target_lang, language))
    )
  );
  screen.append(intro);

  const factsCard = el("section", "card");
  factsCard.append(el("h2", "", t.meaning));
  const facts = el("dl", "facts");
  const rows = [
    [common.level, level],
    [t.known, String(words.length)],
    [common.focus, localizedText(result.starting_focus || user.starting_focus, language)],
    [common.topic, localizedText(result.recommended_topic || user.recommended_topic, language)],
  ];
  for (const [term, value] of rows) {
    if (!value) continue;
    const row = el("div", "facts__row");
    row.append(el("dt", "", term), el("dd", "", value));
    facts.append(row);
  }
  factsCard.append(facts);
  const placementNotes = localizedText(result.placement_notes, language);
  if (placementNotes) {
    factsCard.append(el("p", "result__notes", placementNotes));
  }
  screen.append(factsCard);

  if (Array.isArray(result.probes) && result.probes.length) {
    const details = el("details", "card");
    details.append(el("summary", "", t.checkDetails));
    const list = el("ol", "result__probes");
    for (const probe of result.probes) {
      const direction = probe.direction === "translate_to_native" ? t.reading : t.writing;
      const verdict = probe.correct === null ? t.gradedSkipped : probe.correct ? t.gradedCorrect : t.gradedWrong;
      list.append(el("li", "", `A${probe.band} · ${direction} · ${verdict}`));
    }
    details.append(list);
    screen.append(details);
  }

  if (words.length) {
    const vocab = el("section", "card");
    vocab.append(el("h2", "", t.ownWords));
    const list = el("ul", "word-list");
    for (const word of words) {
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
      el("p", "muted", t.saved)
    );
    screen.append(vocab);
  }

  if (!room.is_full) {
    const inviteCard = el("section", "card card--flat");
    inviteCard.append(
      el("h2", "", common.invite),
      el(
        "p",
        "muted",
        t.invite
      )
    );
    const invite = el("div", "invite");
    invite.append(el("code", "invite__code", room.invite_code || "—"));
    const copyBtn = el("button", "btn btn--ghost", common.copy);
    copyBtn.type = "button";
    copyBtn.addEventListener("click", async () => {
      const ok = await copyText(room.invite_code || "");
      copyBtn.textContent = ok ? common.copied : common.copyFailed;
      setTimeout(() => {
        copyBtn.textContent = common.copy;
      }, 1800);
    });
    invite.append(copyBtn);
    inviteCard.append(invite);
    screen.append(inviteCard);
  }

  const homeBtn = el("button", "btn btn--primary btn--wide", common.home);
  homeBtn.type = "button";
  homeBtn.addEventListener("click", onHome);

  const againBtn = el(
    "button",
    "btn btn--quiet btn--wide",
    common.recalibrate
  );
  againBtn.type = "button";
  againBtn.addEventListener("click", onRecalibrate);

  screen.append(homeBtn, againBtn);

  return screen;
}
