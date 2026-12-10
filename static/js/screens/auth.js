/* Екран входу та реєстрації. */

import { auth, errorMessage } from "../api.js";

const FIELD_LABELS = {
  username: "Ім'я користувача",
  password: "Пароль",
  display_name: "Ім'я",
  target_lang: "Мова",
  invite_code: "Інвайт-код",
};

function humanize(message) {
  return String(message)
    .split("\n")
    .map((line) => {
      const match = line.match(/^(\w+):\s*(.*)$/);
      return match && FIELD_LABELS[match[1]]
        ? `${FIELD_LABELS[match[1]]}: ${match[2]}`
        : line;
    })
    .join("\n");
}

export function renderAuth({ onSuccess }) {
  const screen = document.createElement("section");
  screen.className = "screen auth";
  screen.innerHTML = `
    <div class="auth__intro">
      <h1>Вчимо мови<br>одне одного</h1>
      <p class="auth__lead">
        Один застосунок на двох: ти вчиш грузинську — партнер українську.
        Увійдіть у спільну кімнату й рухайтеся разом.
      </p>
    </div>

    <form class="card form" id="auth-form" novalidate>
      <div class="segmented" role="tablist" aria-label="Вхід або реєстрація">
        <button type="button" role="tab" data-mode="login" aria-selected="true">Вхід</button>
        <button type="button" role="tab" data-mode="register" aria-selected="false">Реєстрація</button>
      </div>

      <label class="field">
        <span class="field__label">Ім'я користувача</span>
        <input class="field__input" name="username" autocomplete="username"
               autocapitalize="none" spellcheck="false" required>
      </label>

      <label class="field">
        <span class="field__label">Пароль</span>
        <input class="field__input" name="password" type="password"
               autocomplete="current-password" required>
      </label>

      <div class="register-only" hidden>
        <label class="field">
          <span class="field__label">Як тебе звати?</span>
          <input class="field__input" name="display_name" autocomplete="name"
                 maxlength="50" placeholder="Аліна">
        </label>

        <fieldset class="field field--choice">
          <legend class="field__label">Яку мову вчиш?</legend>
          <div class="choices">
            <label class="choice">
              <input type="radio" name="target_lang" value="ka" checked>
              <span>Грузинську</span>
            </label>
            <label class="choice">
              <input type="radio" name="target_lang" value="uk">
              <span>Українську</span>
            </label>
          </div>
        </fieldset>

        <label class="field">
          <span class="field__label">
            Інвайт-код партнера <span class="field__hint">(необов'язково)</span>
          </span>
          <input class="field__input" name="invite_code" maxlength="8"
                 autocapitalize="characters" spellcheck="false" placeholder="ABC123">
          <span class="field__hint">
            Перший учасник створює кімнату без коду й ділиться ним із партнером.
          </span>
        </label>
      </div>

      <p class="alert" id="auth-error" role="alert" hidden></p>

      <button class="btn btn--primary" type="submit" id="auth-submit">Увійти</button>
    </form>
  `;

  const form = screen.querySelector("#auth-form");
  const errorEl = screen.querySelector("#auth-error");
  const submitEl = screen.querySelector("#auth-submit");
  const passwordEl = form.elements.password;
  const tabs = [...screen.querySelectorAll(".segmented [data-mode]")];
  const registerOnly = screen.querySelector(".register-only");

  let mode = "login";

  function setMode(next) {
    mode = next;
    for (const tab of tabs) {
      tab.setAttribute("aria-selected", String(tab.dataset.mode === next));
    }
    registerOnly.hidden = next !== "register";
    passwordEl.setAttribute(
      "autocomplete",
      next === "register" ? "new-password" : "current-password"
    );
    submitEl.textContent = next === "register" ? "Зареєструватися" : "Увійти";
    clearError();
  }

  function clearError() {
    errorEl.hidden = true;
    errorEl.textContent = "";
  }

  function showError(message) {
    errorEl.textContent = humanize(message);
    errorEl.hidden = false;
  }

  function setBusy(busy) {
    submitEl.disabled = busy;
    form.setAttribute("aria-busy", String(busy));
    if (busy) submitEl.dataset.idleLabel = submitEl.textContent;
    submitEl.textContent = busy ? "Хвилинку…" : submitEl.dataset.idleLabel || "Увійти";
  }

  for (const tab of tabs) {
    tab.addEventListener("click", () => setMode(tab.dataset.mode));
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError();

    const data = new FormData(form);
    const username = String(data.get("username") || "").trim();
    const password = String(data.get("password") || "");

    if (!username || !password) {
      showError("Заповни ім'я користувача та пароль");
      return;
    }

    setBusy(true);
    try {
      let user;
      if (mode === "login") {
        user = await auth.login(username, password);
      } else {
        user = await auth.register({
          username,
          password,
          display_name: String(data.get("display_name") || "").trim(),
          target_lang: data.get("target_lang") || "ka",
          invite_code: String(data.get("invite_code") || "")
            .trim()
            .toUpperCase(),
        });
      }
      onSuccess(user);
    } catch (error) {
      showError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  });

  setMode("login");
  return screen;
}
