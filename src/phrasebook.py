# -*- coding: utf-8 -*-
"""The sentences a client reads, in the language they read in.

`docs/PRODUCT_DIRECTION.md` section D translated the interface on 28
November 2026 and said, correctly, that the content was a separate
job: "making the server answer in the reader's language is a prompt
and a model, not a dictionary."

That is true of the chat answers. It is not true of the brief. Its
headline, its summary, its recommended actions and the advice on each
risk row are all composed from fixed templates in Python -- a
dictionary job, and this is the dictionary. Measured on 29 November
2026 against a Macedonian-language account, **26 of 26 server-composed
lines came back in English**, so a client reading an otherwise
Macedonian screen was handed

    брифот е готов: Христијан Мицкоски: medium coverage to check before writing

The product's own argument for translating the interface was that an
Albanian-speaking party is a natural Defence client and will not use
an English dashboard. A Macedonian dashboard that says
``medium coverage to check before writing`` is the same objection with
one more step in it.

**Sentences are keyed whole, including by severity.** The obvious
design is one template with a `{severity}` slot, and it does not
survive contact with either language: Macedonian and Albanian
adjectives agree with the noun they modify, so "medium coverage"
is `средна покриеност` while "medium signal" is `среден сигнал`, from
the same English word. A slot would have to know the gender of the
noun it is being dropped beside. Keying the whole sentence by severity
costs more keys and cannot be got wrong.

**These translations have not been reviewed by a speaker of either
language.** `tests/test_phrasebook.py` checks that every key exists in
all three, that no placeholder was lost or invented in translation,
and that nothing was left in English. None of that is a check that
they are *good*, and a passing run must not be read as one. The review
is `docs/OWNER_ACTIONS.md` section 6f, which now covers these as well
as the interface strings.
"""

from __future__ import annotations

from typing import Optional

DEFAULT_LANGUAGE = "en"
LANGUAGES = ("en", "mk", "sq")

#: Severities, as the rest of the product spells them.
SEVERITIES = ("critical", "high", "medium", "low", "none")


class MissingPhrase(KeyError):
    """Asked for a sentence that does not exist, naming what to do."""


def resolve_language(language: Optional[str]) -> str:
    """The language to serve, falling back rather than failing.

    A client row can hold anything; an unknown code gets English,
    because a brief in a language nobody chose is still a brief and a
    crash is not.
    """
    code = (language or "").strip().lower()
    return code if code in LANGUAGES else DEFAULT_LANGUAGE


def phrase(key: str, language: Optional[str] = None, /, **params) -> str:
    """One sentence, in one language, with its blanks filled."""
    try:
        entry = PHRASES[key]
    except KeyError:
        raise MissingPhrase(
            f"No phrase {key!r}. Add it to PHRASES in src/phrasebook.py with "
            "all three languages, so a reader cannot fall back to English "
            "silently."
        ) from None
    code = resolve_language(language)
    template = entry.get(code) or entry[DEFAULT_LANGUAGE]
    return template.format(**params) if params else template


def counted(stem: str, count: int, language: Optional[str] = None, /, **params) -> str:
    """A sentence whose wording depends on whether the count is one.

    Two forms, not the English pair of singular and plural: Macedonian
    and Albanian both distinguish one from more-than-one here, which
    is all these sentences need.
    """
    suffix = "one" if count == 1 else "many"
    return phrase(f"{stem}.{suffix}", language, count=count, **params)


def severity_key(stem: str, severity: Optional[str]) -> str:
    """`stem.medium` for a known severity, `stem.none` for anything else."""
    value = (severity or "").strip().lower()
    return f"{stem}.{value if value in SEVERITIES else 'none'}"


def by_severity(
    stem: str, severity: Optional[str], language: Optional[str] = None, /, **params
) -> str:
    return phrase(severity_key(stem, severity), language, **params)


PHRASES: dict[str, dict[str, str]] = {}


