/** The interface in Macedonian, Albanian and English.
 *
 *  docs/PRODUCT_DIRECTION.md gap D: an Albanian-speaking party is a
 *  natural Defence client and will not use an English dashboard. The
 *  note said to do this once the frontend was one screen rather than
 *  five persona workspaces, because translating five of everything is
 *  five times the work and four of them were about to be deleted.
 *  That happened on 27 November; this is the "then".
 *
 *  What is translated and what is not
 *  ----------------------------------
 *  The chrome: navigation, labels, buttons, empty states, the status
 *  line. Everything the frontend owns the words of.
 *
 *  Not the prose the server writes -- chat answers, the weekly brief,
 *  precedent findings. Those are generated from Macedonian articles
 *  and carry citations; running them through a lookup table would
 *  produce English sentences with Macedonian quotes in them, which is
 *  worse than either language alone. Making the server answer in the
 *  client's language is a prompt and a model, not a dictionary, and
 *  it is a separate piece of work.
 *
 *  Who wrote these
 *  ---------------
 *  Claude, not a native speaker. They are good enough for a product
 *  somebody can use in their own language and they have not been
 *  reviewed. `pytest tests/test_translations.py` fails if a key is
 *  missing from a language, if a placeholder was lost in translation,
 *  or if a language is still English -- so a gap is visible rather
 *  than silently falling back. It cannot check that a translation is
 *  any good; only a Macedonian or Albanian speaker can.
 */

export const LANGUAGES = ["en", "mk", "sq"] as const;
export type Language = (typeof LANGUAGES)[number];

export const LANGUAGE_NAMES: Record<Language, string> = {
  en: "English",
  mk: "Македонски",
  sq: "Shqip",
};

/** A string, or its singular and plural forms.
 *
 *  Plural category comes from Intl.PluralRules for the active
 *  language rather than from `n === 1`: Macedonian puts 21 and 101 in
 *  the same category as 1, and hard-coding English rules would print
 *  "21 спомнувања" where "21 спомнување" is correct.
 */
type Phrase = string | { one: string; other: string };

type Dictionary = Record<string, Phrase>;

const en: Dictionary = {
  "nav.dashboard": "My dashboard",
  "nav.explore": "Explore",
  "nav.news": "News",
  "nav.entities": "People & orgs",
  "nav.stories": "Story spread",
  "nav.trends": "Trends",
  "nav.alerts": "Alerts",
  "nav.cases": "Cases & briefs",
  "nav.signOut": "Sign out",
  "nav.client": "Client",

  "desk.intro": "Ask about {name} and the answer comes from stored articles, with the sources beside it.",
  "desk.introNoName": "Ask about this account and the answer comes from stored articles, with the sources beside it.",
  "desk.placeholder": "Ask about coverage, a claim, or what to say",
  "desk.ask": "Ask",
  "desk.searching": "Searching stored articles…",
  "desk.newConversation": "New conversation",
  "desk.conversation": "Conversation",
  "desk.noMatch": "No stored article matched closely enough to answer from, so nothing was written.",

  "starter.week": "What has been said about me this week?",
  "starter.behind": "What is behind {label}?",
  "starter.outlets": "Which outlets are driving {label}?",
  "starter.before": "Has this come up before?",

  "status.mentions": { one: "{count} mention", other: "{count} mentions" },
  "status.ofWatched": " of {watched}",
  "status.inDays": " in {days} days",
  "status.nothingNew": "nothing new{watched} in {days} days",
  "status.withAttack": { one: "{count} with attack language", other: "{count} with attack language" },
  "status.speakerNamed": ", speaker named",
  "status.speakerUnknown": ", speaker not established",
  "status.awaitingReview": " ({count} awaiting review)",
  "status.briefReady": "brief ready: {headline}",
  "status.and": " and {count} more",

  "rail.count": { one: "{count} source behind this answer", other: "{count} sources behind this answer" },
  "rail.empty": "Sources appear here once you ask something.",
  "rail.open": "Open",
  "rail.portal": "Portal",

  "cases.today": "Today's brief",
  "cases.cases": "Cases",
  "cases.saved": "Saved briefs",
  "cases.noCases": "No cases yet. Save a finding from Alerts to open one.",
  "cases.noSaved": "Nothing saved yet. An answer you ask for on the dashboard is saved here.",
  "cases.loadingCases": "Loading your cases…",
  "cases.loadingSaved": "Loading saved briefs…",
  "cases.casesFailed": "Could not load your cases. This does not mean you have none — it means we could not check.",
  "cases.savedFailed": "Could not load your saved briefs. This does not mean you have none — it means we could not check.",
  "cases.export": "Export as PDF",
  "cases.exportOne": "Export",
  "cases.open": "Open",

  "alerts.needsAttention": "Needs attention",

  "common.loading": "Loading the mentions and sources permitted for this account…",
  "common.language": "Language",
};

