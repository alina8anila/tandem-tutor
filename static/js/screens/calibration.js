/* Калібрування: 3 кроки, сесія живе на сервері й переживає перезапуск. */

import { auth, calibration, errorMessage } from "../api.js";

const STEP_TITLES = {
  1: "Що ти вже знаєш?",
  2: "Переклади фрази",
  3: "Спробуй сказати сам",
};

const WAIT_TEXT = {
  1: "Готуємо фрази…",
  2: "Зберігаємо…",
  3: "Оцінюємо відповіді…",
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function renderCalibration({ onComplete }) {
  const screen = document.createElement("section");
  screen.className = "screen calibration";

  let session = null;
  /** Відповіді успішно збережених кроків — потрібні для повтору після збою. */
  let history = [];
  let draft = [];
  let busy = false;

  // --- Стани екрана ---------------------------------------------------------

  function showBusy(text) {
    const node = el("div", "calibration__wait");
    node.append(
      el("span", "spinner"),
      el("p", "muted", text || "Хвилинку…")
    );
    screen.replaceChildren(node);
    window.scrollTo(0, 0);
  }

  function showFatal(message, retry) {
    const card = el("section", "card");
    card.append(
      el("h2", "", "Щось пішло не так"),
      el("p", "alert", message)
    );
    const button = el("button", "btn btn--primary btn--wide", "Спробувати ще раз");
    button.type = "button";
    button.addEventListener("click", retry);
    card.append(button);
    screen.replaceChildren(card);
  }

  function progressBar(current) {
    const wrap = el("div", "steps");
    for (let step = 1; step <= 3; step += 1) {
      const bar = el("span", "steps__bar");
      if (step < current) bar.classList.add("is-done");
      if (step === current) bar.classList.add("is-current");
      wrap.append(bar);
    }
    wrap.setAttribute("aria-hidden", "true");
    return wrap;
  }

  function answerFields() {
    const count = session.prompt?.fields || 1;
    const values = Array.from({ length: count }, (_, index) => draft[index] || "");
    const fields = el("div", "answer-fields");

    if (session.step === 2) {
      const phrases = session.phrases || [];
      for (let index = 0; index < count; index += 1) {
        const phrase = phrases[index] || {};
        const cardEl = el("div", "phrase");
        if (phrase.text) {
          cardEl.append(el("p", "phrase__text", phrase.text));
        }
        if (phrase.transliteration) {
          cardEl.append(el("p", "phrase__translit", phrase.transliteration));
        }
        const label = el("label", "field");
        label.append(el("span", "field__label", "Твій переклад або здогадка"));
        const input = el("input", "field__input");
        input.type = "text";
        input.name = `answer-${index}`;
        input.maxLength = 2000;
        input.autocomplete = "off";
        input.placeholder = "Можна залишити порожнім";
        input.value = values[index];
        label.append(input);
        cardEl.append(label);
        fields.append(cardEl);
      }
      return fields;
    }

    if (session.step === 3) {
      const source = session.source || {};
      if (source.text) {
        const sourceEl = el("div", "phrase phrase--source");
        sourceEl.append(el("p", "phrase__text", source.text));
        fields.append(sourceEl);
      }
      const label = el("label", "field");
      label.append(el("span", "field__label", "Твій переклад"));
      const input = el("textarea", "field__input");
      input.name = "answer-0";
      input.rows = 3;
      input.maxLength = 2000;
      input.placeholder = "Можна окремими словами";
      input.value = values[0];
      label.append(input);
      fields.append(label);
      return fields;
    }

    const label = el("label", "field");
    label.append(el("span", "field__label", "Слова, фрази, вітання"));
    const input = el("textarea", "field__input");
    input.name = "answer-0";
    input.rows = 5;
    input.maxLength = 2000;
    input.autocomplete = "off";
    input.placeholder = "Наприклад: გამარჯობა, მადლობა, როგორ ხარ?";
    input.value = values[0];
    label.append(input);
    fields.append(label);
    return fields;
  }

  function readAnswers(root) {
    const count = session.prompt?.fields || 1;
    return Array.from({ length: count }, (_, index) => {
      const field = root.querySelector(`[name="answer-${index}"]`);
      return field ? field.value : "";
    });
  }

  // --- Дії ------------------------------------------------------------------

  function finish(result) {
    onComplete({ user: result.user, session: result.session });
  }

  async function submit(answers) {
    if (busy) return;
    busy = true;
    draft = answers.slice();
    const currentStep = session.step;
    showBusy(WAIT_TEXT[currentStep]);

    try {
      const result = await calibration.answer(session.id, answers);
      busy = false;

      if (result.session.status === "completed") {
        finish(result);
        return;
      }

      history.push(answers);
      session = result.session;
      draft = [];
      draw();
    } catch (error) {
      busy = false;
      const aiFailed = error.status === 502 && error.data?.code === "ai_failed";
      showError(errorMessage(error), aiFailed ? answers : null);
    }
  }

  function showError(message, failedAnswers) {
    const card = el("section", "card");
    card.append(el("h2", "", "Не вдалося"), el("p", "alert", message));

    if (failedAnswers) {
      const retry = el("button", "btn btn--primary btn--wide", "Спробувати ще раз");
      retry.type = "button";
      retry.addEventListener("click", () => replay(failedAnswers));
      card.append(retry);
      card.append(
        el(
          "p",
          "muted",
          "Відповіді збережено — повторимо їх без втрат."
        )
      );
    } else {
      const retry = el("button", "btn btn--primary btn--wide", "Повернутися");
      retry.type = "button";
      retry.addEventListener("click", draw);
      card.append(retry);
    }

    screen.replaceChildren(card);
    window.scrollTo(0, 0);
  }

  /** Повтор після збою оцінки: скидаємо сесію й швидко відтворюємо відповіді. */
  async function replay(failedAnswers) {
    showBusy("Пробуємо ще раз…");
    const sequence = [...history, failedAnswers];
    try {
      let state = await calibration.restart(session.id);
      for (let index = 0; index < sequence.length; index += 1) {
        const result = await calibration.answer(session.id, sequence[index]);
        state = result.session;
        if (state.status === "completed") {
          history = [];
          finish(result);
          return;
        }
      }
      session = state;
      draft = [];
      history = sequence.slice(0, -1);
      draw();
    } catch (error) {
      showError(errorMessage(error), failedAnswers);
    }
  }

  // --- Рендер кроку ---------------------------------------------------------

  function draw() {
    if (!session) return;

    if (session.status === "failed") {
      showError("Минула спроба не завершилася. Починаємо заново.", null);
      return;
    }

    const fragment = document.createDocumentFragment();
    fragment.append(progressBar(session.step));

    const head = el("header", "calibration__head");
    head.append(
      el("p", "eyebrow", `Калібрування · крок ${session.step} із 3`),
      el("h1", "calibration__title", STEP_TITLES[session.step] || "Крок")
    );
    fragment.append(head);

    if (session.step === 1 && session.intro) {
      fragment.append(el("p", "notice notice--calm", session.intro));
    }

    const card = el("section", "card calibration__card");
    if (session.prompt?.text) {
      card.append(el("p", "calibration__prompt", session.prompt.text));
    }
    card.append(answerFields());

    const actions = el("div", "calibration__actions");
    const submitBtn = el(
      "button",
      "btn btn--primary",
      session.step === 3 ? "Завершити" : "Далі"
    );
    submitBtn.type = "button";
    submitBtn.addEventListener("click", () => submit(readAnswers(card)));

    const skipBtn = el(
      "button",
      "btn btn--quiet",
      session.step === 1 ? "Нічого не знаю" : "Пропустити"
    );
    skipBtn.type = "button";
    skipBtn.addEventListener("click", () => {
      const count = session.prompt?.fields || 1;
      submit(Array.from({ length: count }, () => ""));
    });

    actions.append(submitBtn, skipBtn);
    card.append(actions);
    fragment.append(card);

    fragment.append(
      el(
        "p",
        "muted calibration__hint",
        "Це не іспит: можна відповідати з помилками або пропустити крок."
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

  async function boot() {
    showBusy("Відновлюємо калібрування…");
    try {
      const data = await calibration.start();
      session = data;
      if (data.status === "completed") {
        const me = await auth.me();
        onComplete({ user: me, session: data });
        return;
      }
      draw();
    } catch (error) {
      showFatal(errorMessage(error), boot);
    }
  }

  boot();
  return screen;
}
