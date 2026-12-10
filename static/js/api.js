/* Tandem Tutor — клієнт API.
 *
 * Токени:
 *  - access живе лише в пам'яті (не в localStorage);
 *  - refresh — у localStorage, щоб сесія пережила перезавантаження.
 * На 401 робимо рівно одну спробу оновити access і повторюємо запит.
 */

const API_BASE = "/api/v1";
const REFRESH_KEY = "tandem.refresh";

let accessToken = null;
let refreshInFlight = null;

function getRefreshToken() {
  return localStorage.getItem(REFRESH_KEY);
}

function setRefreshToken(token) {
  if (token) localStorage.setItem(REFRESH_KEY, token);
  else localStorage.removeItem(REFRESH_KEY);
}

function networkError(cause) {
  const error = new Error("network");
  error.status = 0;
  error.cause = cause;
  return error;
}

async function readBody(response) {
  if (response.status === 204) return null;
  const type = response.headers.get("content-type") || "";
  if (!type.includes("application/json")) return null;
  return response.json().catch(() => null);
}

/** Оновлює access за refresh. Повертає новий access або null. */
function refreshAccess() {
  const refresh = getRefreshToken();
  if (!refresh) return Promise.resolve(null);

  if (!refreshInFlight) {
    refreshInFlight = fetch(`${API_BASE}/auth/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ refresh }),
    })
      .then(async (response) => {
        if (!response.ok) {
          setRefreshToken(null);
          accessToken = null;
          return null;
        }
        const data = await response.json();
        accessToken = data.access || null;
        // SimpleJWT з ротацією повертає новий refresh — зберігаємо його.
        if (data.refresh) setRefreshToken(data.refresh);
        return accessToken;
      })
      .catch(() => null)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

/**
 * Запит до API.
 * @param {string} path шлях після /api/v1, напр. "/me/"
 */
export async function request(path, { method = "GET", body, retry = true } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (cause) {
    throw networkError(cause);
  }

  if (response.status === 401 && retry && getRefreshToken()) {
    const token = await refreshAccess();
    if (token) return request(path, { method, body, retry: false });
  }

  const data = await readBody(response);
  if (!response.ok) {
    const error = new Error("request_failed");
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

function applySession(payload) {
  accessToken = payload.access || null;
  setRefreshToken(payload.refresh || null);
  return payload.user;
}

export const auth = {
  async register(fields) {
    const data = await request("/auth/register/", {
      method: "POST",
      body: fields,
      retry: false,
    });
    return applySession(data);
  },

  async login(username, password) {
    const data = await request("/auth/login/", {
      method: "POST",
      body: { username, password },
      retry: false,
    });
    return applySession(data);
  },

  /** Відновлює сесію після перезавантаження. Повертає user або null. */
  async restore() {
    const token = await refreshAccess();
    if (!token) return null;
    try {
      return await request("/me/");
    } catch {
      return null;
    }
  },

  me() {
    return request("/me/");
  },

  async logout() {
    const refresh = getRefreshToken();
    if (refresh) {
      try {
        await request("/auth/logout/", {
          method: "POST",
          body: { refresh },
          retry: false,
        });
      } catch {
        // локальну сесію все одно чистимо
      }
    }
    accessToken = null;
    setRefreshToken(null);
  },
};

/** Анкета онбордингу (один крок, без ШІ). */
export const onboarding = {
  submitSurvey(fields) {
    return request("/onboarding/survey/", { method: "POST", body: fields });
  },
};

/** Калібрувальний діалог (3 кроки, сесія живе на сервері). */
export const calibration = {
  start() {
    return request("/calibration/start/", { method: "POST" });
  },

  get(id) {
    return request(`/calibration/${id}/`);
  },

  /** answers — масив рядків; довжина залежить від кроку. */
  answer(id, answers) {
    return request(`/calibration/${id}/answer/`, {
      method: "POST",
      body: { answers },
    });
  },

  restart(id) {
    return request(`/calibration/${id}/restart/`, { method: "POST" });
  },
};

/** Витягує людське повідомлення з помилки DRF. */
export function errorMessage(error) {
  if (!error || error.status === 0) return "Немає зв'язку з сервером";
  const data = error.data;
  if (!data) return "Не вдалося виконати запит";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  if (Array.isArray(data)) return data.join(" ");
  return Object.entries(data)
    .map(([key, value]) => {
      const text = Array.isArray(value) ? value.join(" ") : String(value);
      return key === "non_field_errors" ? text : `${key}: ${text}`;
    })
    .join("\n");
}