def _add(key: str, en: str, mk: str, sq: str) -> None:
    PHRASES[key] = {"en": en, "mk": mk, "sq": sq}


# ---------------------------------------------------------------------
# What to do about one watchlist row
#
# Four audiences, because a newsroom researching a politician and the
# politician being researched need opposite advice, and the product
# shipped the second to both for a while.
# ---------------------------------------------------------------------

# A newsroom or an analyst, looking at somebody else.
_add("action.research.critical",
     "Heavily covered and contested. Read the original reports and establish "
     "who is making the claim before writing.",
     "Многу покриено и спорно. Прочитај ги оригиналните текстови и утврди кој "
     "го изнесува тврдењето пред да пишуваш.",
     "I mbuluar gjerësisht dhe i kontestuar. Lexo raportimet origjinale dhe "
     "verifiko kush e ngre pretendimin para se të shkruash.")
_add("action.research.high",
     "Several outlets and nothing settled. Open the source trail and check "
     "whether any of them did their own reporting.",
     "Повеќе медиуми, ништо потврдено. Отвори ја трагата на извори и провери "
     "дали некој од нив направил сопствено истражување.",
     "Disa media, asgjë e vërtetuar. Hap gjurmën e burimeve dhe kontrollo nëse "
     "ndonjëra prej tyre ka raportuar vetë.")
_add("action.research.medium",
     "Worth watching; it becomes a story if more outlets carry it.",
     "Вреди да се следи; станува приказна ако го пренесат повеќе медиуми.",
     "Ia vlen të ndiqet; bëhet lajm nëse e përcjellin më shumë media.")
_add("action.research.low",
     "Thin so far. Keep it on the list rather than chasing it.",
     "Засега слабо. Задржи го на списокот наместо да го бркаш.",
     "Deri tani e pakët. Mbaje në listë në vend që ta ndjekësh.")
_add("action.research.none",
     "Nothing here to check yet.",
     "Засега нема што да се провери.",
     "Ende s'ka asgjë për të kontrolluar.")

# A company or a desk assessing a third party.
_add("action.assessment.critical",
     "Serious allegations, widely carried. Record the sources and dates in the "
     "file, and check whether any official or court record confirms them.",
     "Сериозни обвинувања, широко пренесени. Запиши ги изворите и датумите во "
     "досието и провери дали постои службен или судски запис што ги потврдува.",
     "Akuza serioze, të përhapura gjerësisht. Regjistro burimet dhe datat në "
     "dosje dhe kontrollo nëse ndonjë regjistër zyrtar a gjyqësor i vërteton.")
_add("action.assessment.high",
     "Repeated allegations across outlets. Treat as a reported concern to "
     "verify against registers and filings, not as an established fact.",
     "Повторени обвинувања во повеќе медиуми. Третирај ги како пријавена "
     "сомнителност што треба да се провери во регистри и поднесоци, не како "
     "утврден факт.",
     "Akuza të përsëritura në disa media. Trajtoji si shqetësim të raportuar që "
     "duhet verifikuar në regjistra e dokumente, jo si fakt të vërtetuar.")
_add("action.assessment.medium",
     "Reported, unresolved. Note it in the file and watch whether it develops.",
     "Пријавено, нерешено. Забележи го во досието и следи дали ќе се разви.",
     "E raportuar, e pazgjidhur. Shënoje në dosje dhe ndiq nëse zhvillohet.")
_add("action.assessment.low",
     "Minor coverage. Log it; it does not change the assessment on its own.",
     "Мала покриеност. Евидентирај ја; сама по себе не ја менува проценката.",
     "Mbulim i vogël. Regjistroje; vetvetiu nuk e ndryshon vlerësimin.")
_add("action.assessment.none",
     "Nothing in this window that bears on the assessment.",
     "Во овој период нема ништо што влијае врз проценката.",
     "Në këtë periudhë s'ka asgjë që prek vlerësimin.")

