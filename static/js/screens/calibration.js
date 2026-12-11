/* Калібрування зі збереженням відповідей і переглядом пройдених питань. */

import { auth, calibration, errorMessage } from "../api.js";

import { uiCopy } from "../ui-copy.js";

const EXAMPLES = {
  uk: "Як справи?",
  ka: "როგორ ხარ?",
};

function splitKnownWords(value) {
  return value.split(/[,;.!?\n]+/).map((item) => item.trim().replace(/\s+/g, " ")).filter(Boolean);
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

  function directionFor(question) {
    if (question.step === 1) return null;
    if (question.prompt?.direction) return question.prompt.direction;
    return question.source?.text ? "translate_to_target" : "translate_to_native";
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

  function knownWordFields(value) {
    let words = splitKnownWords(value);
    const fields = el("div", "answer-fields");
    const label = el("label", "field");
    const input = el("textarea", "field__input");
    input.rows = 2;
    input.lang = user.target_lang;
    input.maxLength = 2000;
    input.placeholder = `${t.examples}: ${EXAMPLES[user.target_lang] || ""}`;
    const help = el("p", "muted", t.knownHelp);
    help.id = "calibration-known-help";
    input.setAttribute("aria-describedby", help.id);
    label.append(el("span", "field__label", t.knownEntry), input);
    const add = el("button", "btn btn--ghost", t.addWord);
    add.type = "button";
    const list = el("ul", "calibration__known-list");
    const error = el("p", "muted", "");
    error.setAttribute("role", "status");
    error.hidden = true;

    function drawWords() {
      list.replaceChildren();
      for (const word of words) {
        const item = el("li", "calibration__known-item");
        const remove = el("button", "btn btn--quiet", "×");
        remove.type = "button";
        remove.setAttribute("aria-label", t.removeWord(word));
        remove.addEventListener("click", () => {
          words = words.filter((entry) => entry !== word);
          error.hidden = true;
          drawWords();
          input.focus();
        });
        const text = el("span", "", word);
        text.lang = user.target_lang;
        item.append(text, remove);
        list.append(item);
      }
    }

    function read() {
      const additions = splitKnownWords(input.value);
      const script = user.target_lang === "ka" ? /\p{Script=Georgian}/u : /\p{Script=Cyrillic}/u;
      const invalidScript = additions.some((word) => !script.test(word) || /\p{Script=Latin}/u.test(word));
      const combined = [...new Set([...words, ...additions])];
      const tooLong = combined.length > 50 || combined.join("\n").length > 2000
        || additions.some((word) => word.length > 200);
      if (invalidScript || tooLong) {
        error.textContent = invalidScript ? t.knownScript : t.knownLimit;
        error.hidden = false;
        return null;
      }
      words = combined;
      input.value = "";
      error.hidden = true;
      drawWords();
      return [words.join("\n")];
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
    drawWords();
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

  async function submit(answers) {
    if (busy) return;
    const question = currentQuestion();
    const currentStep = question.step;
    const revise = currentStep < session.step;
    drafts.set(currentStep, answers);
    const previousAnswers = currentStep === 1 && revise
      ? [splitKnownWords(question.answers[0] || "").join("\n")] : question.answers;
    if (revise && answers.every((answer, index) => answer.trim() === previousAnswers[index])) {
      navigate(currentStep + 1, answers);
      return;
    }
    busy = true;
    showBusy(session.adaptive && currentStep > 1 ? t.checking : t.waiting[currentStep - 1]);

    try {
      const result = await calibration.answer(session.id, answers, currentStep, { revise, revision: session.revision });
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
      showError(errorMessage(error), aiFailed ? answers : null);
    }
  }

  function showError(message, failedAnswers) {
    const card = el("section", "card");
    card.append(el("h2", "", common.failed), el("p", "alert", message));

    if (failedAnswers) {
      const retry = el("button", "btn btn--primary btn--wide", common.retry);
      retry.type = "button";
      retry.addEventListener("click", () => session.adaptive ? submit(failedAnswers) : replay(failedAnswers));
      card.append(retry);
      card.append(
        el(
          "p",
          "muted",
          session.adaptive ? t.answerKept : t.answersSaved
        )
      );
    }
    if (!failedAnswers || session.adaptive) {
      const retry = el("button", failedAnswers ? "btn btn--quiet btn--wide" : "btn btn--primary btn--wide", common.back);
      retry.type = "button";
      retry.addEventListener("click", draw);
      card.append(retry);
    }

    screen.replaceChildren(card);
    window.scrollTo(0, 0);
  }

  /** Повтор після збою оцінки: скидаємо сесію й швидко відтворюємо відповіді. */
  async function replay(failedAnswers) {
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
      showError(errorMessage(error), failedAnswers);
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
    const direction = directionFor(question);
    const fragment = document.createDocumentFragment();
    const total = Math.max(session.progress?.total || 3, session.adaptive || session.step > 3 ? 6 : 3, session.step);
    fragment.append(progressBar(step, total));

    const head = el("header", "calibration__head");
    const difficulty = question.prompt?.difficulty;
    const title = direction === "translate_to_native" ? t.readingTitle
      : direction === "translate_to_target" ? t.titles[2] : t.titles[0];
    head.append(
      el("p", "eyebrow", [t.step(step, total), difficulty].filter(Boolean).join(" · ")),
      el("h1", "calibration__title", title)
    );
    fragment.append(head);

    if (step === 1 && session.intro) {
      fragment.append(el("p", "notice notice--calm", session.intro));
    }

    const card = el("section", "card calibration__card");
    if (question.prompt?.text) {
      card.append(el("p", "calibration__prompt", question.prompt.text));
    }
    const known = step === 1 ? knownWordFields((drafts.get(step) || question.answers || [])[0] || "") : null;
    card.append(known ? known.fields : answerFields(question, direction));
    if (step < session.step) card.append(el("p", "muted", t.editAnswer));

    const actions = el("div", "calibration__actions");
    const submitBtn = el(
      "button",
      "btn btn--primary",
      step === total ? t.finish : common.next
    );
    submitBtn.type = "button";
    submitBtn.addEventListener("click", () => {
      const answers = known ? known.read() : readAnswers(card, question);
      if (answers) submit(answers);
    });

    const skipBtn = el(
      "button",
      "btn btn--quiet",
      step === 1 ? t.nothingKnown : t.skip
    );
    skipBtn.type = "button";
    skipBtn.addEventListener("click", () => {
      const count = question.prompt?.fields || 1;
      submit(Array.from({ length: count }, () => ""));
    });

    actions.append(submitBtn, skipBtn);
    if (session.review?.some((item) => item.step === step - 1)) {
      const backBtn = el("button", "btn btn--ghost", t.previousQuestion);
      backBtn.type = "button";
      backBtn.addEventListener("click", () => navigate(step - 1, readAnswers(card, question)));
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
