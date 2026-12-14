import { errorMessage, vocabulary } from "../api.js";
import { localeFor } from "../ui-copy.js";

const COPY = {
  uk: {
    title: "Мій словник", home: "На головну", cards: "Флешкартки", list: "Список слів",
    start: "Почати повторення", due: (n) => `Карток на сьогодні: ${n}`, empty: "На сьогодні карток немає.",
    finished: "Повторення завершено", reveal: "Показати переклад", flip: "Торкнись картки, щоб перевернути",
    again: "Ще раз", hard: "Важко", good: "Добре", easy: "Легко", missing: "Переклад ще не додано",
    waiting: (time) => `Наступна картка о ${time}. Вона з’явиться автоматично.`,
    off: "Офлайн. Оцінки синхронізуються після підключення.", retry: "Спробувати ще",
    search: "Пошук у словнику", all: "Усі слова", known: "Знаю", learning: "Вчу", learned: "Засвоєно",
    emptyList: "Тут поки немає слів.", more: "Показати ще", add: "Додати слово",
    target: "Слово або фраза", native: "Переклад", roman: "Транскрипція", edit: "Редагувати", save: "Зберегти",
    state: "Статус", remove: "Видалити", removeConfirm: (word) => `Видалити «${word}» зі словника?`,
    loading: "Завантажую…", nextReview: (date) => `Наступне повторення: ${date}`,
    vocabulary_daily_limit: "На сьогодні вже повторено 20 різних карток.",
  },
  ka: {
    title: "ჩემი ლექსიკონი", home: "მთავარ გვერდზე", cards: "ბარათები", list: "სიტყვების სია",
    start: "გამეორების დაწყება", due: (n) => `დღევანდელი ბარათები: ${n}`, empty: "დღეს გასამეორებელი ბარათები არ არის.",
    finished: "გამეორება დასრულდა", reveal: "თარგმანის ნახვა", flip: "შეეხე ბარათს გადასაბრუნებლად",
    again: "კიდევ ერთხელ", hard: "რთულად", good: "კარგად", easy: "ადვილად", missing: "თარგმანი ჯერ დამატებული არ არის",
    delayUnits: { minute: "წთ", day: "დღე" },
    waiting: (time) => `შემდეგი ბარათი ${time}-ზე ავტომატურად გამოჩნდება.`,
    off: "ოფლაინში ხარ. შეფასებები კავშირის აღდგენის შემდეგ შეინახება.", retry: "სცადე ხელახლა",
    search: "ლექსიკონში ძიება", all: "ყველა სიტყვა", known: "ვიცი", learning: "ვსწავლობ", learned: "ვისწავლე",
    emptyList: "აქ ჯერ სიტყვები არ არის.", more: "მეტის ნახვა", add: "სიტყვის დამატება",
    target: "სიტყვა ან ფრაზა", native: "თარგმანი", roman: "ტრანსლიტერაცია", edit: "შეცვლა", save: "შენახვა",
    state: "სტატუსი", remove: "წაშლა", removeConfirm: (word) => `წავშალოთ „${word}“ ლექსიკონიდან?`,
    loading: "იტვირთება…", nextReview: (date) => `შემდეგი გამეორება: ${date}`,
    vocabulary_daily_limit: "დღეს უკვე გაიმეორე 20 განსხვავებული ბარათი.",
  },
  en: {
    title: "My vocabulary", home: "Home", cards: "Flashcards", list: "Word list",
    start: "Start reviewing", due: (n) => `Cards due today: ${n}`, empty: "No cards due today.",
    finished: "Review complete", reveal: "Show translation", flip: "Tap the card to flip it",
    again: "Again", hard: "Hard", good: "Good", easy: "Easy", missing: "Translation hasn’t been added yet",
    waiting: (time) => `The next card will appear automatically at ${time}.`,
    off: "Offline. Your ratings will sync when you reconnect.", retry: "Try again",
    search: "Search vocabulary", all: "All words", known: "Known", learning: "Learning", learned: "Learned",
    emptyList: "No words here yet.", more: "Show more", add: "Add a word",
    target: "Word or phrase", native: "Translation", roman: "Transliteration", edit: "Edit", save: "Save",
    state: "Status", remove: "Delete", removeConfirm: (word) => `Remove “${word}” from your vocabulary?`,
    loading: "Loading…", nextReview: (date) => `Next review: ${date}`,
    vocabulary_daily_limit: "You’ve reviewed 20 different cards today.",
  },
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(text, className, action) {
  const node = el("button", className, text);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

export function renderVocabulary({ user, onExit }) {
  const locale = localeFor(user.native_lang);
  const t = COPY[locale];
  const dateFormat = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  const timeFormat = new Intl.DateTimeFormat(locale, { timeStyle: "medium" });
  const screen = el("section", "screen vocabulary");
  const body = el("div", "vocabulary__body");
  const status = el("p", "muted vocabulary__message");
  status.setAttribute("role", "status");
  const offlineNotice = el("p", "notice notice--calm offline-vocabulary", t.off);
  const tabs = el("nav", "vocabulary__tabs");
  const reviews = button(t.cards, "btn btn--ghost", openDeck);
  const words = button(t.list, "btn btn--ghost", openList);
  tabs.append(reviews, words);
  screen.append(button(t.home, "btn btn--quiet vocabulary__home", onExit), el("h1", "", t.title), tabs, status, body);

  let mode = "";
  let savingVersion;
  let offline = false;
  let cards = [];
  let revealed = false;
  let completed = false;
  let sessionSize = 0;
  let rated = 0;
  let nextLearningAt = null;
  let refreshTimer;
  let viewVersion = 0;

  function select(view) {
    mode = view;
    viewVersion += 1;
    clearTimeout(refreshTimer);
    reviews.setAttribute("aria-pressed", String(view === "deck"));
    words.setAttribute("aria-pressed", String(view === "list"));
    status.textContent = "";
    body.replaceChildren();
  }

  function errorText(error) {
    return t[error.data?.code] || errorMessage(error);
  }

  async function openDeck() {
    select("deck");
    cards = [];
    nextLearningAt = null;
    revealed = completed = false;
    sessionSize = rated = 0;
    await loadDeck(true);
  }

  async function loadDeck(preview) {
    const version = viewVersion;
    clearTimeout(refreshTimer);
    status.textContent = t.loading;
    try {
      const data = await vocabulary.due();
      if (version !== viewVersion || !screen.isConnected) return;
      offline = Boolean(data.offline);
      cards = data.cards;
      nextLearningAt = data.next_learning_at;
      sessionSize = rated + cards.length;
      status.textContent = "";
      drawDeck(preview);
    } catch (error) {
      if (version !== viewVersion || !screen.isConnected) return;
      status.textContent = errorText(error);
      body.replaceChildren(button(t.retry, "btn btn--ghost", () => loadDeck(preview)));
    }
  }

  function formatDelay(seconds) {
    const [unit, divisor] = seconds >= 86400 ? ["day", 86400] : ["minute", 60];
    const value = seconds / divisor;
    const options = { maximumFractionDigits: 1 };
    if (t.delayUnits) {
      return `${new Intl.NumberFormat(locale, options).format(value)} ${t.delayUnits[unit]}`;
    }
    return new Intl.NumberFormat(locale, { ...options, style: "unit", unit, unitDisplay: "short" }).format(value);
  }

  function drawDeck(preview = false) {
    body.replaceChildren();
    if (offline) body.append(offlineNotice);
    const word = cards[0];
    if (!word) {
      if (nextLearningAt) {
        const due = new Date(nextLearningAt);
        status.textContent = t.waiting(timeFormat.format(due));
        clearTimeout(refreshTimer);
        refreshTimer = setTimeout(() => {
          if (mode === "deck" && screen.isConnected) loadDeck(preview);
        }, Math.max(1000, due.getTime() - Date.now() + 250));
      } else {
        body.append(el("section", "card", completed ? t.finished : t.empty));
      }
      return;
    }
    if (preview) {
      const card = el("section", "card vocabulary__body");
      card.append(el("h2", "", t.due(cards.length)), button(t.start, "btn btn--primary btn--wide", () => drawDeck()));
      body.append(card);
      return;
    }

    const progress = el("progress", "vocabulary__progress");
    progress.max = sessionSize;
    progress.value = rated;
    progress.setAttribute("aria-label", t.cards);
    const card = button("", "flashcard", () => {
      if (savingVersion === viewVersion) return;
      revealed = !revealed;
      drawDeck();
      if (revealed) body.querySelector(".flashcard")?.focus({ preventScroll: true });
    });
    card.setAttribute("aria-pressed", String(revealed));
    const term = el("span", "flashcard__term", word.word_target);
    term.lang = user.target_lang;
    card.append(term);
    if (revealed) {
      card.append(el("span", "flashcard__translation", word.word_native || t.missing));
      if (word.transliteration) card.append(el("span", "example__translit", word.transliteration));
    } else {
      card.append(el("span", "muted", t.flip));
    }
    body.append(progress, card);
    if (revealed) {
      const actions = el("div", "vocabulary__ratings");
      for (const result of ["again", "hard", "good", "easy"]) {
        const rate = button(t[result], `btn btn--${result === "good" ? "primary" : "ghost"}`, () => rateCard(result));
        const delay = word.rating_delays?.[result];
        if (delay) rate.append(el("span", "vocabulary__rating-delay", formatDelay(delay)));
        rate.disabled = savingVersion === viewVersion;
        actions.append(rate);
      }
      body.append(actions);
    } else {
      body.append(button(t.reveal, "btn btn--primary btn--wide", () => card.click()));
    }
  }

  async function rateCard(result) {
    if (savingVersion === viewVersion || !revealed) return;
    const version = viewVersion;
    savingVersion = version;
    const word = cards[0];
    let refresh = false;
    status.textContent = "";
    drawDeck();
    try {
      const saved = await vocabulary.review(word.id, result);
      if (version !== viewVersion || !screen.isConnected) return;
      offline = saved.offline;
      cards.shift();
      rated += 1;
      revealed = false;
      completed = true;
      refresh = !cards.length && !offline;
      if (offline) nextLearningAt = null;
    } catch (error) {
      if (version === viewVersion) status.textContent = errorText(error);
    } finally {
      if (savingVersion === version) savingVersion = undefined;
      if (version === viewVersion && screen.isConnected) {
        if (refresh) await loadDeck(false);
        else drawDeck();
      }
    }
  }

  function field(label, value, name, required = false) {
    const wrapper = el("label", "field");
    const input = el("input", "field__input");
    input.name = name;
    input.maxLength = 200;
    input.value = value || "";
    input.required = required;
    wrapper.append(el("span", "field__label", label), input);
    return wrapper;
  }

  function editor(word, onSave) {
    const form = el("form", "vocabulary__editor");
    if (!word) form.append(field(t.target, "", "word_target", true));
    form.append(field(t.native, word?.word_native, "word_native"), field(t.roman, word?.transliteration, "transliteration"));
    if (word) {
      const label = el("label", "field");
      const select = el("select", "field__input");
      select.name = "status";
      for (const state of ["learning", "known", "learned"]) {
        const option = el("option", "", t[state]);
        option.value = state;
        select.append(option);
      }
      select.value = word.status;
      label.append(el("span", "field__label", t.state), select);
      form.append(label);
    }
    const save = el("button", "btn btn--primary", t.save);
    save.type = "submit";
    const message = el("p", "muted vocabulary__message");
    message.setAttribute("role", "status");
    form.append(save, message);
    if (word) {
      const remove = button(t.remove, "btn btn--quiet", async () => {
        if (save.disabled || !window.confirm(t.removeConfirm(word.word_target))) return;
        remove.disabled = save.disabled = true;
        try {
          await vocabulary.remove(word.id);
          if (form.isConnected) onSave();
        } catch (error) {
          message.textContent = errorText(error);
        } finally {
          remove.disabled = save.disabled = false;
        }
      });
      form.append(remove);
    }
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      save.disabled = true;
      message.textContent = "";
      try {
        const data = Object.fromEntries(new FormData(form));
        if (word) await vocabulary.update(word.id, data);
        else await vocabulary.add(data);
        if (form.isConnected) onSave();
      } catch (error) {
        message.textContent = errorText(error);
      } finally {
        save.disabled = false;
      }
    });
    return form;
  }

  function openList() {
    select("list");
    const add = el("details", "card");
    add.append(el("summary", "", t.add), editor(null, () => openList()));
    const search = el("form", "vocabulary__filters");
    const query = el("input", "field__input");
    query.type = "search";
    query.placeholder = t.search;
    query.setAttribute("aria-label", t.search);
    const filter = el("select", "field__input");
    filter.setAttribute("aria-label", t.list);
    for (const state of ["all", "learning", "known", "learned"]) {
      const option = el("option", "", t[state]);
      option.value = state === "all" ? "" : state;
      filter.append(option);
    }
    const submit = el("button", "btn btn--ghost", t.search);
    submit.type = "submit";
    search.append(query, filter, submit);
    const results = el("div", "vocabulary__body");
    const more = button(t.more, "btn btn--ghost btn--wide", () => load(page + 1));
    more.hidden = true;
    body.append(add, search, results, more);
    let page = 0;
    let token = 0;

    async function load(next = 1) {
      const current = ++token;
      status.textContent = t.loading;
      more.disabled = true;
      try {
        const data = await vocabulary.list({ page: next, status: filter.value, q: query.value.trim() });
        if (current !== token || !results.isConnected) return;
        if (next === 1) results.replaceChildren();
        for (const word of data.results) {
          const item = el("details", "card");
          const summary = el("summary", "vocabulary__item");
          const term = el("strong", "", word.word_target);
          term.lang = user.target_lang;
          summary.append(term, el("span", "muted", word.word_native || t.missing), el("small", "muted", t[word.status]));
          item.append(summary);
          if (word.next_review_at) item.append(el("p", "muted", t.nextReview(dateFormat.format(new Date(word.next_review_at)))));
          item.append(editor(word, () => load(1)));
          results.append(item);
        }
        status.textContent = results.childElementCount ? "" : t.emptyList;
        page = next;
        more.hidden = !data.next;
      } catch (error) {
        if (current === token && results.isConnected) status.textContent = errorText(error);
      } finally {
        if (current === token) more.disabled = false;
      }
    }
    search.addEventListener("submit", (event) => {
      event.preventDefault();
      load(1);
    });
    filter.addEventListener("change", () => load(1));
    load();
  }

  openDeck();
  return screen;
}

export function vocabularyLink(user, onOpen) {
  const t = COPY[localeFor(user.native_lang)];
  const link = button(t.title, "btn btn--ghost btn--wide", onOpen);
  vocabulary.due().then((data) => {
    link.textContent = `${t.title} · ${t.due(data.count)}`;
  }).catch(() => {});
  return link;
}
