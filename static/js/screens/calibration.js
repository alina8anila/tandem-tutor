/* Калібрування зі збереженням відповідей і переглядом пройдених питань.
 *
 * cal-v3: крок 1 — теми, крок 2 — слова, кроки 3–7 — п'ять адаптивних
 * завдань. Старіші сесії лишаються сумісними: крок 1 — слова, далі завдання.
 */

import { auth, calibration, errorMessage } from "../api.js";

import { uiCopy } from "../ui-copy.js";

const EXAMPLES = {
  uk: "Як справи?",
  ka: "როგორ ხარ?",
};

const CHIP_LIMITS = { topics: 12, known_words: 50 };

function splitChips(value) {
  return value
    .split(/[,;\n]+/)
    .map((item) => item.trim().replace(/\s+/g, " "))
    .filter(Boolean);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function renderCalibration({ user, onComplete }) {
  const { calibration: t, common } = uiCopy(user.native_lang);
  const screen = document.createElement("section");
  screen.className = "screen calibration";

  let session = null;
  let selectedStep = 1;
  const drafts = new Map();
  let busy = false;

  function currentQuestion() {
    return selectedStep === session.step ? session : session.review.find((item) => item.step === selectedStep);
  }

  function kindFor(question) {
    return question.prompt?.kind || "legacy";
  }

  function directionFor(question) {
    const kind = kindFor(question);
    if (kind === "topics" || kind === "known_words") return null;
    if (question.prompt?.direction) return question.prompt.direction;
    return question.source?.text ? "translate_to_target" : "translate_to_native";
  }

  function titleFor(question, direction) {
    const kind = kindFor(question);
    if (kind === "topics") return t.topicTitle;
    if (kind === "known_words") return t.wordsTitle;
    if (direction === "translate_to_native") return t.readingTitle;
    if (direction === "translate_to_target") return t.writeTitle || t.titles[2];
    return t.titles[0];
  }

  // --- Стани екрана ---------------------------------------------------------

  function showBusy(text) {
    const node = el("div", "calibration__wait");
    node.append(
      el("span", "spinner"),
      el("p", "muted", text || t.oneMoment)
    );
    screen.replaceChildren(node);
    window.scrollTo(0, 0);
  }

  function showFatal(message, retry) {
    const card = el("section", "card");
    card.append(
      el("h2", "", common.failed),
      el("p", "alert", message)
    );
    const button = el("button", "btn btn--primary btn--wide", common.retry);
    button.type = "button";
    button.addEventListener("click", retry);
    card.append(button);
    screen.replaceChildren(card);
  }

  function progressBar(current, total) {
    const wrap = el("div", "steps");
    for (let step = 1; step <= total; step += 1) {
      const bar = el("span", "steps__bar");
      if (step < current) bar.classList.add("is-done");
      if (step === current) bar.classList.add("is-current");
      wrap.append(bar);
    }
    wrap.setAttribute("aria-hidden", "true");
    return wrap;
  }

  function answerFields(question, direction) {
    const count = question.prompt?.fields || 1;
    const values = drafts.get(question.step) || question.answers || [];
    const fields = el("div", "answer-fields");

    if (direction === "translate_to_native") {
      const phrases = question.phrases || [];
      for (let index = 0; index < count; index += 1) {
        const phrase = phrases[index] || {};
        const cardEl = el("div", "phrase");
        if (phrase.text) {
          const text = el("p", "phrase__text", phrase.text);
          text.lang = user.target_lang;
          cardEl.append(text);
        }
        if (phrase.transliteration) {
          cardEl.append(el("p", "phrase__translit", phrase.transliteration));
        }
        const label = el("label", "field");
        label.append(el("span", "field__label", t.guess));
        const input = el("input", "field__input");
        input.type = "text";
        input.name = `answer-${index}`;
        input.maxLength = 2000;
        input.autocomplete = "off";
        input.placeholder = t.optional;
        input.value = values[index] ?? "";
        label.append(input);
        cardEl.append(label);
        fields.append(cardEl);
      }
      return fields;
    }

    if (direction === "translate_to_target") {
      const source = question.source || {};
      if (source.text) {
        const sourceEl = el("div", "phrase phrase--source");
        const text = el("p", "phrase__text", source.text);
        text.lang = user.native_lang;
        sourceEl.append(text);
        fields.append(sourceEl);
      }
      const label = el("label", "field");
      label.append(el("span", "field__label", t.translation));
      const input = el("textarea", "field__input");
      input.name = "answer-0";
      input.rows = 3;
      input.maxLength = 2000;
      input.placeholder = t.translation;
      input.value = values[0] ?? "";
      label.append(input);
      fields.append(label);
      return fields;
    }

    return fields;
  }

  /** Чипи тем або слів: поле + Enter/«Додати», без перевірки абетки. */
  function chipFields({ initial, kind, labelText, helpText, placeholder, addLabel, lang }) {
    const limit = CHIP_LIMITS[kind] || 50;
    let chips = initial.flatMap((value) => splitChips(value));
    chips = [...new Set(chips)];
    const fields = el("div", "answer-fields");
    const label = el("label", "field");
    const input = el("textarea", "field__input");
    input.rows = 2;
    if (lang) input.lang = lang;
    input.maxLength = 2000;
    input.placeholder = placeholder || labelText;
    const help = el("p", "muted", helpText);
    help.id = "calibration-chip-help";
    input.setAttribute("aria-describedby", help.id);
    label.append(el("span", "field__label", labelText), input);
    const add = el("button", "btn btn--ghost", addLabel);
    add.type = "button";
    const list = el("ul", "calibration__known-list");
    const error = el("p", "muted", "");
    error.setAttribute("role", "status");
    error.hidden = true;

    function drawChips() {
      list.replaceChildren();
      for (const chip of chips) {
        const item = el("li", "calibration__known-item");
        const remove = el("button", "btn btn--quiet", "×");
        remove.type = "button";
        remove.setAttribute("aria-label", t.removeWord(chip));
        remove.addEventListener("click", () => {
          chips = chips.filter((entry) => entry !== chip);
          error.hidden = true;
          drawChips();
          input.focus();
        });
        const text = el("span", "", chip);
        if (lang) text.lang = lang;
        item.append(text, remove);
        list.append(item);
      }
    }

    function read() {
      const additions = splitChips(input.value);
      const combined = [...new Set([...chips, ...additions])];
      const tooMany = combined.length > limit;
      const tooLong = combined.some((chip) => chip.length > 200) || combined.join("\n").length > 2000;
      if (tooMany || tooLong) {
        error.textContent = kind === "topics" ? t.topicLimit : t.knownLimit;
        error.hidden = false;
        return null;
      }
      chips = combined;
      input.value = "";
      error.hidden = true;
      drawChips();
      return chips;
    }

    add.addEventListener("click", () => {
      read();
      input.focus();
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        read();
      }
    });
    drawChips();
    fields.append(label, help, add, list, error);
    return { fields, read };
  }

  function readAnswers(root, question) {
    const count = question.prompt?.fields || 1;
    return Array.from({ length: count }, (_, index) => {
      const field = root.querySelector(`[name="answer-${index}"]`);
      return field ? field.value : "";
    });
  }

  function navigate(step, answers) {
    if (busy) return;
    drafts.set(selectedStep, answers);
    selectedStep = step;
    draw();
  }

  // --- Дії ------------------------------------------------------------------

  function finish(result) {
    onComplete({ user: result.user, session: result.session });
  }

  async function submit(payload) {
    if (busy) return;
    const question = currentQuestion();
    const currentStep = question.step;
    const revise = currentStep < session.step;
    drafts.set(currentStep, payload.answers);
    if (revise) {
      const previous = question.answers || [];
      const candidate = payload.topics ?? payload.answers;
      if (candidate.length === previous.length && candidate.every((value, index) => value === previous[index])) {
        navigate(currentStep + 1, payload.answers);
        return;
      }
    }
    busy = true;
    const kind = kindFor(question);
    const saving = kind === "topics" || kind === "known_words";
    showBusy(
      saving ? t.oneMoment
        : session.adaptive && currentStep > 1 ? t.checking
          : t.waiting[currentStep - 1] || t.oneMoment
    );

    try {
      const result = await calibration.answer(session.id, payload.answers, currentStep, {
        revise,
        revision: session.revision,
        topics: payload.topics,
      });
      busy = false;

      if (result.session.status === "completed") {
        finish(result);
        return;
      }

      session = result.session;
      for (const step of drafts.keys()) {
        if (step >= currentStep) drafts.delete(step);
      }
      selectedStep = session.step;
      draw();
    } catch (error) {
      busy = false;
      if (error.data?.code === "calibration_step_changed") {
        drafts.clear();
        await boot(session.id);
        return;
      }
      const aiFailed = error.status === 502 && error.data?.code === "ai_failed";
      showError(errorMessage(error), aiFailed ? payload : null);
    }
  }

  function showError(message, failedPayload) {
    const card = el("section", "card");
    card.append(el("h2", "", common.failed), el("p", "alert", message));

    if (failedPayload) {
      const retry = el("button", "btn btn--primary btn--wide", common.retry);
      retry.type = "button";
      retry.addEventListener("click", () => session.adaptive ? submit(failedPayload) : replay(failedPayload));
      card.append(retry);
      card.append(
        el(
          "p",
          "muted",
          session.adaptive ? t.answerKept : t.answersSaved
        )
      );
    }
    if (!failedPayload || session.adaptive) {
      const retry = el("button", failedPayload ? "btn btn--quiet btn--wide" : "btn btn--primary btn--wide", common.back);
      retry.type = "button";
      retry.addEventListener("click", draw);
      card.append(retry);
    }

    screen.replaceChildren(card);
    window.scrollTo(0, 0);
  }

  /** Повтор після збою оцінки: скидаємо сесію й швидко відтворюємо відповіді. */
  async function replay(failedPayload) {
    const failedAnswers = failedPayload?.answers ?? failedPayload;
    showBusy(t.retrying);
    const sequence = [...(session.review || []).map((item) => item.answers), failedAnswers];
    try {
      let state = await calibration.restart(session.id);
      for (let index = 0; index < sequence.length; index += 1) {
        const result = await calibration.answer(session.id, sequence[index], index + 1);
        state = result.session;
        if (state.status === "completed") {
          finish(result);
          return;
        }
      }
      session = state;
      selectedStep = session.step;
      drafts.clear();
      draw();
    } catch (error) {
      showError(errorMessage(error), failedPayload);
    }
  }

  // --- Рендер кроку ---------------------------------------------------------

  function draw() {
    if (!session) return;

    if (session.status === "failed") {
      showError(t.previousFailed, null);
      return;
    }

    const question = currentQuestion();
    const step = question.step;
    const kind = kindFor(question);
    const direction = directionFor(question);
    const fragment = document.createDocumentFragment();
    const total = Math.max(session.progress?.total || (session.adaptive ? 7 : 3), step);
    fragment.append(progressBar(step, total));

    const head = el("header", "calibration__head");
    const difficulty = question.prompt?.difficulty;
    head.append(
      el("p", "eyebrow", [t.step(step, total), difficulty].filter(Boolean).join(" · ")),
      el("h1", "calibration__title", titleFor(question, direction))
    );
    fragment.append(head);

    if (step === 1 && session.intro) {
      fragment.append(el("p", "notice notice--calm", session.intro));
    }

    const card = el("section", "card calibration__card");
    if (question.prompt?.text) {
      card.append(el("p", "calibration__prompt", question.prompt.text));
    }

    let chip = null;
    if (kind === "topics") {
      chip = chipFields({
        initial: drafts.get(step) || question.answers || [],
        kind,
        labelText: t.topicEntry,
        helpText: t.topicHelp,
        placeholder: t.topicEntry,
        addLabel: t.addTopic,
        lang: user.native_lang,
      });
      card.append(chip.fields);
    } else if (kind === "known_words") {
      const example = EXAMPLES[user.target_lang] || "";
      chip = chipFields({
        initial: drafts.get(step) || question.answers || [],
        kind,
        labelText: t.knownEntry,
        helpText: t.knownHelp,
        placeholder: example ? `${t.examples}: ${example}` : t.knownEntry,
        addLabel: t.addWord,
        lang: user.target_lang,
      });
      card.append(chip.fields);
    } else {
      card.append(answerFields(question, direction));
    }
    if (step < session.step) card.append(el("p", "muted", t.editAnswer));

    function readPayload() {
      if (chip) {
        const chips = chip.read();
        if (chips === null) return null;
        return {
          answers: [chips.join("\n")],
          topics: kind === "topics" ? chips : undefined,
        };
      }
      return { answers: readAnswers(card, question) };
    }

    const actions = el("div", "calibration__actions");
    const submitBtn = el(
      "button",
      "btn btn--primary",
      step === total ? t.finish : common.next
    );
    submitBtn.type = "button";
    submitBtn.addEventListener("click", () => {
      const payload = readPayload();
      if (payload) submit(payload);
    });

    const skipBtn = el(
      "button",
      "btn btn--quiet",
      kind === "known_words" ? t.nothingKnown : t.skip
    );
    skipBtn.type = "button";
    skipBtn.addEventListener("click", () => {
      if (kind === "topics") submit({ answers: [""], topics: [] });
      else if (chip) submit({ answers: [""] });
      else {
        const count = question.prompt?.fields || 1;
        submit({ answers: Array.from({ length: count }, () => "") });
      }
    });

    actions.append(submitBtn, skipBtn);
    if (session.review?.some((item) => item.step === step - 1)) {
      const backBtn = el("button", "btn btn--ghost", t.previousQuestion);
      backBtn.type = "button";
      backBtn.addEventListener("click", () => {
        const payload = readPayload();
        navigate(step - 1, payload ? payload.answers : []);
      });
      actions.append(backBtn);
    }
    card.append(actions);
    fragment.append(card);

    fragment.append(
      el(
        "p",
        "muted calibration__hint",
        t.hint
      )
    );

    screen.replaceChildren(fragment);
    window.scrollTo(0, 0);

    const firstField = card.querySelector("textarea, input");
    if (firstField && window.matchMedia("(pointer: fine)").matches) {
      firstField.focus();
    }
  }

  // --- Старт / відновлення --------------------------------------------------

  async function boot(sessionId) {
    showBusy(t.restoring);
    try {
      const data = sessionId ? await calibration.get(sessionId) : await calibration.start();
      session = data;
      selectedStep = session.step;
      if (data.status === "completed") {
        const me = await auth.me();
        onComplete({ user: me, session: data });
        return;
      }
      draw();
    } catch (error) {
      showFatal(errorMessage(error), () => boot(sessionId));
    }
  }

  boot();
  return screen;
}
