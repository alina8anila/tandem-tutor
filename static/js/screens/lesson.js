/* Урок, підсумок вправ і спільна місія. */

import { errorMessage, lessons } from "../api.js";
import { levelLabel } from "../labels.js";
import { copyText } from "../clipboard.js";
import { lessonCopy } from "../lesson-copy.js";
import { localeFor, localizedText } from "../ui-copy.js";
import { renderLessonHelp } from "./lesson-help.js";
import { renderTopicRequests } from "./topic-requests.js";

const STAGES = ["grammar", "vocabulary", "exerciseLabel", "summaryLabel"];

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function draftKey(lessonId, drillId, practiceRound) {
  const key = `tandem.lesson.${lessonId}.${drillId}`;
  return practiceRound > 1 ? `${key}.${practiceRound}` : key;
}

export function renderLesson({ lessonId, nativeLang, targetLang, onExit }) {
  const locale = localeFor(nativeLang);
  const t = lessonCopy[locale];
  const screen = document.createElement("section");
  screen.className = "screen lesson";

  let lesson = null;
  let stage = 0;
  let busy = false;
  let error = "";
  let lastVerdict = null;
  let lastAnswer = "";
  let currentDrillId = null;
  let pollTimer = null;
  let offline = false;
  let replaying = false;
  let replayError = false;
  let syncing = false;
  let syncError = "";
  let topicPanel = null;
  const help = renderLessonHelp({
    locale,
    targetLang,
    getContext: () => ({
      lesson,
      exercise: stage === 2 ? drills().find(({ id }) => id === currentDrillId)?.prompt : "",
    }),
  });

  function clearPoll() {
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  function showFatal(message, retry) {
    clearPoll();
    const card = el("section", "card");
    card.append(el("h2", "", t.error), el("p", "alert", message));
    if (retry) {
      const button = el("button", "btn btn--primary btn--wide", t.retry);
      button.type = "button";
      button.addEventListener("click", retry);
      card.append(button);
    }
    const home = el("button", "btn btn--quiet btn--wide", t.home);
    home.type = "button";
    home.addEventListener("click", onExit);
    card.append(home);
    screen.replaceChildren(card);
    window.scrollTo(0, 0);
  }

  function drills() {
    return lesson?.drills || [];
  }

  function nextDrill() {
    return drills().find((drill) => !lesson.attempts?.[drill.id]) || null;
  }

  function practiceRound() {
    return lesson.practice_round || 1;
  }

  function progressBar() {
    const wrap = el("nav", "steps");
    wrap.setAttribute("aria-label", t.progress);
    STAGES.forEach((name, index) => {
      const button = el("button", "steps__button", t[name]);
      button.type = "button";
      button.disabled = busy || replaying || syncing || (index === 3 && !lesson.training_completed && !lesson.me_ready);
      if (index === stage) button.setAttribute("aria-current", "step");
      button.addEventListener("click", () => {
        stage = index;
        draw();
        screen.querySelector('[aria-current="step"]')?.focus({ preventScroll: true });
      });
      wrap.append(button);
    });
    return wrap;
  }

  function header() {
    const head = el("header", "lesson__head");
    const title = el("h1", "lesson__title", localizedText(lesson.topic?.native, locale) || t.lesson);
    head.append(
      el(
        "p",
        "eyebrow",
        [t.lesson, lesson.estimated_minutes && `${lesson.estimated_minutes} ${t.minutes}`].filter(Boolean).join(" · ")
      ),
      title,
      el(
        "p",
        "lesson__meta",
        [
          levelLabel(lesson.level_before),
          practiceRound() > 1 ? t.round(practiceRound()) : "",
          lesson.partner && t.withPartner(lesson.partner.name),
        ]
          .filter(Boolean)
          .join(" · ")
      )
    );
    if (lesson.topic?.target) {
      const topic = el("p", "muted", lesson.topic.target);
      topic.lang = targetLang;
      head.append(topic);
    }
    const goal = localizedText(lesson.goal, locale);
    if (stage === 0 && goal) head.append(el("p", "muted", goal));
    if (stage < 3) {
      const status = el("p", "notice notice--calm lesson__partner-status");
      status.setAttribute("role", "status");
      setPartnerStatus(status);
      head.append(status);
    }
    return head;
  }

  function setPartnerStatus(status) {
    const waitingForMe = Boolean(lesson.partner_ready && lesson.partner && !lesson.me_ready);
    const message = waitingForMe ? t.partnerReadyDuringPractice(lesson.partner.name) : "";
    if (status.textContent !== message) status.textContent = message;
    status.hidden = !waitingForMe;
  }

  // --- Граматика ------------------------------------------------------------

  function drawGrammar() {
    const grammar = lesson.grammar || {};
    const card = el("section", "card grammar");
    card.append(
      el("p", "eyebrow", t.grammar),
      el("h2", "grammar__title", grammar.title || t.model),
      el("p", "grammar__text", grammar.explanation || "")
    );

    const rules = grammar.ideas || [];
    if (rules.length) {
      const list = el("ul", "mistakes__list");
      for (const rule of rules) list.append(el("li", "", rule));
      card.append(el("h3", "mistakes__title", t.rules), list);
    }

    const examples = grammar.examples || [];
    if (examples.length) {
      const list = el("ul", "examples");
      for (const example of examples) {
        const item = el("li", "example");
        const target = el("p", "example__target", example.target || "");
        target.lang = targetLang;
        item.append(target);
        if (example.native) {
          item.append(el("p", "example__native", example.native));
        }
        if (example.transliteration) {
          item.append(el("p", "example__translit", example.transliteration));
        }
        if (example.note) item.append(el("p", "example__note", example.note));
        list.append(item);
      }
      card.append(list);
    }

    const mistakes = grammar.common_mistakes || [];
    if (mistakes.length) {
      const block = el("div", "mistakes");
      block.append(el("p", "mistakes__title", t.mistakes));
      const list = el("ul", "mistakes__list");
      for (const mistake of mistakes) {
        list.append(el("li", "", mistake));
      }
      block.append(list);
      card.append(block);
    }

    const next = el("button", "btn btn--primary btn--wide", t.words);
    next.type = "button";
    next.addEventListener("click", () => {
      stage = 1;
      draw();
    });
    card.append(next);
    return card;
  }

  // --- Картки слів ----------------------------------------------------------

  function drawWords() {
    const card = el("section", "card");
    card.append(
      el("p", "eyebrow", t.vocabulary),
      el("h2", "", `${t.newWords} · ${lesson.vocabulary?.length || 0}`),
      el("p", "muted", t.tapCard)
    );

    const grid = el("div", "word-cards");
    for (const word of lesson.vocabulary || []) {
      const button = el("button", "word-card");
      button.type = "button";
      button.setAttribute("aria-pressed", "false");

      const target = el("span", "word-card__target", word.target || "");
      target.lang = targetLang;
      const hint = el("span", "word-card__hint", t.tapReveal);
      const reveal = el("span", "word-card__reveal");
      reveal.hidden = true;

      if (word.native) {
        reveal.append(el("span", "word-card__native", word.native));
      }
      if (word.transliteration) {
        reveal.append(el("span", "word-card__translit", word.transliteration));
      }
      if (word.example_target) {
        reveal.append(el("span", "word-card__example", word.example_target));
      }
      if (word.example_transliteration) {
        reveal.append(el("span", "word-card__translit", word.example_transliteration));
      }
      if (word.example_native) {
        reveal.append(el("span", "word-card__example muted", word.example_native));
      }

      button.append(target, hint, reveal);
      button.addEventListener("click", () => {
        const flipped = button.classList.toggle("is-flipped");
        button.setAttribute("aria-pressed", flipped ? "true" : "false");
        reveal.hidden = !flipped;
        hint.textContent = flipped ? t.translation : t.tapReveal;
      });
      grid.append(button);
    }
    card.append(grid);

    const next = el("button", "btn btn--primary btn--wide", t.drills);
    next.type = "button";
    next.addEventListener("click", () => {
      stage = lastVerdict || nextDrill() ? 2 : 3;
      draw();
    });
    card.append(next);
    return card;
  }

  // --- Вправи ---------------------------------------------------------------

  function readDraft(id) {
    try {
      return localStorage.getItem(draftKey(lesson.id, id, practiceRound())) || "";
    } catch {
      return "";
    }
  }

  function saveDraft(id, value) {
    try {
      if (value) localStorage.setItem(draftKey(lesson.id, id, practiceRound()), value);
      else localStorage.removeItem(draftKey(lesson.id, id, practiceRound()));
    } catch {
      // приватний режим — просто не зберігаємо
    }
  }

  async function submitAnswer(drillId, input) {
    const answer = input.value.trim();
    if (!answer || busy || replaying || offline || (lesson.status === "completed" && practiceRound() === 1)
        || lastVerdict?.is_correct) return;
    busy = true;
    error = "";
    input.disabled = true;
    for (const step of screen.querySelectorAll(".steps__button")) step.disabled = true;
    const button = screen.querySelector("[data-submit]");
    if (button) {
      button.disabled = true;
      button.textContent = t.checking;
    }

    try {
      const result = await lessons.answer(lesson.id, drillId, answer, practiceRound());
      busy = false;
      lastAnswer = answer;
      lastVerdict = result;
      currentDrillId = drillId;
      lesson.attempts = result.attempts || lesson.attempts;
      lesson.progress = result.progress || lesson.progress;
      lesson.training_completed = Boolean(result.training_completed);
      saveDraft(drillId, "");
      draw();
    } catch (requestError) {
      busy = false;
      if (requestError.data?.code === "practice_round_changed") {
        lastVerdict = null;
        currentDrillId = null;
        lastAnswer = "";
        stage = 0;
        await load();
        return;
      }
      error = errorMessage(requestError);
      draw();
    }
  }

  function feedbackBlock(verdict) {
    let text = verdict.feedback || (verdict.is_correct ? t.correct : t.wrong);
    if (verdict.points === 0.5) text += `\n${t.partialCredit}`;
    if (!verdict.is_correct && verdict.corrected_version) {
      text += `\n${t.correction}: ${verdict.corrected_version}`;
    }
    const node = el(
      "p",
      verdict.is_correct ? "notice notice--ok" : "alert drill__feedback",
      text
    );
    node.setAttribute("aria-live", "polite");
    return node;
  }

  function drawDrills() {
    let drill = null;
    if (lastVerdict && currentDrillId) {
      drill = drills().find((item) => item.id === currentDrillId) || null;
    }
    if (!drill) {
      drill = nextDrill();
      currentDrillId = drill ? drill.id : null;
    }
    if (!drill) {
      return drawSummary();
    }

    const order = drills().map((item) => item.id);
    const position = order.indexOf(drill.id) + 1;
    const card = el("section", "card drill");
    card.append(
      el("p", "eyebrow", t.exercise(position, order.length)),
      el("p", "drill__type muted", t[drill.type] || t.exerciseLabel),
      el("p", "drill__prompt", drill.prompt || "")
    );
    if (drill.transliteration) card.append(el("p", "example__translit", drill.transliteration));
    if (drill.hint) {
      const hint = el("details", "drill__hint");
      hint.append(el("summary", "", t.hint), el("p", "", drill.hint));
      card.append(hint);
    }

    if (error) {
      card.append(el("p", "alert", error));
    }

    const label = el("label", "field");
    label.append(el("span", "field__label", t.answer));

    const value = readDraft(drill.id) || (lastVerdict ? lastAnswer : "");
    let input;
    if (drill.type === "fill_gap") {
      input = el("input", "field__input");
      input.type = "text";
      input.autocomplete = "off";
    } else {
      input = el("textarea", "field__input");
      input.rows = 2;
      input.autocomplete = "off";
    }
    const readOnly = offline || (lesson.status === "completed" && practiceRound() === 1);
    input.readOnly = Boolean(lastVerdict?.is_correct) || readOnly;
    input.name = `drill-${drill.id}`;
    input.maxLength = 500;
    input.value = value;
    input.placeholder = t.answer;
    input.addEventListener("input", () => saveDraft(drill.id, input.value));
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (input.tagName === "INPUT" || event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        submitAnswer(drill.id, input);
      }
    });
    label.append(input);
    card.append(label, el("p", "muted", t.spellingRule));

    if (lastVerdict) {
      card.append(feedbackBlock(lastVerdict));
      if (lastVerdict.explanation) {
        const explanation = el("div", "drill__explanation");
        explanation.append(el("h3", "mistakes__title", t.explanation), el("p", "", lastVerdict.explanation));
        card.append(explanation);
      }
    }

    const actions = el("div", "drill__actions");
    if (lastVerdict) {
      const next = el(
        "button", "btn btn--primary btn--wide",
        nextDrill() ? t.next : t.summary
      );
      next.type = "button";
      next.addEventListener("click", () => {
        lastVerdict = null;
        lastAnswer = "";
        currentDrillId = null;
        error = "";
        saveDraft(drill.id, "");
        stage = nextDrill() ? 2 : 3;
        draw();
      });
      actions.append(next);
    }
    if (!lastVerdict?.is_correct && !readOnly) {
      const submit = el(
        "button",
        `btn btn--${lastVerdict ? "quiet" : "primary"} btn--wide`,
        lastVerdict ? t.retryAnswer : t.check
      );
      submit.type = "button";
      submit.setAttribute("data-submit", "1");
      submit.addEventListener("click", () => submitAnswer(drill.id, input));
      actions.append(submit);
    }
    card.append(actions);
    return card;
  }

  // --- Підсумок -------------------------------------------------------------

  function drawChatLine(line, tag, status) {
    const item = el(tag, "chat-practice__line");
    const target = el("p", "example__target", line.target);
    target.lang = targetLang;
    item.append(target, el("p", "muted", line.native));

    if (line.transliteration) {
      item.append(el("p", "example__translit", line.transliteration));
    }
    const copy = el("button", "btn btn--ghost", t.copyLine);
    copy.type = "button";
    copy.addEventListener("click", async () => {
      const ok = await copyText(line.target);
      status.textContent = ok ? t.copiedLine : t.copyLineError;
    });
    item.append(copy);
    return item;
  }

  function drawChatPractice(chat) {
    const section = el("section", "chat-practice");
    const status = el("p", "muted chat-practice__status");
    status.setAttribute("role", "status");
    section.append(el("h3", "", t.chat), el("p", "muted", t.chatLead));
    const turns = el("ol", "chat-practice__turns");
    for (const line of chat.turns) turns.append(drawChatLine(line, "li", status));
    section.append(turns);

    if (chat.extension) {
      section.append(
        el("h4", "", t.chatExtension),
        drawChatLine(chat.extension, "div", status)
      );
    }
    section.append(status);
    return section;
  }

  async function pairAction(action) {
    if (syncing || replaying) return;
    syncing = true;
    syncError = "";
    draw();
    try {
      const data = await action(lesson.id);
      lesson = data.lesson;
      stage = 3;
    } catch (error) {
      syncError = errorMessage(error);
    } finally {
      syncing = false;
      if (screen.isConnected) draw();
    }
  }

  async function remind(status) {
    const text = `${t.reminder}\n${window.location.href}`;
    if (navigator.share) {
      try {
        await navigator.share({ text });
        return;
      } catch (error) {
        if (error.name === "AbortError") return;
      }
    }
    status.textContent = await copyText(text) ? t.copiedLine : t.copyLineError;
  }

  function drawMission() {
    const mission = lesson.live_mission;
    const state = lesson.sync_state || "training";
    const section = el("section", "chat-practice mission");
    const status = el("p", "muted chat-practice__status");
    status.setAttribute("role", "status");
    section.append(el("h3", "", state === "completed" ? t.completed : t.mission));
    if (state !== "completed") {
      const message = state === "training" && lesson.partner_ready
        ? t.partnerReady(lesson.partner.name) : t[state] || t.readyFirst;
      section.append(el("p", "muted", message));
      if (state === "mission_unlocked" && lesson.partner?.is_completed) {
        section.append(el("p", "muted", t.partnerConfirmed(lesson.partner.name)));
      }
    }
    if (lesson.theme_chooser) {
      const chooser = lesson.theme_chooser;
      section.append(el("p", "muted", chooser.is_me ? t.chooserMe : t.chooserPartner(chooser.name)));
    }
    if (state === "completed" && lesson.level_after && lesson.level_after !== lesson.level_before) {
      section.append(el("p", "", t.levelChange(levelLabel(lesson.level_before), levelLabel(lesson.level_after))));
    }
    if (mission?.available) {
      if (state === "mission_unlocked") section.append(el("p", "", t.missionLead));
      const scenario = localizedText(mission.scenario, locale);
      const hint = localizedText(mission.hint, locale);
      if (scenario) section.append(el("p", "", scenario));
      if (mission.text_target) {
        const original = mission.text_target.replace(/^(?:Напиши партнеру|დაწერე პარტნიორს):\s*«(.*)»$/, "$1");
        const translation = mission.text_native.replace(/^(?:Напиши партнеру|დაწერე პარტნიორს):\s*«(.*)»$/, "$1");
        section.append(drawChatLine({ target: original, native: translation }, "div", status));
      }
      if (hint) section.append(el("p", "muted", hint));
    }
    if (!offline && (state === "training" || state === "mission_unlocked")) {
      const action = state === "training" ? lessons.ready : lessons.confirmMission;
      const label = state === "training" ? t.ready : t.confirmMission;
      const button = el("button", "btn btn--primary btn--wide", syncing ? t.saving : label);
      button.type = "button";
      button.disabled = syncing || replaying;
      button.addEventListener("click", () => pairAction(action));
      section.append(button);
    }
    if (state === "waiting_partner_confirm" || state === "waiting_partner_ready") {
      const button = el("button", "btn btn--ghost btn--wide", t.remind);
      button.type = "button";
      button.addEventListener("click", () => remind(status));
      section.append(button);
    }
    if (syncError) section.append(el("p", "alert", syncError));
    section.append(status);
    return section;
  }

  function drawSummary() {
    const progress = lesson.progress || { answered: 0, correct: 0, total: 3 };
    const total = progress.total || drills().length || 3;
    const correct = progress.first_correct || 0;

    const card = el("section", "card summary");
    card.append(
      el("p", "eyebrow", t.summaryLabel),
      el("h2", "summary__title", t.done),
      el(
        "p",
        "summary__score",
        t.score(correct, total)
      ),
      el("p", "summary__points", t.points(new Intl.NumberFormat(locale).format(progress.first_points ?? correct), total))
    );

    if (lesson.training_completed || lesson.me_ready || lesson.status === "completed") card.append(drawMission());
    if (lesson.me_ready && lesson.status !== "completed" && !offline) {
      topicPanel ??= renderTopicRequests(nativeLang);
      card.append(topicPanel.node);
    }

    if (lesson.vocabulary?.length) {
      card.append(
        el(
          "p",
          "muted",
          `${t.savedWords}: ${lesson.vocabulary
            .map((word) => word.target)
            .join(", ")}.`
        )
      );
    }

    const chat = lesson.chat_practice;
    const review = drills().filter((drill) => lesson.attempts?.[drill.id]?.first_correct === false);
    if (review.length) {
      card.append(el("p", "muted", `${t.practice}: ${review.map((drill) => (t[drill.type] || "").toLowerCase()).join(", ")}.`));
    } else if (!chat?.turns?.length) {
      card.append(el("p", "muted", t.practiceWords));
    }
    if (chat?.turns?.length) card.append(drawChatPractice(chat));

    if (!offline && lesson.training_completed) {
      const replay = el("button", "btn btn--ghost btn--wide", replaying ? t.replaying : t.replay);
      replay.type = "button";
      replay.disabled = replaying || syncing;
      replay.addEventListener("click", replayLesson);
      card.append(replay);
      if (replayError) card.append(el("p", "alert", t.replayError));
    }

    const home = el("button", "btn btn--quiet btn--wide", t.home);
    home.type = "button";
    home.addEventListener("click", onExit);
    card.append(home);
    return card;
  }

  async function replayLesson() {
    replaying = true;
    replayError = false;
    draw();
    try {
      const data = await lessons.replay(lesson.id, practiceRound());
      lesson = data.lesson;
      currentDrillId = null;
      lastVerdict = null;
      lastAnswer = "";
      error = "";
      stage = 0;
    } catch (requestError) {
      if (requestError.data?.code === "practice_round_changed") {
        await load();
        return;
      }
      replayError = true;
    } finally {
      replaying = false;
      if (screen.isConnected) draw();
    }
  }

  // --- Рендер ---------------------------------------------------------------

  function draw() {
    if (!lesson) return;
    clearPoll();

    if (lesson.status === "generating") {
      const wait = el("div", "calibration__wait");
      wait.append(el("span", "spinner"), el("p", "muted", t.preparing));
      screen.replaceChildren(wait);
      const home = el("button", "btn btn--quiet", t.home);
      home.type = "button";
      home.addEventListener("click", onExit);
      wait.append(home);
      pollTimer = setTimeout(poll, lesson.poll_after_ms || 3000);
      return;
    }
    if (lesson.status === "failed" || lesson.status === "abandoned") {
      showFatal(t.failed, retryGeneration);
      return;
    }

    const fragment = document.createDocumentFragment();
    if (stage < 3) {
      const back = el("button", "btn btn--quiet lesson__back", t.home);
      back.type = "button";
      back.addEventListener("click", onExit);
      fragment.append(back);
    }
    if (offline) fragment.append(el("p", "notice notice--calm offline-lesson", t.offline));
    fragment.append(progressBar());
    fragment.append(header());
    if (stage < 3) fragment.append(help);
    const renderStage = [drawGrammar, drawWords, drawDrills, drawSummary][stage];
    fragment.append(renderStage());

    screen.replaceChildren(fragment);
    window.scrollTo(0, 0);
    schedulePairPoll();
  }

  function schedulePairPoll() {
    clearPoll();
    if (!offline && !busy && !syncing && !replaying && lesson.status !== "completed" && lesson.poll_after_ms) {
      pollTimer = setTimeout(poll, lesson.poll_after_ms);
    }
  }

  async function retryGeneration(event) {
    event.currentTarget.disabled = true;
    try {
      const replacement = await lessons.generate();
      if (!screen.isConnected) return;
      lessonId = replacement.id;
      history.replaceState(null, "", `/lesson/${lessonId}/`);
      await load();
    } catch (requestError) {
      showFatal(errorMessage(requestError), retryGeneration);
    }
  }

  function applyLesson(data) {
    lesson = data.lesson;
    offline = Boolean(data.offline);
    if (!lesson) {
      showFatal(t.missing, null);
      return;
    }
    stage = 0;
    const practicingAgain = practiceRound() > 1 && !lesson.training_completed;
    if (lesson.training_completed || (!practicingAgain && (lesson.me_ready || lesson.status === "completed"))
        || (drills().length && !nextDrill())) {
      stage = 3;
    } else {
      const persisted = Object.entries(lesson.attempts || {}).at(-1);
      if (persisted || drills().some((drill) => readDraft(drill.id))) {
        stage = 2;
      }
      if (persisted && persisted[1].is_correct === false) {
        const [id, attempt] = persisted;
        const next = nextDrill();
        if (!next || !readDraft(next.id)) {
          currentDrillId = id;
          lastVerdict = attempt;
          lastAnswer = attempt.answer || "";
        }
      }
    }
    draw();
  }

  async function poll() {
    pollTimer = null;
    if (!screen.isConnected) return;
    if (document.hidden) {
      pollTimer = setTimeout(poll, lesson.poll_after_ms || 3000);
      return;
    }
    const previous = lesson;
    const previousProgress = lesson.progress;
    const generating = previous.status === "generating";
    try {
      const data = await (generating ? lessons.current() : lessons.get(lessonId));
      if (!screen.isConnected) return;
      if (!data.offline) topicPanel?.sync(data.lesson);
      if (generating) {
        if (data.lesson?.id === lessonId) applyLesson(data);
        else await load();
      } else if (!busy && !syncing && !replaying && previous === lesson && previousProgress === lesson.progress && data.lesson) {
        if (stage < 3 && !data.offline) {
          const current = data.lesson;
          Object.assign(lesson, {
            partner: current.partner,
            partner_ready: current.partner_ready,
            me_ready: current.me_ready,
            live_mission: current.live_mission,
            sync_state: current.sync_state,
            theme_chooser: current.theme_chooser,
            status: current.status,
            level_after: current.level_after,
            poll_after_ms: current.poll_after_ms,
          });
          const status = screen.querySelector(".lesson__partner-status");
          if (status) setPartnerStatus(status);
          schedulePairPoll();
          return;
        }
        lesson = data.lesson;
        offline = Boolean(data.offline);
        if (previous.sync_state !== lesson.sync_state ||
            previous.partner_ready !== lesson.partner_ready ||
            previous.partner?.is_completed !== lesson.partner?.is_completed || offline) {
          draw();
        } else schedulePairPoll();
      }
    } catch {
      if (generating) pollTimer = setTimeout(poll, 3000);
      else schedulePairPoll();
    }
  }

  async function load() {
    clearPoll();
    try {
      const data = lessonId ? await lessons.get(lessonId) : await lessons.current();
      if (screen.isConnected) applyLesson(data);
    } catch (requestError) {
      showFatal(errorMessage(requestError), load);
    }
  }

  load();
  return screen;
}