const mk: Dictionary = {
  "nav.dashboard": "Мојата табла",
  "nav.explore": "Истражување",
  "nav.news": "Вести",
  "nav.entities": "Луѓе и институции",
  "nav.stories": "Опфат на приказни",
  "nav.trends": "Трендови",
  "nav.alerts": "Предупредувања",
  "nav.cases": "Случаи и брифови",
  "nav.signOut": "Одјава",
  "nav.client": "Клиент",

  "desk.intro": "Прашајте за {name} и одговорот доаѓа од зачуваните статии, со изворите покрај него.",
  "desk.introNoName": "Прашајте за оваа сметка и одговорот доаѓа од зачуваните статии, со изворите покрај него.",
  "desk.placeholder": "Прашајте за покриеноста, за тврдење или што да кажете",
  "desk.ask": "Прашај",
  "desk.searching": "Пребарување на зачуваните статии…",
  "desk.newConversation": "Нов разговор",
  "desk.conversation": "Разговор",
  "desk.noMatch": "Ниту една зачувана статија не се совпадна доволно блиску за да се одговори, па ништо не е напишано.",

  "starter.week": "Што е кажано за мене оваа недела?",
  "starter.behind": "Што стои зад {label}?",
  "starter.outlets": "Кои портали го движат {label}?",
  "starter.before": "Дали ова се случило порано?",

  "status.mentions": { one: "{count} спомнување", other: "{count} спомнувања" },
  "status.ofWatched": " за {watched}",
  "status.inDays": " во {days} дена",
  "status.nothingNew": "ништо ново{watched} во {days} дена",
  "status.withAttack": { one: "{count} со напаѓачки јазик", other: "{count} со напаѓачки јазик" },
  "status.speakerNamed": ", говорникот е именуван",
  "status.speakerUnknown": ", говорникот не е утврден",
  "status.awaitingReview": " ({count} чекаат проверка)",
  "status.briefReady": "брифот е готов: {headline}",
  "status.and": " и уште {count}",

  "rail.count": { one: "{count} извор зад овој одговор", other: "{count} извори зад овој одговор" },
  "rail.empty": "Изворите се појавуваат овде штом ќе прашате нешто.",
  "rail.open": "Отвори",
  "rail.portal": "Портал",

  "cases.today": "Денешниот бриф",
  "cases.cases": "Случаи",
  "cases.saved": "Зачувани брифови",
  "cases.noCases": "Сè уште нема случаи. Зачувајте наод од Предупредувања за да отворите еден.",
  "cases.noSaved": "Сè уште нема зачувано ништо. Одговорот што ќе го побарате на таблата се зачувува овде.",
  "cases.loadingCases": "Се вчитуваат вашите случаи…",
  "cases.loadingSaved": "Се вчитуваат зачуваните брифови…",
  "cases.casesFailed": "Не можевме да ги вчитаме вашите случаи. Тоа не значи дека немате — значи дека не можевме да провериме.",
  "cases.savedFailed": "Не можевме да ги вчитаме зачуваните брифови. Тоа не значи дека немате — значи дека не можевме да провериме.",
  "cases.export": "Извези како PDF",
  "cases.exportOne": "Извези",
  "cases.open": "Отвори",

  "alerts.needsAttention": "Бара внимание",

  "common.loading": "Се вчитуваат спомнувањата и изворите дозволени за оваа сметка…",
  "common.language": "Јазик",
};

