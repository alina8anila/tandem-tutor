/* Tandem Tutor — bootstrap SPA.
 * Визначає, який екран показати: auth або home (заглушка Етапу 1).
 */

import { auth } from "./api.js";
import { renderAuth } from "./screens/auth.js";
import { renderHome } from "./screens/home.js";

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

function showAuth() {
  show(renderAuth({ onSuccess: showHome }));
}

function showHome(user) {
  show(renderHome({ user, onLogout: showAuth }));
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
  if (me) showHome(me);
  else showAuth();
}

boot();

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") checkHealth();
});