# Somebody reading the news, not working on it.
_add("action.reader.critical",
     "A lot is being said about this. Read more than one outlet before "
     "deciding what to think.",
     "За ова се зборува многу. Прочитај повеќе од еден медиум пред да "
     "заклучиш што мислиш.",
     "Për këtë po flitet shumë. Lexo më shumë se një media para se të "
     "vendosësh çfarë të mendosh.")
_add("action.reader.high",
     "Widely covered and disputed. Compare what different outlets say.",
     "Широко покриено и оспорувано. Спореди што велат различни медиуми.",
     "I mbuluar gjerësisht dhe i kontestuar. Krahaso çfarë thonë media të ndryshme.")
_add("action.reader.medium",
     "Developing. Read the sources rather than the headline.",
     "Се развива. Читај ги изворите, не насловот.",
     "Në zhvillim. Lexo burimet, jo titullin.")
_add("action.reader.low",
     "A small amount of coverage so far.",
     "Засега мала покриеност.",
     "Deri tani pak mbulim.")
_add("action.reader.none",
     "Nothing new here.",
     "Нема ништо ново.",
     "Asgjë e re këtu.")

# An opponent being watched: nothing here is an allegation against you.
_add("action.opponent.loud",
     "Opponent activity, not an allegation against you. Read what was said "
     "before responding to any of it.",
     "Активност на противникот, не обвинување против тебе. Прочитај што е "
     "кажано пред да одговориш на што било од тоа.",
     "Aktivitet i kundërshtarit, jo akuzë ndaj teje. Lexo çfarë është thënë "
     "para se t'i përgjigjesh ndonjë pjese.")
_add("action.opponent.medium",
     "Opponent is being covered; read it before shaping a public line.",
     "Противникот е покриен во медиумите; прочитај пред да обликуваш јавен став.",
     "Kundërshtari po mbulohet nga mediat; lexo para se të formulosh qëndrim publik.")
_add("action.opponent.quiet",
     "No notable opponent activity in this window.",
     "Во овој период нема значајна активност на противникот.",
     "Në këtë periudhë s'ka aktivitet të dukshëm të kundërshtarit.")

# The client the coverage is about.
_add("action.defence.critical",
     "Prepare response pack now; preserve evidence and escalate for legal review.",
     "Подготви пакет за одговор веднаш; зачувај ги доказите и проследи на "
     "правна проверка.",
     "Përgatit menjëherë paketën e përgjigjes; ruaj provat dhe dërgoje për "
     "shqyrtim juridik.")
_add("action.defence.high",
     "Draft a factual response and monitor amplification over the next few hours.",
     "Состави фактички одговор и следи го ширењето во наредните неколку часа.",
     "Harto një përgjigje faktike dhe ndiq përhapjen gjatë orëve në vijim.")
_add("action.defence.medium",
     "Review context and prepare a measured clarification if the story spreads.",
     "Разгледај го контекстот и подготви измерено појаснување ако приказната се прошири.",
     "Shqyrto kontekstin dhe përgatit një sqarim të matur nëse lajmi përhapet.")
_add("action.defence.watch",
     "Monitor closely; response may be useful if more sources repeat the claim.",
     "Следи внимателно; одговор може да биде корисен ако повеќе извори го "
     "повторат тврдењето.",
     "Ndiq nga afër; përgjigjja mund të jetë e dobishme nëse më shumë burime "
     "e përsërisin pretendimin.")
_add("action.defence.none",
     "No immediate response recommended.",
     "Не се препорачува итен одговор.",
     "Nuk rekomandohet përgjigje e menjëhershme.")


# ---------------------------------------------------------------------
# The first line of the brief
#
# Keyed by severity for the reason in the module docstring: "medium"
# is `средна` beside покриеност and `среден` beside сигнал, and a slot
# cannot know which noun it landed next to.
# ---------------------------------------------------------------------