const sq: Dictionary = {
  "nav.dashboard": "Paneli im",
  "nav.explore": "Eksploro",
  "nav.news": "Lajme",
  "nav.entities": "Persona dhe institucione",
  "nav.stories": "Shtrirja e lajmeve",
  "nav.trends": "Tendencat",
  "nav.alerts": "Njoftimet",
  "nav.cases": "Rastet dhe raportet",
  "nav.signOut": "Dilni",
  "nav.client": "Klienti",

  "desk.intro": "Pyetni për {name} dhe përgjigjja vjen nga artikujt e ruajtur, me burimet pranë saj.",
  "desk.introNoName": "Pyetni për këtë llogari dhe përgjigjja vjen nga artikujt e ruajtur, me burimet pranë saj.",
  "desk.placeholder": "Pyetni për mbulimin, për një pretendim, ose çfarë të thoni",
  "desk.ask": "Pyet",
  "desk.searching": "Po kërkohet në artikujt e ruajtur…",
  "desk.newConversation": "Bisedë e re",
  "desk.conversation": "Bisedë",
  "desk.noMatch": "Asnjë artikull i ruajtur nuk përputhej mjaftueshëm për t'u përgjigjur, prandaj nuk u shkrua asgjë.",

  "starter.week": "Çfarë është thënë për mua këtë javë?",
  "starter.behind": "Çfarë qëndron pas {label}?",
  "starter.outlets": "Cilat portale e nxisin {label}?",
  "starter.before": "A ka ndodhur kjo më parë?",

  "status.mentions": { one: "{count} përmendje", other: "{count} përmendje" },
  "status.ofWatched": " për {watched}",
  "status.inDays": " në {days} ditë",
  "status.nothingNew": "asgjë e re{watched} në {days} ditë",
  "status.withAttack": { one: "{count} me gjuhë sulmuese", other: "{count} me gjuhë sulmuese" },
  "status.speakerNamed": ", folësi është emëruar",
  "status.speakerUnknown": ", folësi nuk është përcaktuar",
  "status.awaitingReview": " ({count} presin shqyrtim)",
  "status.briefReady": "raporti është gati: {headline}",
  "status.and": " dhe {count} të tjera",

  "rail.count": { one: "{count} burim pas kësaj përgjigjeje", other: "{count} burime pas kësaj përgjigjeje" },
  "rail.empty": "Burimet shfaqen këtu sapo të pyesni diçka.",
  "rail.open": "Hap",
  "rail.portal": "Portali",

  "cases.today": "Raporti i sotëm",
  "cases.cases": "Rastet",
  "cases.saved": "Raportet e ruajtura",
  "cases.noCases": "Ende nuk ka raste. Ruani një gjetje nga Njoftimet për të hapur një.",
  "cases.noSaved": "Ende nuk është ruajtur asgjë. Përgjigjja që kërkoni në panel ruhet këtu.",
  "cases.loadingCases": "Po ngarkohen rastet tuaja…",
  "cases.loadingSaved": "Po ngarkohen raportet e ruajtura…",
  "cases.casesFailed": "Nuk arritëm t'i ngarkojmë rastet tuaja. Kjo nuk do të thotë se nuk keni — do të thotë se nuk mundëm të kontrollojmë.",
  "cases.savedFailed": "Nuk arritëm t'i ngarkojmë raportet e ruajtura. Kjo nuk do të thotë se nuk keni — do të thotë se nuk mundëm të kontrollojmë.",
  "cases.export": "Eksporto si PDF",
  "cases.exportOne": "Eksporto",
  "cases.open": "Hap",

  "alerts.needsAttention": "Kërkon vëmendje",

  "common.loading": "Po ngarkohen përmendjet dhe burimet e lejuara për këtë llogari…",
  "common.language": "Gjuha",
};

const DICTIONARIES: Record<Language, Dictionary> = { en, mk, sq };

export function isLanguage(value: unknown): value is Language {
  return typeof value === "string" && (LANGUAGES as readonly string[]).includes(value);
}

