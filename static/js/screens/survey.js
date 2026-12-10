/* Онбординг, крок 1: абетка. Без ШІ. */

import { errorMessage, onboarding } from "../api.js";
import { langName } from "../labels.js";
import { uiCopy } from "../ui-copy.js";

const LITERACY_OPTIONS = ["fluent", "some", "none"];

export function renderSurvey({ user, onDone }) {
  const screen = document.createElement("section");
  screen.className = "screen survey";

  const { survey: t, common } = uiCopy(user.native_lang);
  const target = langName(user.target_lang, user.native_lang);

  screen.innerHTML = `
    <header class="onboarding__intro">
      <p class="eyebrow">${t.eyebrow}</p>
      <h1>${t.title}</h1>
      <p class="muted">${t.description(target)}</p>
    </header>

    <form class="card form" id="survey-form" novalidate>
      <fieldset class="field">
        <legend class="field__label">${t.question(target)}</legend>
        <div class="choice-cards">
          ${LITERACY_OPTIONS.map(
            (option) => `
            <label class="choice-card">
              <input type="radio" name="script_literacy" value="${option}">
              <span class="choice-card__body">
                <span class="choice-card__title">${t[option][0]}</span>
                <span class="choice-card__hint">${t[option][1]}</span>
              </span>
            </label>`
          ).join("")}
        </div>
      </fieldset>

      <p class="alert" id="survey-error" role="alert" hidden></p>

      <button class="btn btn--primary btn--wide" type="submit" id="survey-submit">
        ${common.next}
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
      errorEl.textContent = t.required;
      errorEl.hidden = false;
      return;
    }

    submitEl.disabled = true;
    submitEl.textContent = common.save;
    try {
      const updated = await onboarding.submitSurvey({
        script_literacy: scriptLiteracy,
      });
      onDone(updated);
    } catch (error) {
      errorEl.textContent = errorMessage(error);
      errorEl.hidden = false;
      submitEl.disabled = false;
      submitEl.textContent = common.next;
    }
  });

  return screen;
}
