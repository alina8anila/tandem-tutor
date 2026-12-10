/* Онбординг, крок 1: абетка та мова пояснень. Без ШІ. */

import { errorMessage, onboarding } from "../api.js";
import { langName } from "../labels.js";

const LITERACY_OPTIONS = [
  { value: "fluent", title: "Так, вільно", hint: "Читаю без проблем" },
  { value: "some", title: "Трохи", hint: "Розбираю знайомі слова" },
  { value: "none", title: "Взагалі ні", hint: "Почнемо з абетки" },
];

const EXPLANATION_OPTIONS = [
  { value: "uk", label: "Українською" },
  { value: "ka", label: "Грузинською" },
  { value: "en", label: "English" },
];

function alphabetName(lang) {
  return lang === "ka" ? "грузинську абетку" : "українську абетку";
}

export function renderSurvey({ user, onDone }) {
  const screen = document.createElement("section");
  screen.className = "screen survey";

  const explanationDefault = user.explanation_lang || user.native_lang || "uk";

  screen.innerHTML = `
    <header class="onboarding__intro">
      <p class="eyebrow">Знайомство · 1 із 2</p>
      <h1>Спочатку — про абетку</h1>
      <p class="muted">
        Ти вчиш ${langName(user.target_lang).toLowerCase()}.
        Відповідь допоможе підбирати транскрипцію та складність тексту.
      </p>
    </header>

    <form class="card form" id="survey-form" novalidate>
      <fieldset class="field">
        <legend class="field__label">Чи вмієш читати ${alphabetName(
          user.target_lang
        )}?</legend>
        <div class="choice-cards" role="radiogroup">
          ${LITERACY_OPTIONS.map(
            (option) => `
            <label class="choice-card">
              <input type="radio" name="script_literacy" value="${option.value}">
              <span class="choice-card__body">
                <span class="choice-card__title">${option.title}</span>
                <span class="choice-card__hint">${option.hint}</span>
              </span>
            </label>`
          ).join("")}
        </div>
      </fieldset>

      <fieldset class="field">
        <legend class="field__label">
          Якою мовою зручніше читати пояснення?
        </legend>
        <div class="segmented segmented--three" role="radiogroup">
          ${EXPLANATION_OPTIONS.map(
            (option) => `
            <label class="segmented__option">
              <input type="radio" name="explanation_lang" value="${option.value}"
                ${option.value === explanationDefault ? "checked" : ""}>
              <span>${option.label}</span>
            </label>`
          ).join("")}
        </div>
      </fieldset>

      <p class="alert" id="survey-error" role="alert" hidden></p>

      <button class="btn btn--primary btn--wide" type="submit" id="survey-submit">
        Далі
      </button>
    </form>
  `;

  const form = screen.querySelector("#survey-form");
  const errorEl = screen.querySelector("#survey-error");
  const submitEl = screen.querySelector("#survey-submit");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorEl.hidden = true;

    const data = new FormData(form);
    const scriptLiteracy = data.get("script_literacy");
    if (!scriptLiteracy) {
      errorEl.textContent = "Обери один із варіантів";
      errorEl.hidden = false;
      return;
    }

    submitEl.disabled = true;
    submitEl.textContent = "Зберігаємо…";
    try {
      const updated = await onboarding.submitSurvey({
        script_literacy: scriptLiteracy,
        explanation_lang: data.get("explanation_lang") || explanationDefault,
      });
      onDone(updated);
    } catch (error) {
      errorEl.textContent = errorMessage(error);
      errorEl.hidden = false;
      submitEl.disabled = false;
      submitEl.textContent = "Далі";
    }
  });

  return screen;
}