_add("headline.research.critical",
     "{label}: critical coverage to check before writing",
     "{label}: критична покриеност за проверка пред пишување",
     "{label}: mbulim kritik për t'u kontrolluar para se të shkruash")
_add("headline.research.high",
     "{label}: heavy coverage to check before writing",
     "{label}: голема покриеност за проверка пред пишување",
     "{label}: mbulim i madh për t'u kontrolluar para se të shkruash")
_add("headline.research.medium",
     "{label}: moderate coverage to check before writing",
     "{label}: умерена покриеност за проверка пред пишување",
     "{label}: mbulim i moderuar për t'u kontrolluar para se të shkruash")
_add("headline.research.low",
     "{label}: light coverage to check before writing",
     "{label}: слаба покриеност за проверка пред пишување",
     "{label}: mbulim i lehtë për t'u kontrolluar para se të shkruash")
_add("headline.research.none",
     "{label}: no coverage to check yet",
     "{label}: засега нема покриеност за проверка",
     "{label}: ende s'ka mbulim për t'u kontrolluar")

_add("headline.assessment.critical",
     "{label}: critical coverage bearing on the assessment",
     "{label}: критична покриеност што влијае врз проценката",
     "{label}: mbulim kritik që prek vlerësimin")
_add("headline.assessment.high",
     "{label}: heavy coverage bearing on the assessment",
     "{label}: голема покриеност што влијае врз проценката",
     "{label}: mbulim i madh që prek vlerësimin")
_add("headline.assessment.medium",
     "{label}: moderate coverage bearing on the assessment",
     "{label}: умерена покриеност што влијае врз проценката",
     "{label}: mbulim i moderuar që prek vlerësimin")
_add("headline.assessment.low",
     "{label}: light coverage bearing on the assessment",
     "{label}: слаба покриеност што влијае врз проценката",
     "{label}: mbulim i lehtë që prek vlerësimin")
_add("headline.assessment.none",
     "{label}: nothing bearing on the assessment yet",
     "{label}: засега ништо што влијае врз проценката",
     "{label}: ende asgjë që prek vlerësimin")

_add("headline.signal.critical",
     "Critical watchlist signal on {label}",
     "Критичен сигнал од листата за {label}",
     "Sinjal kritik nga lista për {label}")
_add("headline.signal.high",
     "High watchlist signal on {label}",
     "Висок сигнал од листата за {label}",
     "Sinjal i lartë nga lista për {label}")
_add("headline.signal.medium",
     "Medium watchlist signal on {label}",
     "Среден сигнал од листата за {label}",
     "Sinjal mesatar nga lista për {label}")
_add("headline.signal.low",
     "Low watchlist signal on {label}",
     "Низок сигнал од листата за {label}",
     "Sinjal i ulët nga lista për {label}")
_add("headline.signal.none",
     "No watchlist signal on {label}",
     "Нема сигнал од листата за {label}",
     "S'ka sinjal nga lista për {label}")

#: The account's own name in front of the line, when the subject is
#: somebody else. No agreement to get wrong: a name and a colon.
_add("headline.for_client",
     "{client}: {line}",
     "{client}: {line}",
     "{client}: {line}")

_add("headline.matches.one",
     "{count} new watchlist match in the latest brief",
     "{count} ново совпаѓање од листата во последниот бриф",
     "{count} përputhje e re nga lista në raportin e fundit")
_add("headline.matches.many",
     "{count} new watchlist matches in the latest brief",
     "{count} нови совпаѓања од листата во последниот бриф",
     "{count} përputhje të reja nga lista në raportin e fundit")
_add("headline.matches.read.one",
     "{count} new watchlist match to read in the latest brief",
     "{count} ново совпаѓање од листата за читање во последниот бриф",
     "{count} përputhje e re nga lista për të lexuar në raportin e fundit")
