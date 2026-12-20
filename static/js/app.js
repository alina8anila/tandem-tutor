/* Tandem Tutor — bootstrap SPA.
 * Після відновлення сесії показує потрібний екран за `next_screen`:
 * survey → calibration → home.
 */

import { auth } from "./api.js";
import { localeFor, uiCopy } from "./ui-copy.js";
import { renderAuth } from "./screens/auth.js";
import { renderCalibration } from "./screens/calibration.js";
import { renderHome } from "./screens/home.js";
import { renderLesson } from "./screens/lesson.js";
import { renderProfile } from "./screens/profile.js";
import { renderResult } from "./screens/result.js";
import { renderSurvey } from "./screens/survey.js";
import { renderVocabulary } from "./screens/vocabulary.js";

const root = document.getElementById("app-root");
const statusEl = document.getElementById("server-status");

let currentUser = null;
const lessonPath = /^\/lesson\/([0-9a-f-]{36})\/$/i;

let healthStatus = "pending";

function setStatus(status) {
  healthStatus = status;
  if (!statusEl) return;
  statusEl.textContent = uiCopy(document.documentElement.lang).health[status];
  statusEl.className = `status status--${status === "offline" ? "error" : status}`;
}

function setLanguage(user) {
  document.documentElement.lang = localeFor(user?.native_lang);
  setStatus(healthStatus);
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
    <p class="muted">Restoring your session…</p>
  `;
  show(node);
}

function showSurvey(user) {
  setLanguage(user);
  show(
    renderSurvey({
      user,
      onDone: (updated) => route(updated),
    })
  );
}

function showCalibration(user) {
  setLanguage(user);
  show(
    renderCalibration({
      user,
      onComplete: ({ user: updated, session }) => {
        showResult(updated || user, session);
      },
    })
  );
}

function showResult(user, session) {
  setLanguage(user);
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
  setLanguage(user);
  currentUser = user;
  if (location.pathname !== "/") history.replaceState(null, "", "/");
  show(
    renderHome({
      user,
      onProfile: () => {
        history.pushState(null, "", "/profile/");
        showProfile(user);
      },
      onVocabulary: () => {
        history.pushState(null, "", "/vocabulary/");
        showVocabulary(user);
      },
      onOpenLesson: (id) => {
        history.pushState(null, "", `/lesson/${id}/`);
        showLesson(user, id);
      },
    })
  );
}

function showProfile(user) {
  setLanguage(user);
  show(renderProfile({
    user,
    onUpdate: (updated) => { currentUser = updated; },
    onExit: showHome,
    onLogout: showAuth,
    onRecalibrate: showCalibration,
  }));
}

function showLesson(user, lessonId) {
  setLanguage(user);
  show(renderLesson({ lessonId, nativeLang: user.native_lang, targetLang: user.target_lang, onExit: () => showHome(user) }));
}

function showVocabulary(user) {
  setLanguage(user);
  show(renderVocabulary({ user, onExit: () => showHome(user) }));
}

function route(user) {
  currentUser = user;
  if (!user) {
    showAuth();
    return;
  }
  if (user.next_screen === "survey") {
    showSurvey(user);
  } else if (user.next_screen === "calibration") {
    showCalibration(user);
  } else {
    const match = location.pathname.match(lessonPath);
    if (match) showLesson(user, match[1]);
    else if (location.pathname === "/profile/") showProfile(user);
    else if (location.pathname === "/vocabulary/") showVocabulary(user);
    else showHome(user);
  }
}

function showAuth() {
  currentUser = null;
  setLanguage(null);
  if (location.pathname !== "/") history.replaceState(null, "", "/");
  show(renderAuth({ onSuccess: route }));
}

async function checkHealth() {
  setStatus("pending");
  try {
    const res = await fetch("/api/v1/health/", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    const data = await res.json();
    const ok = res.ok && data.status === "ok";
    setStatus(ok ? "ok" : "error");
  } catch {
    setStatus("offline");
  }
}

async function boot() {
  checkHealth();
  showBoot();

  const me = await auth.restore();
  if (me) route(me);
  else showAuth();
}

boot();

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") checkHealth();
});

window.addEventListener("popstate", () => route(currentUser));

window.addEventListener("online", async () => {
  checkHealth();
  if (!document.querySelector(".offline-lesson, .offline-vocabulary")) return;
  const me = await auth.restore();
  if (me && document.querySelector(".offline-lesson, .offline-vocabulary")) route(me);
});
