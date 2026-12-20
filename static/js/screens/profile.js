import { auth, request } from "../api.js";
import { copyText } from "../clipboard.js";
import { langName, levelLabel } from "../labels.js";
import { localeFor, localizedText, uiCopy } from "../ui-copy.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function accountDeletion(t, onLogout) {
  const details = el("details", "account-delete");
  const form = el("form", "account-delete__form");
  const field = el("label", "field");
  const password = el("input", "field__input");
  password.type = "password";
  password.name = "current-password";
  password.autocomplete = "current-password";
  password.required = true;
  field.append(el("span", "field__label", t.deletePassword), password);
  const actions = el("div", "account-delete__actions");
  const cancel = el("button", "btn btn--quiet", t.deleteCancel);
  cancel.type = "button";
  const submit = el("button", "btn btn--quiet account-delete__confirm", t.deleteConfirm);
  submit.type = "submit";
  const message = el("p", "alert");
  message.setAttribute("role", "alert");
  message.hidden = true;
  actions.append(cancel, submit);
  form.append(el("p", "muted", t.deleteAccountWarning), field, message, actions);
  details.append(el("summary", "", t.deleteAccount), form);

  cancel.addEventListener("click", () => { details.open = false; });
  details.addEventListener("toggle", () => {
    if (details.open) return;
    form.reset();
    message.hidden = true;
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    cancel.disabled = submit.disabled = true;
    password.readOnly = true;
    submit.textContent = t.deletingAccount;
    message.hidden = true;
    try {
      await auth.deleteAccount(password.value);
      onLogout();
    } catch (error) {
      message.textContent = error.data?.code === "account_password_incorrect" ? t.deleteWrongPassword : errorMessage(error);
      message.hidden = false;
    } finally {
      form.reset();
      password.readOnly = cancel.disabled = submit.disabled = false;
      submit.textContent = t.deleteConfirm;
    }
  });
  return details;
}

export function renderProfile({ user, onUpdate, onExit, onLogout, onRecalibrate }) {
  const language = user.native_lang;
  const { home: t, common } = uiCopy(language);
  let current = user;
  const screen = el("section", "screen profile-screen");
  const back = el("button", "btn btn--quiet profile-screen__back", common.home);
  back.type = "button";
  back.addEventListener("click", () => onExit(current));
  const heading = el("header", "profile-screen__heading");
  heading.append(el("h1", "", t.profile), el("p", "muted", user.display_name || user.username));
  screen.append(back, heading);

  const profile = el("section", "card");
  const facts = el("dl", "facts");
  const rows = [
    [t.target, langName(user.target_lang, language)],
    [t.native, langName(user.native_lang, language)],
    [common.level, levelLabel(user.cefr_level)],
    [t.streak, t.days(user.room?.streak_days || 0)],
  ];
  const values = new Map();
  for (const [term, value] of rows) {
    const row = el("div", "facts__row");
    const cell = el("dd", "", value);
    values.set(term, cell);
    row.append(el("dt", "", term), cell);
    facts.append(row);
  }
  profile.append(facts);
  screen.append(profile);

  const partnerCard = el("section", "card profile-screen__partner");
  screen.append(partnerCard);
  function drawPartner(updated) {
    const { partner, room } = updated;
    partnerCard.replaceChildren(el("h2", "", t.partner));
    if (partner) {
      partnerCard.append(
        el("p", "profile-screen__partner-name", partner.display_name || partner.username),
        el("p", "muted", t.partnerLevel(langName(partner.target_lang, language), levelLabel(partner.cefr_level))),
      );
      return;
    }

    partnerCard.append(el("p", "muted", t.waiting));
    if (!room?.invite_code) return;
    const invite = el("div", "invite");
    const code = el("code", "invite__code", room.invite_code);
    const copy = el("button", "btn btn--ghost", common.copy);
    copy.type = "button";
    copy.addEventListener("click", async () => {
      copy.textContent = await copyText(code.textContent) ? common.copied : common.copyFailed;
      setTimeout(() => { copy.textContent = common.copy; }, 1800);
    });
    const rotate = el("button", "btn btn--quiet", t.rotate);
    rotate.type = "button";
    const status = el("p", "muted profile-screen__invite-status");
    status.setAttribute("role", "status");
    rotate.addEventListener("click", async () => {
      rotate.disabled = true;
      status.textContent = "";
      try {
        const updatedRoom = await request("/room/rotate-invite/", { method: "POST" });
        if (!screen.isConnected) return;
        current = { ...current, room: updatedRoom };
        onUpdate(current);
        const visibleCode = partnerCard.querySelector(".invite__code");
        if (visibleCode) visibleCode.textContent = updatedRoom.invite_code;
      } catch {
        status.textContent = t.rotateFailed;
      } finally {
        rotate.disabled = false;
      }
    });
    invite.append(code, copy);
    partnerCard.append(el("p", "muted", t.share), invite, rotate, status);
  }

  drawPartner(user);
  auth.me().then((updated) => {
    if (!screen.isConnected || current !== user) return;
    current = updated;
    onUpdate(current);
    values.get(common.level).textContent = levelLabel(updated.cefr_level);
    values.get(t.streak).textContent = t.days(updated.room?.streak_days || 0);
    if (user.partner || updated.partner || user.room?.invite_code !== updated.room?.invite_code) {
      drawPartner(updated);
    }
  }).catch(() => {});

  // --- Калібрування ---------------------------------------------------------

  const next = el("section", "card card--flat");
  next.append(el("h2", "", t.calibration));
  if (user.is_calibrated) {
    const focus = localizedText(user.starting_focus, language);
    const topic = localizedText(user.recommended_topic, language);
    if (focus) next.append(el("p", "muted", `${common.focus}: ${focus}`));
    if (topic) next.append(el("p", "muted", `${common.topic}: ${topic}`));
    next.append(
      el(
        "p",
        "muted",
        t.progressSaved
      )
    );
    const again = el("button", "btn btn--quiet btn--wide", common.recalibrate);
    again.type = "button";
    again.addEventListener("click", () => onRecalibrate(current));
    next.append(again);
  } else {
    next.append(el("p", "muted", t.calibrationPending));
    const resume = el("button", "btn btn--primary btn--wide", t.continue);
    resume.type = "button";
    resume.addEventListener("click", () => onRecalibrate(current));
    next.append(resume);
  }
  screen.append(next);

  const logoutBtn = el("button", "btn btn--quiet btn--wide", t.logout);
  logoutBtn.type = "button";
  logoutBtn.addEventListener("click", async () => {
    logoutBtn.disabled = true;
    logoutBtn.textContent = t.loggingOut;
    await auth.logout();
    onLogout();
  });
  const account = el("section", "card profile-screen__account");
  account.append(logoutBtn, accountDeletion(t, onLogout));
  screen.append(account);

  return screen;
}