_add("headline.matches.read.many",
     "{count} new watchlist matches to read in the latest brief",
     "{count} нови совпаѓања од листата за читање во последниот бриф",
     "{count} përputhje të reja nga lista për të lexuar në raportin e fundit")

_add("headline.quiet",
     "No new watchlist movement in this brief window",
     "Нема ново движење на листата во овој период",
     "S'ka lëvizje të re në listë në këtë periudhë")


# ---------------------------------------------------------------------
# The paragraph under it
# ---------------------------------------------------------------------

_add("summary.window.day",
     "the last 24 hours",
     "последните 24 часа",
     "24 orët e fundit")
_add("summary.window.days",
     "the last {days} days",
     "последните {days} дена",
     "{days} ditët e fundit")
_add("summary.nothing_matched",
     "No stored articles matched this watchlist in {span}. Keep monitoring "
     "and broaden the watchlist if you expect active coverage.",
     "Ниту една зачувана статија не се совпадна со оваа листа во {span}. "
     "Продолжи да следиш и прошири ја листата ако очекуваш активна покриеност.",
     "Asnjë artikull i ruajtur nuk përputhet me këtë listë në {span}. Vazhdo "
     "të ndjekësh dhe zgjeroje listën nëse pret mbulim aktiv.")
_add("summary.caveat",
     "Use the evidence bullets below as source-backed references, not as "
     "independent factual conclusions.",
     "Користи ги доказите подолу како упатувања поткрепени со извор, не како "
     "самостојни фактички заклучоци.",
     "Përdor provat më poshtë si referenca të mbështetura në burime, jo si "
     "përfundime faktike të pavarura.")

_add("situation.nothing_matched.one",
     "Nothing matched this watchlist in the last {days} days. "
     "{count} tracked subject, no coverage.",
     "Ништо не се совпадна со оваа листа во последните {days} дена. "
     "{count} следен субјект, без покриеност.",
     "Asgjë nuk u përputh me këtë listë në {days} ditët e fundit. "
     "{count} subjekt i ndjekur, pa mbulim.")
_add("situation.nothing_matched.many",
     "Nothing matched this watchlist in the last {days} days. "
     "{count} tracked subjects, no coverage.",
     "Ништо не се совпадна со оваа листа во последните {days} дена. "
     "{count} следени субјекти, без покриеност.",
     "Asgjë nuk u përputh me këtë listë në {days} ditët e fundit. "
     "{count} subjekte të ndjekura, pa mbulim.")
_add("situation.no_attacker_named",
     "Coverage matched {labels}, with no attacker identified confidently "
     "enough to name.",
     "Покриеноста се совпадна со {labels}, без напаѓач утврден доволно "
     "сигурно за да биде именуван.",
     "Mbulimi u përputh me {labels}, pa sulmues të identifikuar me siguri të "
     "mjaftueshme për t'u emëruar.")
_add("situation.also_active",
     "Also active: {clauses}{more}.",
     "Исто така активни: {clauses}{more}.",
     "Gjithashtu aktivë: {clauses}{more}.")
_add("situation.and_more",
     ", and {rest} more",
     " и уште {rest}",
     " dhe {rest} të tjerë")
_add("situation.quiet_subjects.one",
     "{count} tracked subject had no coverage in this window.",
     "{count} следен субјект немаше покриеност во овој период.",
     "{count} subjekt i ndjekur nuk pati mbulim në këtë periudhë.")
_add("situation.quiet_subjects.many",
     "{count} tracked subjects had no coverage in this window.",
     "{count} следени субјекти немаа покриеност во овој период.",
     "{count} subjekte të ndjekura nuk patën mbulim në këtë periudhë.")
_add("situation.totals.one",
     "In total 1 item across {outlets}.",
     "Вкупно 1 ставка во {outlets}.",
     "Gjithsej 1 njësi në {outlets}.")
