import { copyText } from "../clipboard.js";
import { langName } from "../labels.js";

const COPY = {
  uk: {
    title: "Допомога з уроком", question: "Твоє запитання (необов’язково)",
    placeholder: "Наприклад, чому тут така форма слова?",
    copy: "Скопіювати запит для Gemini", copied: "Запит скопійовано. Встав його в Gemini.",
    manual: "Скопіюй готовий запит із поля нижче.", prompt: "Готовий запит для Gemini",
    defaultQuestion: "[Напиши тут своє запитання про граматику або переклад слова.]",
    instruction: (target, native) => `Допоможи мені з мовним уроком. Я вчу мову «${target}». Відповідай просто моєю рідною мовою «${native}». За потреби наведи короткий приклад з перекладом.`,
    hint: "Якщо запитання стосується вправи нижче, дай підказку або інший приклад, щоб я могла відповісти самостійно.",
    topic: "Тема уроку", grammar: "Граматика", words: "Слова уроку", exercise: "Поточна вправа", ask: "Моє запитання",
  },
  ka: {
    title: "დახმარება გაკვეთილში", question: "შენი შეკითხვა (არასავალდებულო)",
    placeholder: "მაგალითად, რატომ აქვს სიტყვას ეს ფორმა?",
    copy: "შეკითხვის კოპირება Gemini-სთვის", copied: "შეკითხვა დაკოპირდა. ჩასვი Gemini-ში.",
    manual: "მზა შეკითხვა ქვემოთ მოცემული ველიდან დააკოპირე.", prompt: "მზა შეკითხვა Gemini-სთვის",
    defaultQuestion: "[აქ დაწერე შეკითხვა გრამატიკაზე ან სიტყვის თარგმანზე.]",
    instruction: (target, native) => `დამეხმარე ენის გაკვეთილში. ენას ვსწავლობ — ${target}. მარტივად მიპასუხე ჩემს მშობლიურ ენაზე — ${native}. საჭიროების შემთხვევაში მოიყვანე მოკლე მაგალითი თარგმანით.`,
    hint: "თუ შეკითხვა ქვემოთ მოცემულ სავარჯიშოს ეხება, მომეცი მინიშნება ან სხვა მაგალითი, რომ პასუხი თავად მოვძებნო.",
    topic: "გაკვეთილის თემა", grammar: "გრამატიკა", words: "გაკვეთილის სიტყვები", exercise: "მიმდინარე სავარჯიშო", ask: "ჩემი შეკითხვა",
  },
  en: {
    title: "Lesson help", question: "Your question (optional)",
    placeholder: "For example, why does the word take this form?",
    copy: "Copy prompt for Gemini", copied: "Prompt copied. Paste it into Gemini.",
    manual: "Copy the prompt from the field below.", prompt: "Prompt for Gemini",
    defaultQuestion: "[Enter your grammar or translation question here.]",
    instruction: (target, native) => `Help me with my ${target} lesson. Explain in plain ${native}, my native language. Include a short example with a translation when useful.`,
    hint: "If I ask about the exercise below, give me a hint or a different example so I can answer it myself.",
    topic: "Lesson topic", grammar: "Grammar", words: "Lesson vocabulary", exercise: "Current exercise", ask: "My question",
  },
};

function promptText({ lesson, exercise }, locale, targetLang, question) {
  const t = COPY[locale];
  const grammar = lesson.grammar || {};
  const grammarLines = [
    grammar.title,
    grammar.explanation,
    ...(grammar.examples || []).slice(0, 3).map(({ target, native }) => [target, native].filter(Boolean).join(" — ")),
  ].filter(Boolean);
  const words = (lesson.vocabulary || [])
    .filter((word) => word.target)
    .map(({ target, native }) => [target, native].filter(Boolean).join(" — "));
  const topic = lesson.topic?.native || lesson.topic?.target;
  return [
    t.instruction(langName(targetLang, locale), langName(locale, locale)),
    exercise && t.hint,
    topic && `${t.topic}\n${topic}`,
    grammarLines.length && `${t.grammar}\n${grammarLines.join("\n")}`,
    words.length && `${t.words}\n${words.join("\n")}`,
    exercise && `${t.exercise}\n${exercise}`,
    `${t.ask}\n${question.trim() || t.defaultQuestion}`,
  ].filter(Boolean).join("\n\n");
}

export function renderLessonHelp({ locale, targetLang, getContext }) {
  const t = COPY[locale];
  const panel = document.createElement("details");
  panel.className = "card lesson-help";
  const heading = document.createElement("summary");
  heading.textContent = t.title;
  const contents = document.createElement("div");
  contents.className = "lesson-help__contents";
  const label = document.createElement("label");
  label.className = "field";
  const caption = document.createElement("span");
  caption.className = "field__label";
  caption.textContent = t.question;
  const question = document.createElement("textarea");
  question.className = "field__input";
  question.name = "gemini-question";
  question.rows = 2;
  question.placeholder = t.placeholder;
  label.append(caption, question);
  const button = document.createElement("button");
  button.className = "btn btn--ghost";
  button.type = "button";
  button.textContent = t.copy;
  const status = document.createElement("p");
  status.className = "muted lesson-help__status";
  status.setAttribute("role", "status");
  const manual = document.createElement("textarea");
  manual.className = "field__input";
  manual.setAttribute("aria-label", t.prompt);
  manual.rows = 6;
  manual.readOnly = true;
  manual.hidden = true;
  button.addEventListener("click", async () => {
    const prompt = promptText(getContext(), locale, targetLang, question.value);
    button.disabled = true;
    const copied = await copyText(prompt);
    button.disabled = false;
    status.textContent = copied ? t.copied : t.manual;
    manual.hidden = copied;
    manual.value = copied ? "" : prompt;
    if (!copied) {
      manual.focus();
      manual.select();
    }
  });
  contents.append(label, button, status, manual);
  panel.append(heading, contents);
  return panel;
}
