/* Головний екран (заглушка Етапу 1): профіль, кімната, інвайт. */

import { auth, request } from "../api.js";
import { copyText } from "../clipboard.js";
import { langName, levelLabel } from "../labels.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function renderHome({ user, onLogout, onRecalibrate }) {
  const room = user.room || {};
  const partner = user.partner;
  const displayName = user.display_name || user.username;

  const screen = document.createElement("section");
  screen.className = "screen home";

  const header = el("div", "home__intro");
  header.append(
    el("p", "eyebrow", "Привіт"),
    el("h1", "home__name", displayName),
    el("p", "home__lead", `Вчиш ${langName(user.target_lang).toLowerCase()}`)
  );
  screen.append(header);

  // Профіль
  const profile = el("section", "card");
  profile.append(el("h2", "", "Твій профіль"));
  const facts = el("dl", "facts");
  const rows = [
    ["Мова навчання", langName(user.target_lang)],
    ["Рідна мова", langName(user.native_lang)],
    ["Рівень", levelLabel(user.cefr_level)],
    ["Серія", `${room.streak_days || 0} дн.`],
  ];
  for (const [term, value] of rows) {
    const row = el("div", "facts__row");
    row.append(el("dt", "", term), el("dd", "", value));
    facts.append(row);
  }
  profile.append(facts);
  screen.append(profile);

  // Кімната
  const roomCard = el("section", "card");
  roomCard.append(el("h2", "", "Кімната пари"));

  if (room.is_full) {
    const done = el("p", "notice notice--ok");
    done.textContent = partner
      ? `Ви разом із ${partner.display_name || partner.username}. Можна переходити до уроків.`
      : "Кімната повна.";
    roomCard.append(done);
  } else {
    roomCard.append(
      el("p", "muted", "Передай цей код партнеру, щоб він приєднався:")
    );

    const invite = el("div", "invite");
    invite.append(el("code", "invite__code", room.invite_code || "—"));

    const copyBtn = el("button", "btn btn--ghost", "Скопіювати");
    copyBtn.type = "button";
    copyBtn.addEventListener("click", async () => {
      const ok = await copyText(room.invite_code || "");
      copyBtn.textContent = ok ? "Скопійовано ✓" : "Не вдалося";
      setTimeout(() => {
        copyBtn.textContent = "Скопіювати";
      }, 1800);
    });
    invite.append(copyBtn);
    roomCard.append(invite);

    const rotate = el("button", "btn btn--quiet", "Згенерувати новий код");
    rotate.type = "button";
    rotate.addEventListener("click", async () => {
      rotate.disabled = true;
      try {
        const updated = await request("/room/rotate-invite/", { method: "POST" });
        room.invite_code = updated.invite_code;
        const codeEl = invite.querySelector(".invite__code");
        if (codeEl) codeEl.textContent = updated.invite_code;
      } catch {
        rotate.textContent = "Не вдалося оновити код";
      } finally {
        rotate.disabled = false;
      }
    });
    roomCard.append(rotate);
  }
  screen.append(roomCard);

  // Партнер
  const partnerCard = el("section", "card");
  partnerCard.append(el("h2", "", "Партнер"));
  if (partner) {
    partnerCard.append(
      el("p", "", partner.display_name || partner.username),
      el(
        "p",
        "muted",
        `Вчить ${langName(partner.target_lang).toLowerCase()} · рівень ${levelLabel(
          partner.cefr_level
        )}`
      )
    );
  } else {
    partnerCard.append(el("p", "muted", "Ще нікого немає — чекаємо на партнера."));
  }
  screen.append(partnerCard);

  // Наступні кроки
  const next = el("section", "card card--flat");
  next.append(el("h2", "", "Калібрування"));
  if (user.is_calibrated) {
    if (user.starting_focus) {
      next.append(el("p", "muted", `Стартовий фокус: ${user.starting_focus}`));
    }
    if (user.recommended_topic) {
      next.append(el("p", "muted", `Рекомендована тема: ${user.recommended_topic}`));
    }
    next.append(
      el(
        "p",
        "muted",
        "Рівень можна оновити будь-коли — історія уроків і словник збережуться."
      )
    );
    const again = el("button", "btn btn--quiet btn--wide", "Пройти калібрування ще раз");
    again.type = "button";
    again.addEventListener("click", onRecalibrate);
    next.append(again);
  } else {
    next.append(el("p", "muted", "Калібрування ще не завершене."));
    const resume = el("button", "btn btn--primary btn--wide", "Продовжити");
    resume.type = "button";
    resume.addEventListener("click", onRecalibrate);
    next.append(resume);
  }
  screen.append(next);

  const logoutBtn = el("button", "btn btn--quiet btn--wide", "Вийти");
  logoutBtn.type = "button";
  logoutBtn.addEventListener("click", async () => {
    logoutBtn.disabled = true;
    logoutBtn.textContent = "Вихід…";
    await auth.logout();
    onLogout();
  });
  screen.append(logoutBtn);

  return screen;
}