_add("situation.totals.many",
     "In total {count} items across {outlets}.",
     "Вкупно {count} ставки во {outlets}.",
     "Gjithsej {count} njësi në {outlets}.")
_add("situation.outlets.one",
     "{count} outlet",
     "{count} медиум",
     "{count} media")
_add("situation.outlets.many",
     "{count} outlets",
     "{count} медиуми",
     "{count} media")
_add("situation.reported_quote",
     "{outlet} reported{on}: \"{allegation}\"{stop}",
     "{outlet} објави{on}: „{allegation}“{stop}",
     "{outlet} raportoi{on}: „{allegation}“{stop}")
_add("situation.on_date",
     " on {date}",
     " на {date}",
     " më {date}")
_add("situation.accused_by",
     "{attacker} accused {target}. {outlet} carried it{on}.",
     "{attacker} го обвини {target}. {outlet} го пренесе{on}.",
     "{attacker} akuzoi {target}. {outlet} e përcolli{on}.")
_add("situation.accused",
     "{target} was accused. {outlet} carried it{on}.",
     "{target} беше обвинет. {outlet} го пренесе{on}.",
     "{target} u akuzua. {outlet} e përcolli{on}.")
_add("situation.an_outlet",
     "An outlet",
     "Медиум",
     "Një media")
_add("situation.a_tracked_subject",
     "a tracked subject",
     "следен субјект",
     "një subjekt i ndjekur")


# ---------------------------------------------------------------------
# What to do about the brief as a whole
# ---------------------------------------------------------------------

_add("brief.start_with",
     "Start with {label}: {advice}",
     "Почни со {label}: {advice}",
     "Fillo me {label}: {advice}")
_add("brief.review_first",
     "Review {label} first: {advice}",
     "Прво разгледај {label}: {advice}",
     "Shqyrto së pari {label}: {advice}")
_add("brief.open_response_pack",
     "Open a response pack for attack-language items before publishing a rebuttal.",
     "Отвори пакет за одговор за ставките со напаѓачки јазик пред да објавиш демант.",
     "Hap një paketë përgjigjeje për njësitë me gjuhë sulmuese para se të "
     "publikosh një përgënjeshtrim.")
_add("brief.single_source.reader",
     "Only one outlet has carried this so far, so treat it as unconfirmed.",
     "Засега го пренел само еден медиум, па третирај го како непотврдено.",
     "Deri tani e ka përcjellë vetëm një media, prandaj trajtoje si të pakonfirmuar.")
_add("brief.single_source.operator",
     "Treat this as limited-source coverage; verify independently before "
     "using it externally.",
     "Третирај го како покриеност со ограничени извори; провери независно пред "
     "да го користиш надвор.",
     "Trajtoje si mbulim me burime të kufizuara; verifiko në mënyrë të pavarur "
     "para se ta përdorësh jashtë.")
_add("brief.party",
     "Turn the strongest source-backed items into a press briefing if a "
     "statement is planned.",
     "Претвори ги најсилните ставки поткрепени со извор во прес-брифинг ако се "
     "планира изјава.",
     "Kthe njësitë më të forta të mbështetura në burime në një brifing për "
     "shtypin nëse planifikohet një deklaratë.")
_add("brief.figure",
     "Save serious negative mentions as incident cases to preserve evidence.",
     "Зачувај ги сериозните негативни спомнувања како случаи за да се зачуваат доказите.",
     "Ruaj përmendjet serioze negative si raste për të ruajtur provat.")
_add("brief.agency",
     "Send the client a short sourced update and flag anything requiring approval.",
     "Испрати му на клиентот кратка ажурирана информација со извори и означи го "
     "сè што бара одобрување.",
     "Dërgoji klientit një përditësim të shkurtër me burime dhe shëno gjithçka "
     "që kërkon miratim.")
