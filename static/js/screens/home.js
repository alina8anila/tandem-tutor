/* Головний екран: урок дня, словник, історія та побажання теми. */

import { errorMessage, lessons } from "../api.js";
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

export function renderHome({ user, onProfile, onOpenLesson, onVocabulary }) {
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
  const profile = el("button", "btn btn--quiet home__profile", t.profile);
  profile.type = "button";
  profile.addEventListener("click", onProfile);
  screen.append(header, profile);

  // --- Урок дня -------------------------------------------------------------

  const lessonCard = el("section", "card lesson-card");
  screen.append(lessonCard, vocabularyLink(user, onVocabulary));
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
        const invite = el("button", "btn btn--primary btn--wide", common.invite);
        invite.type = "button";
        invite.addEventListener("click", onProfile);
        lessonCard.append(el("p", "muted", t.partnerRequired), invite);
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

  const history = el("details", "card lesson-history");
  history.open = true;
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
        if (item.completed_at) {
          const date = el("time", "muted", dateFormat.format(new Date(item.completed_at)));
          date.dateTime = item.completed_at;
          row.append(date);
        }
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

  if (navigator.onLine) {
    loadHistory(1);
  } else {
    historyStatus.textContent = t.historyOffline;
    more.textContent = common.retry;
    more.hidden = false;
  }

  return screen;
}
