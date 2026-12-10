/* Tandem Tutor — bootstrap SPA.
 * Після відновлення сесії показує потрібний екран за `next_screen`:
 * survey → calibration → home.
 */

import { auth } from "./api.js";
import { renderAuth } from "./screens/auth.js";
import { renderCalibration } from "./screens/calibration.js";
import { renderHome } from "./screens/home.js";
import { renderResult } from "./screens/result.js";
import { renderSurvey } from "./screens/survey.js";

const root = document.getElementById("app-root");
const statusEl = document.getElementById("server-status");

function setStatus(text, kind) {
  if (!statusEl) return;
  statusEl.textContent = text;
  statusEl.className = `status status--${kind}`;
}

function show(node) {
  root.replaceChildren(node);
  window.scrollTo(0, 0);
}

function showBoot() {
  const node = document.createElement("section");
  node.className = "screen boot";
  node.innerHTML = `
    <span class="spinner" aria-hidden="true"></span>
    <p class="muted">Відновлюємо сесію…</p>
  `;
  show(node);
}

function showSurvey(user) {
  show(
    renderSurvey({
      user,
      onDone: (updated) => route(updated),
    })
  );
}

function showCalibration(user) {
  show(
    renderCalibration({
      onComplete: ({ user: updated, session }) => {
        showResult(updated || user, session);
      },
    })
  );
}

function showResult(user, session) {
  show(
    renderResult({
      user,
      session,
      onHome: () => showHome(user),
      onRecalibrate: () => showCalibration(user),
    })
  );
}

function showHome(user) {
  show(
    renderHome({
      user,
      onLogout: showAuth,
      onRecalibrate: () => showCalibration(user),
    })
  );
}

function route(user) {
  if (!user) {
    showAuth();
    return;
  }
  if (user.next_screen === "survey") {
    showSurvey(user);
  } else if (user.next_screen === "calibration") {
    showCalibration(user);
  } else {
    showHome(user);
  }
}

function showAuth() {
  show(renderAuth({ onSuccess: route }));
}

async function checkHealth() {
  setStatus("перевіряю…", "pending");
  try {
    const res = await fetch("/api/v1/health/", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    const data = await res.json();
    const ok = res.ok && data.status === "ok";
    setStatus(ok ? "сервер ok" : "сервер недоступний", ok ? "ok" : "error");
  } catch {
    setStatus("офлайн", "error");
  }
}

async function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  try {
    const registration = await navigator.serviceWorker.register("/sw.js", {
      scope: "/",
    });
    registration.addEventListener("updatefound", () => {
      console.info("Tandem Tutor: доступне оновлення застосунку");
    });
  } catch (error) {
    console.warn("Service worker не зареєстровано:", error);
  }
}

async function boot() {
  checkHealth();
  registerServiceWorker();
  showBoot();

  const me = await auth.restore();
  if (me) route(me);
  else showAuth();
}

boot();

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") checkHealth();
});