_add("brief.journalist",
     "Open the verification desk before repeating any of this; single-source "
     "items are listed first.",
     "Отвори го пултот за проверка пред да пренесеш нешто од ова; ставките со "
     "еден извор се наведени први.",
     "Hap tryezën e verifikimit para se të përsërisësh ndonjë pjesë; njësitë me "
     "një burim renditen të parat.")
_add("brief.analyst",
     "Compare these matches with narratives and story clusters before writing "
     "analysis.",
     "Спореди ги овие совпаѓања со наративите и групите приказни пред да пишуваш анализа.",
     "Krahaso këto përputhje me narrativat dhe grupet e lajmeve para se të "
     "shkruash analizë.")
_add("brief.business",
     "Attach the dated originals to the file; a summary is not evidence.",
     "Приложи ги датираните оригинали во досието; резимето не е доказ.",
     "Bashkëngjit origjinalet me datë në dosje; një përmbledhje nuk është provë.")
_add("brief.reader_skip",
     "You can skip the rest; these are the ones being widely carried.",
     "Другото можеш да го прескокнеш; овие се оние што се пренесуваат широко.",
     "Pjesën tjetër mund ta kalosh; këto janë ato që përcillen gjerësisht.")
_add("brief.nothing.reader",
     "Nothing new to read yet.",
     "Засега нема ништо ново за читање.",
     "Ende s'ka asgjë të re për të lexuar.")
_add("brief.nothing.operator",
     "No urgent action. Continue monitoring the watchlist and source health.",
     "Нема итно дејство. Продолжи да ја следиш листата и состојбата на изворите.",
     "S'ka veprim urgjent. Vazhdo të ndjekësh listën dhe gjendjen e burimeve.")
_add("brief.verify.reader",
     "Open the original article when you want the full story.",
     "Отвори ја оригиналната статија кога сакаш целата приказна.",
     "Hap artikullin origjinal kur dëshiron lajmin e plotë.")
_add("brief.verify.operator",
     "Verify dates, names, numbers, and legal claims against the original URLs "
     "before external use.",
     "Провери ги датумите, имињата, бројките и правните тврдења според "
     "оригиналните врски пред надворешна употреба.",
     "Verifiko datat, emrat, shifrat dhe pretendimet juridike sipas lidhjeve "
     "origjinale para përdorimit të jashtëm.")


# ---------------------------------------------------------------------
# The reader's digest
# ---------------------------------------------------------------------

_add("digest.window.today",
     "today",
     "денес",
     "sot")
_add("digest.window.days",
     "in the last {days} days",
     "во последните {days} дена",
     "në {days} ditët e fundit")
_add("digest.nothing.headline",
     "Nothing new {window} about what you follow.",
     "Нема ништо ново {window} за она што го следиш.",
     "Asgjë e re {window} për atë që ndjek.")
_add("digest.nothing.summary",
     "No story from the outlets we collect mentioned your topics {window}. "
     "That does not always mean nothing happened.",
     "Ниту една приказна од медиумите што ги собираме не ги спомна твоите теми "
     "{window}. Тоа не значи секогаш дека ништо не се случило.",
     "Asnjë lajm nga mediat që mbledhim nuk i përmendi temat e tua {window}. "
     "Kjo nuk do të thotë gjithmonë se s'ndodhi asgjë.")
_add("digest.headline.named",
     "{name} is in the news {window}.",
     "{name} е во вестите {window}.",
     "{name} është në lajme {window}.")
_add("digest.headline.counted.one",
     "{count} story {window} about what you follow.",
     "{count} приказна {window} за она што го следиш.",
     "{count} lajm {window} për atë që ndjek.")
_add("digest.headline.counted.many",
     "{count} stories {window} about what you follow.",
     "{count} приказни {window} за она што го следиш.",
     "{count} lajme {window} për atë që ndjek.")
_add("digest.count.one",
     "{count} story {window} about what you follow, from {outlets}.",
     "{count} приказна {window} за она што го следиш, од {outlets}.",
     "{count} lajm {window} për atë që ndjek, nga {outlets}.")
