/* Головний екран: урок дня, профіль, кімната, партнер. */

import { auth, errorMessage, lessons, request } from "../api.js";
import { copyText } from "../clipboard.js";
import { langName, levelLabel } from "../labels.js";
import { lessonCopy } from "../lesson-copy.js";
import { renderTopicRequests } from "./topic-requests.js";
import { vocabularyLink } from "./vocabulary.js";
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

export function renderHome({ user, onLogout, onRecalibrate, onOpenLesson, onVocabulary }) {
  const language = user.native_lang;
  const { home: t, common } = uiCopy(language);
  const locale = localeFor(language);
  const pair = lessonCopy[locale];
  const dateFormat = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  const room = user.room || {};
  const partner = user.partner;
  const displayName = user.display_name || user.username;

  const screen = document.createElement("section");
  screen.className = "screen home";

  const header = el("div", "home__intro");
  header.append(
    el("p", "eyebrow", t.hello),
    el("h1", "home__name", displayName),
    el("p", "home__lead", t.learning(langName(user.target_lang, language)))
  );
  screen.append(header);

  // --- Урок дня -------------------------------------------------------------

  const lessonCard = el("section", "card lesson-card");
  screen.append(lessonCard);
  screen.append(vocabularyLink(user, onVocabulary));
  const topicPanel = partner && navigator.onLine ? renderTopicRequests(language) : null;
  if (topicPanel) screen.append(topicPanel.node);

  let lessonData = null;
  let lessonError = "";
  let generating = false;
  let polling = null;
  let offline = false;
  let loading = true;
  let latestCompleted = null;

  function chooserLabel(chooser) {
    return chooser.is_me ? pair.chooserMe : pair.chooserPartner(chooser.name);
  }

  function clearPolling() {
    if (polling) {
      clearTimeout(polling);
      polling = null;
    }
  }

  function schedulePolling(delay = 3000) {
    clearPolling();
    polling = setTimeout(async () => {
      polling = null;
      if (!screen.isConnected) return;
      if (document.hidden) {
        schedulePolling(delay);
        return;
      }
      try {
        const data = await lessons.current();
        if (!screen.isConnected) return;
        if (!data.offline) topicPanel?.sync(data);
        const previous = lessonData;
        lessonData = data.lesson;
        offline = Boolean(data.offline);
        lessonError = "";
        if (previous && !lessonData && !offline) {
          loadHistory(1);
          auth.me().then(updateProfile).catch(() => {});
        }
      } catch (error) {
        lessonError = errorMessage(error);
      }
      drawLesson();
    }, delay);
  }

  function drawLesson() {
    clearPolling();
    lessonCard.replaceChildren();

    const head = el("div", "lesson-card__head");
    head.append(el("h2", "", t.lesson));
    if (lessonData?.estimated_minutes) {
      head.append(el("span", "badge", `${lessonData.estimated_minutes} ${t.minutes}`));
    }
    lessonCard.append(head);

    if (lessonError) {
      lessonCard.append(el("p", "alert", lessonError));
    }

    if (loading || generating) {
      const busy = el("div", "lesson-card__busy");
      busy.append(el("span", "spinner"), el("p", "muted", t.generating));
      lessonCard.append(busy);
      return;
    }

    if (!lessonData) {
      if (latestCompleted?.theme_chooser) {
        lessonCard.append(el("p", "muted", chooserLabel(latestCompleted.theme_chooser)));
      }
      if (!room.is_full) {
        lessonCard.append(el("p", "muted", t.partnerRequired));
        return;
      }
      lessonCard.append(el("p", "muted", t.dialogue));
      const generate = el("button", "btn btn--primary btn--wide", t.generate);
      generate.type = "button";
      generate.addEventListener("click", generateLesson);
      lessonCard.append(generate);
      if (!offline) schedulePolling(7000);
      return;
    }

    if (lessonData.status === "generating") {
      const busy = el("div", "lesson-card__busy");
      busy.append(el("span", "spinner"), el("p", "muted", t.generating));
      lessonCard.append(busy);
      schedulePolling();
      return;
    }

    if (lessonData.status === "failed" || lessonData.status === "abandoned") {
      lessonCard.append(
        el(
          "p",
          "alert",
          lessonData.status === "abandoned"
            ? t.abandoned
            : t.failed
        )
      );
      const retry = el("button", "btn btn--primary btn--wide", common.retry);
      retry.type = "button";
      retry.addEventListener("click", generateLesson);
      lessonCard.append(retry);
      return;
    }

    const topic = localizedText(lessonData.topic?.native, language) || t.lessonLabel;
    lessonCard.append(el("p", "lesson-card__topic", topic));
    const goal = localizedText(lessonData.goal, language);
    if (goal) {
      lessonCard.append(el("p", "muted", goal));
    }

    const progress = lessonData.progress || { answered: 0, correct: 0, total: 3 };
    const facts = el("p", "lesson-card__progress muted");
    if (lessonData.training_completed) {
      facts.textContent = t.complete;
    } else if (progress.answered > 0) {
      facts.textContent = t.progress(progress.answered, progress.total);
    } else {
      facts.textContent = t.outline(lessonData.vocabulary?.length || 0);
    }
    lessonCard.append(facts);

    if (lessonData.sync_state && lessonData.sync_state !== "training") {
      lessonCard.append(el("p", "muted", pair[lessonData.sync_state]));
      if (lessonData.sync_state === "mission_unlocked" && lessonData.partner?.is_completed) {
        lessonCard.append(el("p", "muted", pair.partnerConfirmed(lessonData.partner.name)));
      }
    } else if (lessonData.partner_ready && lessonData.partner) {
      lessonCard.append(el("p", "muted", pair.partnerReady(lessonData.partner.name)));
    } else if (lessonData.partner) {
      lessonCard.append(
        el(
          "p",
          "muted",
          t.partnerProgress(lessonData.partner.name, lessonData.partner.training_completed)
        )
      );
    }
    if (lessonData.theme_chooser) {
      lessonCard.append(el("p", "muted", chooserLabel(lessonData.theme_chooser)));
    }

    const open = el(
      "button",
      "btn btn--primary btn--wide",
      lessonData.training_completed || lessonData.me_ready || lessonData.status === "completed"
        ? t.summary : progress.answered > 0 ? t.resume : t.start
    );
    open.type = "button";
    open.addEventListener("click", () => onOpenLesson(lessonData.id));
    lessonCard.append(open);
    if (offline) lessonCard.append(el("p", "muted offline-lesson", t.offline));
    else schedulePolling(lessonData.poll_after_ms || 7000);
  }

  async function generateLesson() {
    if (generating) return;
    generating = true;
    lessonError = "";
    drawLesson();
    try {
      const data = await lessons.generate();
      lessonData = data;
      generating = false;
      if (!screen.isConnected) return;
      if (["generating", "ready", "active"].includes(data.status)) {
        onOpenLesson(data.id);
        return;
      }
      drawLesson();
    } catch (error) {
      generating = false;
      lessonError = errorMessage(error);
      drawLesson();
    }
  }

  async function loadLesson() {
    try {
      const data = await lessons.current();
      if (!data.offline) topicPanel?.sync(data);
      lessonData = data.lesson;
      offline = Boolean(data.offline);
      lessonError = "";
    } catch (error) {
      lessonError = errorMessage(error);
    }
    loading = false;
    drawLesson();
  }

  drawLesson();
  loadLesson();

  // --- Профіль --------------------------------------------------------------

  const profile = el("section", "card");
  profile.append(el("h2", "", t.profile));
  const facts = el("dl", "facts");
  const rows = [
    [t.target, langName(user.target_lang, language)],
    [t.native, langName(user.native_lang, language)],
    [common.level, levelLabel(user.cefr_level)],
    [t.streak, t.days(room.streak_days || 0)],
  ];
  const values = new Map();
  for (const [term, value] of rows) {
    const row = el("div", "facts__row");
    const cell = el("dd", "", value);
    values.set(term, cell);
    row.append(el("dt", "", term), cell);
    facts.append(row);
  }
  profile.append(facts, accountDeletion(t, onLogout));
  screen.append(profile);

  function updateProfile(profile) {
    if (!screen.isConnected) return;
    values.get(common.level).textContent = levelLabel(profile.cefr_level);
    values.get(t.streak).textContent = t.days(profile.room?.streak_days || 0);
  }

  const history = el("details", "card lesson-history");
  history.append(el("summary", "", pair.history));
  const historyList = el("ul", "word-list lesson-history__list");
  const historyStatus = el("p", "muted");
  historyStatus.setAttribute("role", "status");
  const more = el("button", "btn btn--ghost btn--wide", pair.moreHistory);
  more.type = "button";
  more.hidden = true;
  let nextPage = 1;
  let loadingHistory = false;
  history.append(historyList, historyStatus, more);
  more.addEventListener("click", () => loadHistory(nextPage));
  screen.append(history);

  async function loadHistory(page) {
    if (loadingHistory) return;
    loadingHistory = true;
    more.disabled = true;
    historyStatus.textContent = pair.loadingHistory;
    try {
      const data = await lessons.history(page);
      if (!screen.isConnected) return;
      if (page === 1) {
        latestCompleted = data.results[0] || null;
        historyList.replaceChildren();
        if (!lessonData && latestCompleted) drawLesson();
      }
      for (const item of data.results) {
        const row = el("li", "word-list__item");
        const label = localizedText(item.topic?.native, language) || t.lessonLabel;
        const button = el("button", "btn btn--quiet", label);
        button.type = "button";
        button.addEventListener("click", () => onOpenLesson(item.id));
        row.append(button);
        if (item.completed_at) row.append(el("span", "muted", dateFormat.format(new Date(item.completed_at))));
        if (item.level_after && item.level_after !== item.level_before) {
          row.append(el("span", "muted", pair.levelChange(levelLabel(item.level_before), levelLabel(item.level_after))));
        }
        historyList.append(row);
      }
      historyStatus.textContent = historyList.childElementCount ? "" : pair.noHistory;
      nextPage = page + 1;
      more.hidden = !data.next;
      more.textContent = pair.moreHistory;
    } catch (error) {
      if (!screen.isConnected) return;
      historyStatus.textContent = errorMessage(error);
      nextPage = page;
      more.hidden = false;
      more.textContent = common.retry;
    } finally {
      loadingHistory = false;
      more.disabled = false;
    }
  }

  history.addEventListener("toggle", () => {
    if (history.open && nextPage === 1) loadHistory(1);
  });
  if (partner && navigator.onLine) {
    loadHistory(1);
    auth.me().then(updateProfile).catch(() => {});
  }

  // --- Кімната --------------------------------------------------------------

  const roomCard = el("section", "card");
  roomCard.append(el("h2", "", t.room));

  if (room.is_full) {
    const done = el("p", "notice notice--ok");
    done.textContent = partner
      ? t.together(partner.display_name || partner.username)
      : t.roomFull;
    roomCard.append(done);
  } else {
    roomCard.append(
      el("p", "muted", t.share)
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
    roomCard.append(invite);

    const rotate = el("button", "btn btn--quiet", t.rotate);
    rotate.type = "button";
    rotate.addEventListener("click", async () => {
      rotate.disabled = true;
      try {
        const updated = await request("/room/rotate-invite/", { method: "POST" });
        room.invite_code = updated.invite_code;
        const codeEl = invite.querySelector(".invite__code");
        if (codeEl) codeEl.textContent = updated.invite_code;
      } catch {
        rotate.textContent = t.rotateFailed;
      } finally {
        rotate.disabled = false;
      }
    });
    roomCard.append(rotate);
  }
  screen.append(roomCard);

  // --- Партнер --------------------------------------------------------------

  const partnerCard = el("section", "card");
  partnerCard.append(el("h2", "", t.partner));
  if (partner) {
    partnerCard.append(
      el("p", "", partner.display_name || partner.username),
      el(
        "p",
        "muted",
        t.partnerLevel(langName(partner.target_lang, language), levelLabel(partner.cefr_level))
      )
    );
  } else {
    partnerCard.append(el("p", "muted", t.waiting));
  }
  screen.append(partnerCard);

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
    again.addEventListener("click", onRecalibrate);
    next.append(again);
  } else {
    next.append(el("p", "muted", t.calibrationPending));
    const resume = el("button", "btn btn--primary btn--wide", t.continue);
    resume.type = "button";
    resume.addEventListener("click", onRecalibrate);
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
  screen.append(logoutBtn);

  return screen;
}
