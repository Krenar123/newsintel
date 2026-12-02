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

  "found.title": "What your alerts found",
  "found.new": "{count} new",
  "found.checking": "Checking\u2026",
  "found.none": "Nothing new since you last looked. Your rules are still running.",
  "found.failed": "Could not check for new findings. This does not mean there are none \u2014 it means we could not look. Try again, and tell us if it persists.",
  "found.markRead": "Mark read",
  "found.marking": "Marking\u2026",
  "found.markFailed": "Could not mark that read. It is still listed.",
  "found.read": "read",
  "found.matched": { "one": "{count} article matched.", "other": "{count} articles matched." },
  "found.matchedSample": { "one": "{count} article matched; the {shown} below are a sample.", "other": "{count} articles matched; the {shown} below are a sample." },
  "found.nothingRecorded": "No articles recorded against this.",
  "found.show": "What it found",
  "found.hide": "Hide what it found",
  "found.historyLoading": "Loading\u2026",
  "found.historyFailed": "Could not load this rule\u2019s history.",
  "found.historyEmpty": "This rule has not matched anything yet.",
  "found.criteriaAny": "any of: {values}",
  "found.criteriaNaming": "naming {values}",
  "found.criteriaIn": "in {values}",
  "found.criteriaNegative": "negative in tone",
  "found.criteriaNone": "No conditions recorded.",

  "nav.access": "Who opened your file",
  "access.title": "Who opened your file",
  "access.intro": "Every time somebody at NewsIntel opens your account, it is written down here. So is every refused attempt by another account.",
  "access.none": "Nobody but you has opened your account.",
  "access.failed": "Could not load your access record. That does not mean it is empty — it means we could not read it. Try again, and tell us if it persists.",
  "access.loading": "Reading the record…",
  "access.refused": "refused",
  "access.you": { "one": "You opened your own account {count} time. That is recorded too.", "other": "You opened your own account {count} times. Those are recorded too." },
  "access.others": { "one": "{count} read by somebody else", "other": "{count} reads by somebody else" },
  "access.unknownActor": "An account that could not be identified",
  "access.note": "What was opened is recorded, never what was searched for. Opening this page is itself a read, so it appears the next time you come back.",
  "access.route.dashboard": "your dashboard",
  "access.route.chat": "your conversation",
  "access.route.brief": "your daily brief",
  "access.route.incidents": "your cases",
  "access.route.briefings": "your saved briefs",
  "access.route.watchlist": "your watchlist",
  "access.route.accessLog": "this page",
  "access.route.other": "your account",

  "desk.earlier": "Earlier questions",
  "desk.earlierNone": "Nothing earlier. This is your first conversation.",
  "desk.resumed": "Carried on from where you left off.",
  "desk.turns": { "one": "{count} message", "other": "{count} messages" },

  "nav.watch": "What you watch",
  "watch.intro": "These are the names we follow for you. Everything on your dashboard, every alert and every brief comes from this list.",
  "watch.loading": "Reading your list…",
  "watch.loadFailed": "Could not read your list. That does not mean it is empty — it means we could not look. Try again, and tell us if it persists.",
  "watch.none": "Nothing on your list yet. Nothing will be watched until there is.",
  "watch.remove": "Stop watching",
  "watch.removing": "Removing…",
  "watch.removeFailed": "Could not remove that. It is still on your list.",
  "watch.noAlerts": "no alerts",
  "watch.search": "Search",
  "watch.searching": "Searching…",
  "watch.searchPlaceholder": "A person, a party, an institution",
  "watch.searchFailed": "Could not search just now.",
  "watch.add": "Watch this",
  "watch.addFailed": "Could not add that to your list.",
  "watch.already": "already watched",
  "watch.notFound": "Nothing found under that name.",
  "watch.request": "Ask us to add {name}",
  "watch.requested": "Asked for: {names}. We will tell you once it is on.",
  "watch.requestFailed": "Could not send that request.",

  "brief.title": "The week in Macedonian media",
  "brief.standfirst": "What was covered, by whom, and how widely. Free, once a week, with every source linked.",
  "brief.none": "No brief has been published yet. It is written on Sunday evening.",
  "brief.failed": "Could not load the brief just now. Try again shortly.",
  "brief.loading": "Loading the latest brief…",
  "brief.published": "Published {date}",
  "brief.sources": { "one": "{count} outlet", "other": "{count} outlets" },
  "brief.subscribeTitle": "Have it by email",
  "brief.email": "Your email address",
  "brief.subscribe": "Send it to me",
  "brief.sending": "Sending…",
  "brief.consent": "Send me the weekly brief. One email a week, unsubscribe from any of them, and my address is not passed on.",
  "brief.pending": "If that address can receive mail, a confirmation has been sent to it. The brief starts arriving once you click the link in it.",
  "brief.throttled": "That is a lot of requests from here. Try again in a few minutes.",
  "brief.emailOff": "Email is not switched on yet, so nobody can be subscribed. The brief above is the whole thing — it is free to read and to forward.",
  "brief.subscribeFailed": "Could not sign you up just now. Try again shortly.",
  "brief.signIn": "Already a client? Sign in",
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

  "found.title": "\u0428\u0442\u043e \u043f\u0440\u043e\u043d\u0430\u0458\u0434\u043e\u0430 \u0432\u0430\u0448\u0438\u0442\u0435 \u043f\u0440\u0435\u0434\u0443\u043f\u0440\u0435\u0434\u0443\u0432\u0430\u045a\u0430",
  "found.new": "{count} \u043d\u043e\u0432\u0438",
  "found.checking": "\u041f\u0440\u043e\u0432\u0435\u0440\u0443\u0432\u0430\u043c\u2026",
  "found.none": "\u041d\u0438\u0448\u0442\u043e \u043d\u043e\u0432\u043e \u043e\u0434 \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0430\u0442\u0430 \u043f\u043e\u0441\u0435\u0442\u0430. \u0412\u0430\u0448\u0438\u0442\u0435 \u043f\u0440\u0430\u0432\u0438\u043b\u0430 \u0441\u0435 \u0443\u0448\u0442\u0435 \u0440\u0430\u0431\u043e\u0442\u0430\u0442.",
  "found.failed": "\u041d\u0435 \u043c\u043e\u0436\u0435\u0432\u043c\u0435 \u0434\u0430 \u043f\u0440\u043e\u0432\u0435\u0440\u0438\u043c\u0435 \u0437\u0430 \u043d\u043e\u0432\u0438 \u043d\u0430\u043e\u0434\u0438. \u0422\u043e\u0430 \u043d\u0435 \u0437\u043d\u0430\u0447\u0438 \u0434\u0435\u043a\u0430 \u0433\u0438 \u043d\u0435\u043c\u0430 \u2014 \u0437\u043d\u0430\u0447\u0438 \u0434\u0435\u043a\u0430 \u043d\u0435 \u043c\u043e\u0436\u0435\u0432\u043c\u0435 \u0434\u0430 \u043f\u043e\u0433\u043b\u0435\u0434\u043d\u0435\u043c\u0435. \u041e\u0431\u0438\u0434\u0435\u0442\u0435 \u0441\u0435 \u043f\u043e\u0432\u0442\u043e\u0440\u043d\u043e \u0438 \u0458\u0430\u0432\u0435\u0442\u0435 \u043d\u0438 \u0430\u043a\u043e \u043f\u0440\u043e\u0434\u043e\u043b\u0436\u0438.",
  "found.markRead": "\u041e\u0437\u043d\u0430\u0447\u0438 \u043a\u0430\u043a\u043e \u043f\u0440\u043e\u0447\u0438\u0442\u0430\u043d\u043e",
  "found.marking": "\u041e\u0437\u043d\u0430\u0447\u0443\u0432\u0430\u043c\u2026",
  "found.markFailed": "\u041d\u0435 \u043c\u043e\u0436\u0435\u0432\u043c\u0435 \u0434\u0430 \u0433\u043e \u043e\u0437\u043d\u0430\u0447\u0438\u043c\u0435 \u043a\u0430\u043a\u043e \u043f\u0440\u043e\u0447\u0438\u0442\u0430\u043d\u043e. \u0421\u0435 \u0443\u0448\u0442\u0435 \u0435 \u043d\u0430 \u043b\u0438\u0441\u0442\u0430\u0442\u0430.",
  "found.read": "\u043f\u0440\u043e\u0447\u0438\u0442\u0430\u043d\u043e",
  "found.matched": { "one": "{count} \u0441\u0442\u0430\u0442\u0438\u0458\u0430 \u0441\u0435 \u043f\u043e\u043a\u043b\u043e\u043f\u0438.", "other": "{count} \u0441\u0442\u0430\u0442\u0438\u0438 \u0441\u0435 \u043f\u043e\u043a\u043b\u043e\u043f\u0438\u0458\u0430." },
  "found.matchedSample": { "one": "{count} \u0441\u0442\u0430\u0442\u0438\u0458\u0430 \u0441\u0435 \u043f\u043e\u043a\u043b\u043e\u043f\u0438; {shown} \u043f\u043e\u0434\u043e\u043b\u0443 \u0441\u0435 \u043f\u0440\u0438\u043c\u0435\u0440.", "other": "{count} \u0441\u0442\u0430\u0442\u0438\u0438 \u0441\u0435 \u043f\u043e\u043a\u043b\u043e\u043f\u0438\u0458\u0430; {shown} \u043f\u043e\u0434\u043e\u043b\u0443 \u0441\u0435 \u043f\u0440\u0438\u043c\u0435\u0440." },
  "found.nothingRecorded": "\u041d\u0435\u043c\u0430 \u0437\u0430\u043f\u0438\u0448\u0430\u043d\u0438 \u0441\u0442\u0430\u0442\u0438\u0438 \u0437\u0430 \u043e\u0432\u0430.",
  "found.show": "\u0428\u0442\u043e \u043f\u0440\u043e\u043d\u0430\u0458\u0434\u0435",
  "found.hide": "\u0421\u043a\u0440\u0438\u0458 \u0433\u043e \u043d\u0430\u0458\u0434\u0435\u043d\u043e\u0442\u043e",
  "found.historyLoading": "\u0412\u0447\u0438\u0442\u0443\u0432\u0430\u043c\u2026",
  "found.historyFailed": "\u041d\u0435 \u043c\u043e\u0436\u0435\u0432\u043c\u0435 \u0434\u0430 \u0458\u0430 \u0432\u0447\u0438\u0442\u0430\u043c\u0435 \u0438\u0441\u0442\u043e\u0440\u0438\u0458\u0430\u0442\u0430 \u043d\u0430 \u043e\u0432\u0430 \u043f\u0440\u0430\u0432\u0438\u043b\u043e.",
  "found.historyEmpty": "\u041e\u0432\u0430 \u043f\u0440\u0430\u0432\u0438\u043b\u043e \u0441\u0435 \u0443\u0448\u0442\u0435 \u043d\u0435 \u0441\u0435 \u043f\u043e\u043a\u043b\u043e\u043f\u0438\u043b\u043e \u0441\u043e \u043d\u0438\u0448\u0442\u043e.",
  "found.criteriaAny": "\u0431\u0438\u043b\u043e \u043a\u043e\u0458 \u043e\u0434: {values}",
  "found.criteriaNaming": "\u0448\u0442\u043e \u0433\u043e \u0441\u043f\u043e\u043c\u043d\u0443\u0432\u0430\u0430\u0442 {values}",
  "found.criteriaIn": "\u0432\u043e {values}",
  "found.criteriaNegative": "\u0441\u043e \u043d\u0435\u0433\u0430\u0442\u0438\u0432\u0435\u043d \u0442\u043e\u043d",
  "found.criteriaNone": "\u041d\u0435\u043c\u0430 \u0437\u0430\u043f\u0438\u0448\u0430\u043d\u0438 \u0443\u0441\u043b\u043e\u0432\u0438.",

  "nav.access": "Кој ја отворил вашата сметка",
  "access.title": "Кој ја отворил вашата сметка",
  "access.intro": "Секој пат кога некој од NewsIntel ќе ја отвори вашата сметка, тоа се запишува тука. Исто и секој одбиен обид од друга сметка.",
  "access.none": "Никој освен вас не ја отворил вашата сметка.",
  "access.failed": "Не можевме да го вчитаме записот. Тоа не значи дека е празен — значи дека не можевме да го прочитаме. Обидете се повторно и јавете ни ако продолжи.",
  "access.loading": "Го читам записот…",
  "access.refused": "одбиен",
  "access.you": { "one": "Вие ја отворивте сопствената сметка {count} пат. И тоа е запишано.", "other": "Вие ја отворивте сопствената сметка {count} пати. И тоа е запишано." },
  "access.others": { "one": "{count} читање од некој друг", "other": "{count} читања од некој друг" },
  "access.unknownActor": "Сметка што не можеше да се утврди",
  "access.note": "Се запишува што е отворено, никогаш што е барано. Отворањето на оваа страница исто е читање, па ќе се појави следниот пат.",
  "access.route.dashboard": "вашата табла",
  "access.route.chat": "вашиот разговор",
  "access.route.brief": "вашиот дневен бриф",
  "access.route.incidents": "вашите случаи",
  "access.route.briefings": "вашите зачувани брифови",
  "access.route.watchlist": "вашата листа за набљудување",
  "access.route.accessLog": "оваа страница",
  "access.route.other": "вашата сметка",

  "desk.earlier": "Претходни прашања",
  "desk.earlierNone": "Нема поранешни. Ова е вашиот прв разговор.",
  "desk.resumed": "Продолжено од таму каде што застанавте.",
  "desk.turns": { "one": "{count} порака", "other": "{count} пораки" },

  "nav.watch": "Што следите",
  "watch.intro": "Ова се имињата што ги следиме за вас. Се што е на вашата табла, секое предупредување и секој бриф доаѓа од оваа листа.",
  "watch.loading": "Ја читам листата…",
  "watch.loadFailed": "Не можевме да ја прочитаме листата. Тоа не значи дека е празна — значи дека не можевме да погледнеме. Обидете се повторно и јавете ни ако продолжи.",
  "watch.none": "Уште нема ништо на листата. Ништо нема да се следи додека нема.",
  "watch.remove": "Престани да следиш",
  "watch.removing": "Отстранувам…",
  "watch.removeFailed": "Не можевме да го отстраниме. Се уште е на листата.",
  "watch.noAlerts": "без предупредувања",
  "watch.search": "Барај",
  "watch.searching": "Барам…",
  "watch.searchPlaceholder": "Личност, партија, институција",
  "watch.searchFailed": "Не можевме да бараме сега.",
  "watch.add": "Следи го ова",
  "watch.addFailed": "Не можевме да го додадеме на листата.",
  "watch.already": "веќе се следи",
  "watch.notFound": "Не е пронајдено ништо под тоа име.",
  "watch.request": "Побарајте да го додадеме {name}",
  "watch.requested": "Побарано: {names}. Ќе ве известиме кога ќе биде вклучено.",
  "watch.requestFailed": "Не можевме да го испратиме барањето.",

  "brief.title": "Неделата во македонските медиуми",
  "brief.standfirst": "Што беше покриено, од кого и колку широко. Бесплатно, еднаш неделно, со линк до секој извор.",
  "brief.none": "Уште нема објавен бриф. Се пишува во недела навечер.",
  "brief.failed": "Не можевме да го вчитаме брифот. Обидете се повторно набрзо.",
  "brief.loading": "Го вчитувам последниот бриф…",
  "brief.published": "Објавено {date}",
  "brief.sources": { "one": "{count} медиум", "other": "{count} медиуми" },
  "brief.subscribeTitle": "Примајте го по е-пошта",
  "brief.email": "Вашата е-пошта",
  "brief.subscribe": "Испратете ми го",
  "brief.sending": "Испраќам…",
  "brief.consent": "Испраќајте ми го неделниот бриф. Една порака неделно, можам да се отпишам од секоја, а мојата адреса не се пренесува.",
  "brief.pending": "Ако таа адреса може да прима пошта, потврда е испратена. Брифот почнува да стигнува откако ќе кликнете на линкот во неа.",
  "brief.throttled": "Премногу барања одтука. Обидете се повторно за неколку минути.",
  "brief.emailOff": "Е-поштата уште не е вклучена, па никој не може да се запише. Брифот погоре е целиот — бесплатен е за читање и за споделување.",
  "brief.subscribeFailed": "Не можевме да ве запишеме. Обидете се повторно набрзо.",
  "brief.signIn": "Веќе сте клиент? Најавете се",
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

  "found.title": "\u00c7far\u00eb gjet\u00ebn paralajm\u00ebrimet tuaja",
  "found.new": "{count} t\u00eb reja",
  "found.checking": "Duke kontrolluar\u2026",
  "found.none": "Asgj\u00eb e re qysh prej her\u00ebs s\u00eb fundit. Rregullat tuaja vazhdojn\u00eb t\u00eb punojn\u00eb.",
  "found.failed": "Nuk mund\u00ebm t\u00eb kontrollojm\u00eb p\u00ebr gjetje t\u00eb reja. Kjo nuk do t\u00eb thot\u00eb se nuk ka \u2014 do t\u00eb thot\u00eb se nuk mund\u00ebm t\u00eb shikojm\u00eb. Provoni p\u00ebrs\u00ebri dhe na njoftoni n\u00ebse vazhdon.",
  "found.markRead": "Sh\u00ebno si t\u00eb lexuar",
  "found.marking": "Duke sh\u00ebnuar\u2026",
  "found.markFailed": "Nuk mund\u00ebm ta sh\u00ebnonim si t\u00eb lexuar. Ende \u00ebsht\u00eb n\u00eb list\u00eb.",
  "found.read": "e lexuar",
  "found.matched": { "one": "{count} artikull p\u00ebrputhet.", "other": "{count} artikuj p\u00ebrputhen." },
  "found.matchedSample": { "one": "{count} artikull p\u00ebrputhet; {shown} m\u00eb posht\u00eb jan\u00eb nj\u00eb mostr\u00eb.", "other": "{count} artikuj p\u00ebrputhen; {shown} m\u00eb posht\u00eb jan\u00eb nj\u00eb mostr\u00eb." },
  "found.nothingRecorded": "Asnj\u00eb artikull i regjistruar p\u00ebr k\u00ebt\u00eb.",
  "found.show": "\u00c7far\u00eb gjeti",
  "found.hide": "Fshih \u00e7far\u00eb gjeti",
  "found.historyLoading": "Duke ngarkuar\u2026",
  "found.historyFailed": "Nuk mund\u00ebm t\u00eb ngarkojm\u00eb historin\u00eb e k\u00ebtij rregulli.",
  "found.historyEmpty": "Ky rregull nuk \u00ebsht\u00eb p\u00ebrputhur ende me asgj\u00eb.",
  "found.criteriaAny": "cil\u00ebndo nga: {values}",
  "found.criteriaNaming": "q\u00eb p\u00ebrmendin {values}",
  "found.criteriaIn": "n\u00eb {values}",
  "found.criteriaNegative": "me ton negativ",
  "found.criteriaNone": "Asnj\u00eb kusht i regjistruar.",

  "nav.access": "Kush e hapi dosjen tuaj",
  "access.title": "Kush e hapi dosjen tuaj",
  "access.intro": "Sa herë që dikush nga NewsIntel hap llogarinë tuaj, shënohet këtu. Po ashtu çdo përpjekje e refuzuar nga një llogari tjetër.",
  "access.none": "Askush përveç jush nuk e ka hapur llogarinë tuaj.",
  "access.failed": "Nuk mundëm ta lexojmë regjistrin tuaj. Kjo nuk do të thotë se është bosh — do të thotë se nuk mundëm ta lexojmë. Provoni përsëri dhe na njoftoni nëse vazhdon.",
  "access.loading": "Duke lexuar regjistrin…",
  "access.refused": "e refuzuar",
  "access.you": { "one": "Ju e keni hapur llogarinë tuaj {count} herë. Edhe kjo është e shënuar.", "other": "Ju e keni hapur llogarinë tuaj {count} herë. Edhe këto janë të shënuara." },
  "access.others": { "one": "{count} lexim nga dikush tjetër", "other": "{count} lexime nga dikush tjetër" },
  "access.unknownActor": "Një llogari që nuk u identifikua dot",
  "access.note": "Shënohet çfarë u hap, kurrë çfarë u kërkua. Hapja e kësaj faqeje është vetë një lexim, prandaj do të shfaqet herën tjetër.",
  "access.route.dashboard": "panelin tuaj",
  "access.route.chat": "bisedën tuaj",
  "access.route.brief": "përmbledhjen tuaj ditore",
  "access.route.incidents": "rastet tuaja",
  "access.route.briefings": "përmbledhjet tuaja të ruajtura",
  "access.route.watchlist": "listën tuaj të vrojtimit",
  "access.route.accessLog": "këtë faqe",
  "access.route.other": "llogarinë tuaj",

  "desk.earlier": "Pyetje të mëparshme",
  "desk.earlierNone": "Asgjë më parë. Kjo është biseda juaj e parë.",
  "desk.resumed": "Vazhduar nga aty ku e latë.",
  "desk.turns": { "one": "{count} mesazh", "other": "{count} mesazhe" },

  "nav.watch": "Çfarë ndiqni",
  "watch.intro": "Këto janë emrat që ndjekim për ju. Gjithçka në panelin tuaj, çdo paralajmërim dhe çdo përmbledhje vjen nga kjo listë.",
  "watch.loading": "Duke lexuar listën tuaj…",
  "watch.loadFailed": "Nuk mundëm ta lexojmë listën tuaj. Kjo nuk do të thotë se është bosh — do të thotë se nuk mundëm të shikojmë. Provoni përsëri dhe na njoftoni nëse vazhdon.",
  "watch.none": "Ende asgjë në listën tuaj. Asgjë nuk do të ndiqet derisa të ketë.",
  "watch.remove": "Ndalo ndjekjen",
  "watch.removing": "Duke hequr…",
  "watch.removeFailed": "Nuk mundëm ta heqim. Ende është në listën tuaj.",
  "watch.noAlerts": "pa paralajmërime",
  "watch.search": "Kërko",
  "watch.searching": "Duke kërkuar…",
  "watch.searchPlaceholder": "Një person, një parti, një institucion",
  "watch.searchFailed": "Nuk mundëm të kërkojmë tani.",
  "watch.add": "Ndiq këtë",
  "watch.addFailed": "Nuk mundëm ta shtojmë në listën tuaj.",
  "watch.already": "ndiqet tashmë",
  "watch.notFound": "Asgjë nuk u gjet me atë emër.",
  "watch.request": "Kërkoni që të shtojmë {name}",
  "watch.requested": "Kërkuar: {names}. Do t’ju njoftojmë kur të jetë aktiv.",
  "watch.requestFailed": "Nuk mundëm ta dërgojmë këtë kërkesë.",

  "brief.title": "Java në mediat maqedonase",
  "brief.standfirst": "Çfarë u mbulua, nga kush dhe sa gjerësisht. Falas, një herë në javë, me çdo burim të lidhur.",
  "brief.none": "Ende nuk është botuar asnjë përmbledhje. Shkruhet të dielave në mbrëmje.",
  "brief.failed": "Nuk mundëm ta ngarkojmë përmbledhjen tani. Provoni sëshpejti.",
  "brief.loading": "Duke ngarkuar përmbledhjen e fundit…",
  "brief.published": "Botuar më {date}",
  "brief.sources": { "one": "{count} media", "other": "{count} media" },
  "brief.subscribeTitle": "Merreni me email",
  "brief.email": "Adresa juaj e email-it",
  "brief.subscribe": "Dërgoma",
  "brief.sending": "Duke dërguar…",
  "brief.consent": "Më dërgoni përmbledhjen javore. Një email në javë, mund të ç'regjistrohem nga secili, dhe adresa ime nuk i jepet askujt.",
  "brief.pending": "Nëse ajo adresë mund të marrë email, një konfirmim është dërguar. Përmbledhja fillon të vijë sapo të klikoni lidhjen në të.",
  "brief.throttled": "Shumë kërkesa nga këtu. Provoni përsëri pas disa minutash.",
  "brief.emailOff": "Email-i nuk është aktivizuar ende, prandaj askush nuk mund të regjistrohet. Përmbledhja më sipër është e tëra — falas për ta lexuar dhe për ta përcjellë.",
  "brief.subscribeFailed": "Nuk mundëm t’ju regjistronim tani. Provoni sëshpejti.",
  "brief.signIn": "Tashmë klient? Hyni",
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