_add("digest.count.many",
     "{count} stories {window} about what you follow, from {outlets}.",
     "{count} приказни {window} за она што го следиш, од {outlets}.",
     "{count} lajme {window} për atë që ndjek, nga {outlets}.")
_add("digest.outlets.one",
     "{count} outlet",
     "{count} медиум",
     "{count} media")
_add("digest.outlets.many",
     "{count} outlets",
     "{count} медиуми",
     "{count} media")
_add("digest.confirmed.one",
     "{count} of them was carried by several outlets.",
     "{count} од нив беше пренесена од повеќе медиуми.",
     "{count} prej tyre u përcoll nga disa media.")
_add("digest.confirmed.many",
     "{count} of them were carried by several outlets.",
     "{count} од нив беа пренесени од повеќе медиуми.",
     "{count} prej tyre u përcollën nga disa media.")
_add("digest.single.one",
     "{count} has been reported by only one outlet so far.",
     "{count} е пренесена засега само од еден медиум.",
     "{count} është raportuar deri tani vetëm nga një media.")
_add("digest.single.many",
     "{count} have been reported by only one outlet so far.",
     "{count} се пренесени засега само од еден медиум.",
     "{count} janë raportuar deri tani vetëm nga një media.")
_add("digest.why.followed",
     "You follow {term}.",
     "Го следиш {term}.",
     "Ti ndjek {term}.")
_add("digest.why.generic",
     "This matched one of the topics you follow.",
     "Ова се совпадна со една од темите што ги следиш.",
     "Kjo u përputh me një nga temat që ndjek.")
_add("digest.reach.unknown",
     "We have not yet checked whether other outlets carried this.",
     "Сè уште не провериме дали други медиуми го пренеле ова.",
     "Ende s'kemi kontrolluar nëse media të tjera e kanë përcjellë këtë.")
_add("digest.reach.many",
     "{count} outlets have reported this.",
     "{count} медиуми го пренеле ова.",
     "{count} media e kanë raportuar këtë.")
_add("digest.reach.two",
     "Two outlets have reported this.",
     "Два медиума го пренеле ова.",
     "Dy media e kanë raportuar këtë.")
_add("digest.reach.one",
     "Only one outlet has reported this so far, so treat it as unconfirmed.",
     "Засега го пренел само еден медиум, па третирај го како непотврдено.",
     "Deri tani e ka raportuar vetëm një media, prandaj trajtoje si të pakonfirmuar.")
_add("digest.note",
     "This covers the Macedonian outlets NewsIntel collects, not everything "
     "published. Open the original article for the full story.",
     "Ова ги опфаќа македонските медиуми што ги собира NewsIntel, не сè што е "
     "објавено. Отвори ја оригиналната статија за целата приказна.",
     "Kjo përfshin mediat maqedonase që mbledh NewsIntel, jo gjithçka që "
     "publikohet. Hap artikullin origjinal për lajmin e plotë.")


__all__ = [
    "DEFAULT_LANGUAGE", "LANGUAGES", "MissingPhrase", "PHRASES", "SEVERITIES",
    "by_severity", "counted", "phrase", "resolve_language", "severity_key",
]

# ---------------------------------------------------------------------------
# The free weekly brief
#
# Only the headline. Everything else the brief says -- the opening,
# the spread sentence, the disclaimer, and the month names in the
# window -- was already translated in `src/delivery/brief_email.py`
# and already going out to subscribers. A first pass added a second
# copy of all of it here, which is how a product ends up saying
# "портал" in the email and "медиум" on the page for the same
# sentence. `weekly_brief_text` renders through the email's table
# instead, and this is the one line that had no home.
# ---------------------------------------------------------------------------

_add("weekly.headline",
     "North Macedonia: the week of {window}",
     "Северна Македонија: неделата од {window}",
     "Maqedonia e Veriut: java e {window}")
