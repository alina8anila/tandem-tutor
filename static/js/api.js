/* Tandem Tutor — клієнт API.
 *
 * Токени:
 *  - access живе лише в пам'яті (не в localStorage);
 *  - refresh — у localStorage, щоб сесія пережила перезавантаження.
 * На 401 робимо рівно одну спробу оновити access і повторюємо запит.
 */

import { uiCopy } from "./ui-copy.js";

const API_BASE = "/api/v1";
const REFRESH_KEY = "tandem.refresh";

let accessToken = null;
let refreshInFlight = null;
let userId = null;
let offlineSession = false;
const PROFILE_KEY = "tandem.offline-profile";

function readOffline(key) {
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
}

function saveOffline(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Storage may be unavailable in private browsing.
  }
}

function rememberUser(user) {
  offlineSession = false;
  userId = user?.id ?? null;
  saveOffline(PROFILE_KEY, user);
  return user;
}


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
function refreshAccess({ propagateNetworkError = false } = {}) {
  const refresh = getRefreshToken();
  if (!refresh) return Promise.resolve(null);

  if (!refreshInFlight) {
    refreshInFlight = fetch(`${API_BASE}/auth/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ refresh }),
    })
      .then(async (response) => {
        if (getRefreshToken() !== refresh) return null;
        if (!response.ok) {
          if (response.status >= 500) throw new Error("refresh service unavailable");
          setRefreshToken(null);
          rememberUser(null);
          accessToken = null;
          return null;
        }
        const data = await response.json();
        if (getRefreshToken() !== refresh) return null;
        accessToken = data.access || null;
        // SimpleJWT з ротацією повертає новий refresh — зберігаємо його.
        if (data.refresh) setRefreshToken(data.refresh);
        return accessToken;
      })
      .catch((cause) => {
        if (propagateNetworkError) throw networkError(cause);
        return null;
      })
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
  const headers = {
    Accept: "application/json",
    "Accept-Language": document.documentElement.lang || "en",
  };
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
  return rememberUser(payload.user);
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
    if (!getRefreshToken()) return null;
    try {
      const token = await refreshAccess({ propagateNetworkError: true });
      return token ? rememberUser(await request("/me/")) : null;
    } catch (error) {
      const user = error.status === 0 && readOffline(PROFILE_KEY);
      if (!user) return null;
      userId = user.id;
      offlineSession = true;
      return user;
    }
  },

  async me() {
    const owner = userId;
    const user = await request("/me/");
    if (owner === userId) rememberUser(user);
    return user;
  },

  async deleteAccount(password) {
    const owner = userId;
    await request("/me/", { method: "DELETE", body: { password } });
    if (owner !== userId) return;
    accessToken = null;
    setRefreshToken(null);
    if (owner != null) {
      saveOffline(lessonCacheKey(), null);
      saveOffline(`tandem.vocabulary-deck.${owner}`, null);
      saveReviewQueue(owner, []);
    }
    rememberUser(null);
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
    if (userId != null) saveOffline(lessonCacheKey(), null);
    rememberUser(null);
  },
};

/** Анкета онбордингу (один крок, без ШІ). */
export const onboarding = {
  submitSurvey(fields) {
    return request("/onboarding/survey/", { method: "POST", body: fields }).then(rememberUser);
  },
};

/** Калібрувальний діалог, сесія живе на сервері. */
export const calibration = {
  start() {
    return request("/calibration/start/", { method: "POST" });
  },

  get(id) {
    return request(`/calibration/${id}/`);
  },

  /** answers — масив рядків; topics — окремий список для першого кроку. */
  async answer(id, answers, step, { revise = false, revision, topics } = {}) {
    const owner = userId;
    const body = { answers, step, revise, revision };
    if (topics) body.topics = topics;
    const result = await request(`/calibration/${id}/answer/`, { method: "POST", body });
    if (owner === userId && result.user?.id === owner) rememberUser(result.user);
    return result;
  },

  restart(id) {
    return request(`/calibration/${id}/restart/`, { method: "POST" });
  },
};

/** Уроки та тренажер. */
function lessonCacheKey() {
  return `tandem.offline-lesson.${userId}`;
}

async function readLesson(path, { id } = {}) {
  const owner = userId;
  const key = lessonCacheKey();
  function fromCache() {
    const lesson = readOffline(key);
    if (!lesson || lesson.is_solo || (id && lesson.id !== id)) {
      throw networkError();
    }
    return { lesson, offline: true };
  }

  if (owner != null && (offlineSession || !navigator.onLine)) return fromCache();
  try {
    const data = await request(path);
    if (owner != null && owner === userId && ["ready", "active"].includes(data.lesson?.status)) {
      saveOffline(key, data.lesson);
    } else if (owner != null && owner === userId) {
      const cached = readOffline(key);
      if (data.lesson?.status === "completed" && (!cached || cached.id === data.lesson.id)) {
        saveOffline(key, data.lesson);
      }
    }
    return data;
  } catch (error) {
    if (error.status !== 0 || owner == null || owner !== userId) throw error;
    return fromCache();
  }
}

export const lessons = {
  generate() {
    return request("/lessons/generate/", { method: "POST" });
  },

  current() {
    return readLesson("/lessons/current/");
  },

  get(id) {
    return readLesson(`/lessons/${id}/`, { id });
  },

  history(page = 1) {
    return request(`/lessons/history/?page=${page}`);
  },

  ready(id) {
    return updatePairLesson(id, "ready");
  },

  confirmMission(id) {
    return updatePairLesson(id, "mission/confirm");
  },

  async replay(id, practiceRound) {
    const owner = userId;
    const data = await request(`/lessons/${id}/replay/`, {
      method: "POST",
      body: { practice_round: practiceRound },
    });
    const key = lessonCacheKey();
    const cached = readOffline(key);
    if (owner != null && owner === userId && (data.lesson.status !== "completed" || !cached || cached.id === id)) {
      saveOffline(key, data.lesson);
    }
    return data;
  },

  async answer(id, drillId, answer, practiceRound) {
    const owner = userId;
    const result = await request(`/lessons/${id}/drills/${drillId}/answer/`, {
      method: "POST",
      body: { answer, practice_round: practiceRound },
    });
    const key = lessonCacheKey();
    const cached = readOffline(key);
    if (owner != null && owner === userId && cached?.id === id && (cached.practice_round || 1) === practiceRound) {
      saveOffline(key, {
        ...cached,
        progress: result.progress,
        attempts: result.attempts,
        training_completed: result.training_completed,
      });
    }
    return result;
  },
};

export const topicRequests = {
  get: () => request("/lesson-requests/"),
  save: (prompt) => request("/lesson-requests/", { method: "POST", body: { prompt } }),
  remove: (id) => request(`/lesson-requests/${id}/`, { method: "DELETE" }),
};

const reviewSync = new Map();

function reviewQueue(owner) {
  return readOffline(`tandem.vocabulary-reviews.${owner}`) || [];
}

function saveReviewQueue(owner, queue) {
  saveOffline(`tandem.vocabulary-reviews.${owner}`, queue.length ? queue : null);
}

async function sendReview(entry) {
  return request(`/vocabulary/${entry.id}/review/`, { method: "POST", body: entry.rating });
}

function removeCachedCard(owner, id) {
  const key = `tandem.vocabulary-deck.${owner}`;
  const deck = readOffline(key);
  if (!deck) return;
  const cards = deck.cards.filter((card) => card.id !== id);
  saveOffline(key, { ...deck, cards, count: cards.length });
}

function syncVocabularyReviews() {
  const owner = userId;
  if (owner == null || !navigator.onLine || offlineSession) return Promise.resolve(false);
  if (reviewSync.has(owner)) return reviewSync.get(owner);
  const sync = (async () => {
    while (owner === userId) {
      const entry = reviewQueue(owner)[0];
      if (!entry) return true;
      try {
        await sendReview(entry);
        removeCachedCard(owner, entry.id);
      } catch (error) {
        if (error.status !== 404 && !["vocabulary_not_due", "vocabulary_not_learning"].includes(error.data?.code)) {
          if (error.status === 0) return false;
          throw error;
        }
        removeCachedCard(owner, entry.id);
      }
      saveReviewQueue(owner, reviewQueue(owner).filter((item) => item.rating.review_id !== entry.rating.review_id));
    }
    return false;
  })().finally(() => reviewSync.delete(owner));
  reviewSync.set(owner, sync);
  return sync;
}

export const vocabulary = {
  async due() {
    const owner = userId;
    const key = `tandem.vocabulary-deck.${owner}`;
    const cached = () => {
      const data = owner == null ? null : readOffline(key);
      if (!data) throw networkError();
      const queued = new Set(reviewQueue(owner).map((entry) => entry.id));
      const cards = data.cards.filter((card) => !queued.has(card.id));
      return { ...data, cards, count: cards.length, next_learning_at: null, offline: true };
    };
    if (!navigator.onLine || offlineSession) return cached();
    try {
      if (!await syncVocabularyReviews()) return cached();
      const data = await request("/vocabulary/due/");
      if (owner != null && owner === userId) saveOffline(key, data);
      return data;
    } catch (error) {
      if (error.status !== 0) throw error;
      return cached();
    }
  },
  list(query) {
    return request(`/vocabulary/?${new URLSearchParams(query)}`);
  },
  add(fields) {
    return request("/vocabulary/", { method: "POST", body: fields });
  },
  update(id, fields) {
    return request(`/vocabulary/${id}/`, { method: "PATCH", body: fields });
  },
  remove(id) {
    return request(`/vocabulary/${id}/`, { method: "DELETE" });
  },
  syncReviews: syncVocabularyReviews,
  async review(id, result) {
    const owner = userId;
    const reviewId = crypto.randomUUID?.() || Array.from(crypto.getRandomValues(new Uint8Array(16)),
      (byte) => byte.toString(16).padStart(2, "0")).join("");
    const entry = { id, rating: { result, review_id: reviewId } };
    saveReviewQueue(owner, [...reviewQueue(owner), entry]);
    if (!reviewQueue(owner).some((item) => item.rating.review_id === entry.rating.review_id)) {
      if (!navigator.onLine || offlineSession) throw networkError();
      await sendReview(entry);
      removeCachedCard(owner, id);
      return { offline: false };
    }
    try {
      return { offline: !await syncVocabularyReviews() };
    } catch (error) {
      if (error.status >= 400 && error.status < 500 && error.status !== 429
          && error.data?.code !== "vocabulary_daily_limit" && reviewQueue(owner)[0]?.rating.review_id === entry.rating.review_id) {
        saveReviewQueue(owner, reviewQueue(owner).filter((item) => item.rating.review_id !== entry.rating.review_id));
      }
      throw error;
    }
  },
};

async function updatePairLesson(id, action) {
  const owner = userId;
  const data = await request(`/lessons/${id}/${action}/`, { method: "POST" });
  if (owner != null && owner === userId) {
    saveOffline(lessonCacheKey(), data.lesson);
  }
  return data;
}

/** Витягує людське повідомлення з помилки DRF. */
export function errorMessage(error) {
  const language = document.documentElement.lang || "en";
  const t = uiCopy(language).errors;
  if (!error || error.status === 0) return t.network;
  const data = error.data;
  if (data?.code && Object.hasOwn(t, data.code)) return t[data.code];
  if (error.status === 429) return t.throttled;
  if (language !== "en") {
    if (error.status === 401) return t.session;
    if (error.status === 404) return t.missing;
    return t.request;
  }
  if (!data) return t.request;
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
