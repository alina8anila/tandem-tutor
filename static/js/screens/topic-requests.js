import { errorMessage, topicRequests } from "../api.js";
import { lessonCopy } from "../lesson-copy.js";
import { localeFor } from "../ui-copy.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function renderTopicRequests(nativeLang) {
  const t = lessonCopy[localeFor(nativeLang)];
  const node = el("section", "card topic-requests");
  const info = el("div", "topic-requests__info");
  const suggestions = el("div", "topic-requests__suggestions");
  const form = el("form", "topic-requests__form");
  const label = el("label", "field");
  const input = el("input", "field__input");
  input.maxLength = 120;
  input.required = true;
  input.placeholder = t.topicPlaceholder;
  label.append(el("span", "field__label", t.topicLabel), input);
  const save = el("button", "btn btn--primary", t.saveTopic);
  save.type = "submit";
  const remove = el("button", "btn btn--quiet", t.removeTopic);
  remove.type = "button";
  const actions = el("div", "topic-requests__actions");
  actions.append(save, remove);
  form.append(label, actions);
  const status = el("p", "muted topic-requests__status");
  status.setAttribute("role", "status");
  node.append(el("h2", "", t.nextTopic), info, suggestions, form, status);
  let state = {};
  let busy = false;
  let revision = 0;

  function renderInfo() {
    info.replaceChildren();
    const chooser = state.theme_chooser;
    if (chooser) {
      info.append(el("p", "muted", chooser.is_me ? t.chooserMe : t.chooserPartner(chooser.name)));
      if (!chooser.is_me) info.append(el("p", "muted", t.topicFallback));
    }
    if (state.partner_request) {
      info.append(el("p", "", t.topicOther(state.partner_request.name, state.partner_request.prompt)));
    }
    if (state.last_declined && !state.next_lesson_request) {
      info.append(el("p", "muted", t.topicDeclined(state.last_declined.prompt)));
    }
    remove.hidden = !state.next_lesson_request;
  }

  function renderSuggestions() {
    suggestions.replaceChildren();
    if (!state.suggestions?.length) return;
    suggestions.append(el("h3", "", t.topicForYou));
    const list = el("ul", "topic-requests__choices");
    for (const item of state.suggestions) {
      const row = el("li");
      const choice = el("button", "btn btn--ghost", item.text);
      choice.type = "button";
      choice.addEventListener("click", () => {
        input.value = item.text;
        input.focus();
      });
      row.append(choice, el("small", "muted", t.topicSuggestionReasons[item.reason]));
      list.append(row);
    }
    suggestions.append(list);
  }

  function sync(data) {
    if (busy || !data || !("next_lesson_request" in data)) return;
    const previous = state.next_lesson_request?.prompt || "";
    const next = data.next_lesson_request?.prompt || "";
    if (input.value === previous) input.value = next;
    state = { ...state, ...data };
    renderInfo();
    if ("suggestions" in data) renderSuggestions();
  }

  async function refresh() {
    const requestRevision = revision;
    try {
      const data = await topicRequests.get();
      if (revision === requestRevision) {
        sync(data);
        status.textContent = "";
      }
    } catch (error) {
      if (revision === requestRevision) status.textContent = errorMessage(error);
    }
  }

  async function change(action) {
    if (busy) return;
    busy = true;
    revision += 1;
    input.disabled = save.disabled = remove.disabled = true;
    status.textContent = t.saving;
    try {
      const data = await action();
      busy = false;
      input.value = data.next_lesson_request?.prompt || "";
      sync(data);
      status.textContent = "";
    } catch (error) {
      status.textContent = errorMessage(error);
    } finally {
      busy = false;
      input.disabled = save.disabled = remove.disabled = false;
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const prompt = input.value.trim().replace(/\s+/g, " ");
    if (!prompt) return;
    if (prompt === state.next_lesson_request?.prompt) {
      status.textContent = t.topicAlreadySaved;
      return;
    }
    change(() => topicRequests.save(prompt));
  });
  remove.addEventListener("click", () => {
    const id = state.next_lesson_request?.id;
    if (id != null) change(async () => {
      await topicRequests.remove(id);
      return topicRequests.get();
    });
  });
  renderInfo();
  refresh();
  return { node, sync };
}