function plural(language: Language, count: number): "one" | "other" {
  try {
    return new Intl.PluralRules(language).select(count) === "one" ? "one" : "other";
  } catch {
    return count === 1 ? "one" : "other";
  }
}

/** Look a phrase up and fill its placeholders.
 *
 *  A missing key falls back to English rather than rendering the key
 *  itself: a reader who sees "status.mentions" learns nothing, and a
 *  reader who sees English at least learns what the number means.
 *  tests/test_translations.py fails on the gap so it does not stay.
 */
export function translate(
  language: Language,
  key: string,
  vars: Record<string, string | number> = {},
): string {
  const phrase = DICTIONARIES[language]?.[key] ?? DICTIONARIES.en[key];
  if (phrase === undefined) return key;
  const text = typeof phrase === "string"
    ? phrase
    : phrase[plural(language, Number(vars.count ?? 0))];
  return text.replace(/\{(\w+)\}/g, (whole, name: string) =>
    name in vars ? String(vars[name]) : whole,
  );
}

/* Dates in the reader's own language, without trusting Intl to know it.
 *
 * The status line opens with the weekday, so an English "Saturday" is
 * the first thing a Macedonian reader sees. Intl was the obvious way
 * to do this and it silently did not: a Chrome built with small ICU
 * answers `supportedLocalesOf(["mk","sq"])` with an empty array and
 * formats both as en-US without raising. That is the failure mode
 * worth guarding -- not an error, just English where it should not be.
 *
 * So the names are here, Intl is used where it genuinely has the
 * locale, and the fallback is deterministic rather than hopeful.
 */
const WEEKDAYS: Record<Language, string[]> = {
  en: ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
  mk: ["недела", "понеделник", "вторник", "среда", "четврток", "петок", "сабота"],
  sq: ["e diel", "e hënë", "e martë", "e mërkurë", "e enjte", "e premte", "e shtunë"],
};

const MONTHS: Record<Language, string[]> = {
  en: ["January", "February", "March", "April", "May", "June",
       "July", "August", "September", "October", "November", "December"],
  mk: ["јануари", "февруари", "март", "април", "мај", "јуни",
       "јули", "август", "септември", "октомври", "ноември", "декември"],
  sq: ["janar", "shkurt", "mars", "prill", "maj", "qershor",
       "korrik", "gusht", "shtator", "tetor", "nëntor", "dhjetor"],
};

const SHORT_MONTHS: Record<Language, string[]> = {
  en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  mk: ["јан", "фев", "мар", "апр", "мај", "јун", "јул", "авг", "сеп", "окт", "ное", "дек"],
  sq: ["jan", "shk", "mar", "pri", "maj", "qer", "korr", "gush", "sht", "tet", "nën", "dhj"],
};

export function intlKnows(language: Language): boolean {
  try {
    return Intl.DateTimeFormat.supportedLocalesOf([language]).length > 0;
  } catch {
    return false;
  }
}

export function dayLabel(language: Language, date: Date): string {
  if (language !== "en" && intlKnows(language)) {
    return new Intl.DateTimeFormat(language, {
      weekday: "long", day: "numeric", month: "long",
    }).format(date);
  }
  if (language === "en") {
    return new Intl.DateTimeFormat("en", {
      weekday: "long", day: "numeric", month: "long",
    }).format(date);
  }
  return `${WEEKDAYS[language][date.getDay()]}, ${date.getDate()} ${MONTHS[language][date.getMonth()]}`;
}

export function timeLabel(language: Language, date: Date): string {
  const clock = `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  if (language === "en" || intlKnows(language)) {
    return new Intl.DateTimeFormat(language, {
      day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
    }).format(date);
  }
  return `${date.getDate()} ${SHORT_MONTHS[language][date.getMonth()]} ${clock}`;
}

export function formatCount(language: Language, value: number): string {
  try {
    return value.toLocaleString(intlKnows(language) ? language : "en");
  } catch {
    return String(value);
  }
}

export const TRANSLATION_KEYS = Object.keys(en);
export const DICTIONARY_FOR_TESTS = DICTIONARIES;
