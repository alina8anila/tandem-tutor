/* Tandem Tutor — bootstrap фронтенду. Поки лише статус і service worker. */

const statusEl = document.getElementById("server-status");
const dbEl = document.getElementById("db-status");

async function checkHealth() {
  try {
    const res = await fetch("/api/v1/health/", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    const data = await res.json();
    const ok = res.ok && data.status === "ok";

    statusEl.textContent = ok ? "сервер ok" : "сервер недоступний";
    statusEl.className = `status ${ok ? "status--ok" : "status--error"}`;
    dbEl.textContent = data.db === "ok" ? "ok" : "помилка";
  } catch {
    statusEl.textContent = "офлайн";
    statusEl.className = "status status--error";
    dbEl.textContent = "—";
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

checkHealth();
registerServiceWorker();

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") checkHealth();
});
