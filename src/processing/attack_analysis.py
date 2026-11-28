"""Conservative attack-relation extraction for MK/SQ/EN political coverage."""

import re
from typing import Iterable


CATEGORY_TERMS = {
    "corruption": [
        "corruption", "bribe", "tender", "abuse of office",
        "корупција", "поткуп", "тендер", "злоупотреба",
        "korrupsion", "ryshfet", "tender", "keqpërdor",
    ],
    "crime_legal": [
        "criminal", "crime", "investigation", "arrest", "trial", "accused",
        "криминал", "истрага", "апсење", "судење", "обвин",
        "krim", "hetim", "arrest", "gjykim", "akuz",
    ],
    "ethics_nepotism": [
        "nepotism", "conflict of interest", "clientelism",
        "непотизам", "судир на интереси", "клиентелизам",
        "nepotizëm", "konflikt interesi", "klientelizëm",
    ],
    "competence": [
        "incompetent", "failure", "resign", "scandal",
        "неспособ", "неуспех", "оставка", "скандал", "афера",
        "paaft", "dështim", "dorëheq", "skandal",
    ],
    "personal_attack": [
        "liar", "traitor", "shame", "hypocrite", "attacked",
        "лажго", "предавник", "срам", "лицемер", "нападна",
        "gënjeshtar", "tradhtar", "turp", "hipokrit", "sulmoi",
    ],
}

#: Stems rather than whole words. Macedonian and Albanian inflect the verb
#: for person, tense and voice, and a list of surface forms is a list of the
#: handful somebody thought of: `обвини` was here and `обвинија`, `обвинил`
#: and `обвинети` were not. Each stem is matched at a word boundary, so a
#: stem is allowed to be short.
ATTACK_STEMS = (
    # Macedonian
    "обвин",            # обвини, обвинува, обвинија, обвинување, обвинет
    "критик",           # критикува, критикуваше, критика, искритикува
    "нападн",           # нападна, нападнат, нападнаа
    "напаѓа",
    "прозв", "прозив",  # го прозва, прозивки -- called out, in this register
    "бара оставка", "побара оставка",
    # Albanian
    "akuz",             # akuzoi, akuzon, akuzuan, akuza, akuzuar
    "kritik",           # kritikoi, kritikon, kritikuar, kritikë
    "sulm",             # sulmoi, sulmuan, sulm
    "kërkoi dorëheqjen", "kërkon dorëheqjen",
    "kërcën",           # kërcënim, kërcënon -- a threat is an attack
    # English, for the wire copy these outlets republish
    "accus", "criticis", "criticiz", "attacked", "called for resignation",
)

#: Words that are the attack themselves. Parliamentary exchanges here are
#: conducted largely in nouns -- "Мицкоски е лажго и манипулатор", "кодош и
#: предавник" -- and a rule that waits for a verb of accusing reads those as
#: nothing happening. Deliberately short, and deliberately only insults: no
#: crime vocabulary, or every police report would be an attack on the police.
EPITHET_STEMS = (
    # Macedonian
    "лаж",              # лажго, лаже, лажеш, лаги, лажни
    "предавник", "предавничк", "кодош", "лицемер", "манипулатор",
    "неспособ", "измамник", "закан",
    # Albanian
    "gënjesht", "tradhtar", "hipokrit", "manipulues", "paaft", "mashtrues",
    # English
    "liar", "traitor", "hypocrite", "incompetent",
)

#: Words that begin with an attack stem and are not an attack. The one that
#: matters is the prosecutor: `обвинител` and `обвинителство` start with
#: `обвин`, so before this list every article that so much as named the
#: Public Prosecutor's Office carried an "explicit attack verb" -- including
#: the sentence "колективните договори во здравството, образованието,
#: администрацијата, судството и обвинителството". Measured on the eval set,
#: that one word accounted for a third of everything the extractor reported.
NOT_A_MARKER = (
    "обвинител",   # обвинител, обвинителство, обвинителка, обвинителски
    "akuzuari",    # the accused, as a noun
)

_WORD_TAIL = re.compile(r"\w*", re.UNICODE)
_MARKER_RES = tuple(
    (kind, re.compile(rf"(?<!\w){re.escape(stem)}", re.UNICODE))
    for kind, stems in (("verb", ATTACK_STEMS), ("epithet", EPITHET_STEMS))
    for stem in stems
)

QUOTE_RE = re.compile(r"[\"“„']([^\"“”„']{18,360})[\"“”„']")


GENERIC_ACCUSATION_TERMS = {
    "accused",
    "\u043e\u0431\u0432\u0438\u043d",
    "akuz",
}


def detect_attack_categories(text: str) -> list[str]:
    lowered = (text or "").casefold()
    categories = []
    for category, terms in CATEGORY_TERMS.items():
        matched = [term for term in terms if term.casefold() in lowered]
        if not matched:
            continue
        if category == "crime_legal" and not any(
            term.casefold() not in GENERIC_ACCUSATION_TERMS
            for term in matched
        ):
            continue
        categories.append(category)
    return categories


def analyze_attack_text(
    title: str,
    content: str,
    target: str,
    target_aliases: Iterable[str] = (),
    candidate_attackers: Iterable[str] = (),
) -> dict:
    """Extract only relations supported by an explicit sentence in the text."""
    full_text = ". ".join(part.strip().rstrip(".") for part in (title or "", content or "") if part and part.strip())
    target_forms = _unique([target, *target_aliases])
    sentences = _sentences(full_text)
    candidate_names = _unique(candidate_attackers)
    relevant = _relevant_sentence(sentences, target_forms, candidate_names)
    target_present = bool(relevant)
    explicit_verb = _first_marker(relevant or "")
    categories = detect_attack_categories(relevant or "")

    # Direction. Without this the product tells a party that it was
    # attacked on the strength of a sentence reporting the party's own
    # press conference.
    target_is_speaker = bool(
        explicit_verb and _target_is_the_speaker(relevant or "", target_forms, candidate_names)
    )
    attacker = None
    # Only a verb of accusing puts somebody in front of it. An insult --
    # "Мицкоски е лажго" -- has no subject position, and the nearest name
    # before it is as likely to be whoever is being talked about: on the
    # eval set that rule was wrong as often as it was right. An insult can
    # say that an attack happened; it cannot say who made it.
    if target_present and explicit_verb and explicit_verb[2] == "verb" and not target_is_speaker:
        attacker = _attacker_before_marker(
            relevant,
            candidate_names,
            target_forms,
        ) or _attacker_after_passive(
            relevant,
            candidate_names,
            target_forms,
            *explicit_verb[:2],
        )
    # A client-facing attack requires a supported relation: the target and an
    # explicit attack verb in one sentence, plus a named attacker before it.
    # This deliberately favors precision over recall for public-response work.
    is_attack = bool(target_present and explicit_verb and attacker and not target_is_speaker)
    # Naming nobody is the right answer when nobody can be named. Reporting
    # nothing is not. The caller used to see only `is_attack`, so a sentence
    # saying in plain words that the client was accused of something -- with
    # the accuser absent from `candidate_attackers` because no reviewer has
    # approved the name yet -- left the client's panel reading zero.
    unattributed_attack = bool(
        target_present and explicit_verb and not attacker and not target_is_speaker
    )
    quote = _quote_from_text(relevant) if is_attack else None

    confidence = 0.0
    if target_present:
        confidence += 0.25
    if categories:
        confidence += 0.20
    if explicit_verb:
        confidence += 0.20
    if relevant:
        confidence += 0.15
    if attacker:
        confidence += 0.15
    if quote:
        confidence += 0.05

    return {
        "is_attack": is_attack,
        # An attack found but not attributed. Never both: `is_attack`
        # requires an attacker and this requires there to be none.
        "unattributed_attack": unattributed_attack,
        "target": target if target_present else None,
        "attacker": attacker,
        # The sentence is the finding whether or not anyone is named, and
        # it is the article's own words, not an assertion of ours.
        "allegation": (
            _clip(relevant, 420) if (is_attack or unattributed_attack) else None
        ),
        "quote": quote,
        "categories": categories,
        "confidence": round(min(confidence, 1.0), 2),
        "confidence_label": "high" if confidence >= 0.75 else "medium" if confidence >= 0.5 else "low",
        "extraction_basis": [
            label
            for present, label in (
                (target_present, "target_and_attack_in_same_sentence"),
                (target_is_speaker, "target_is_the_one_accusing"),
                (bool(explicit_verb) and explicit_verb[2] == "verb", "explicit_attack_verb"),
                (bool(explicit_verb) and explicit_verb[2] == "epithet", "insult_naming_the_target"),
                (bool(categories), "attack_category_terms"),
                (bool(attacker), "named_attacker_beside_attack_marker"),
                (bool(quote), "quoted_text"),
            )
            if present
        ],
    }


#: Endings that make the attack word a passive participle -- "обвинет",
#: "нападнат", "kritikuar". With one of these the name before the word is
#: the person it was done to, not the person who did it, so the direction
#: test below must not fire.
PASSIVE_ENDINGS = (
    "ен", "ена", "ено", "ени",
    "ет", "ета", "ето", "ети",
    "нат", "ната", "нато", "нати",
    "uar", "ue",
)

#: What stands immediately before the verb when the sentence is passive or
#: reflexive: "се обвинува", "беше нападнат", "u akuzua", "është kritikuar".
PASSIVE_CUES = (
    "се ", "беше ", "бил ", "била ", "биле ", "е ",
    "u ", "është ", "ishte ",
)


def _target_is_the_speaker(
    sentence: str,
    target_forms: list[str],
    candidates: Iterable[str],
) -> bool:
    """True when the sentence has the target doing the accusing.

    "СДСМ обвини дека Владата ја намалува поддршката за спортот" is not an
    attack on СДСМ, and a client watching СДСМ who is told it is one has
    been told the opposite of what happened. The test is positional and
    deliberately crude: the target is the last name before the attack word,
    nobody else stands between them, and the sentence is not passive.
    """
    lowered = sentence.casefold()
    marker = _first_marker(sentence)
    if marker is None:
        return False
    marker_index, marker_word, marker_kind = marker
    # An insult is aimed at whoever it names; there is no subject position
    # in front of it to misread.
    if marker_kind == "epithet" or marker_word.endswith(PASSIVE_ENDINGS):
        return False
    before = lowered[:marker_index]
    if before.endswith(PASSIVE_CUES):
        return False
    target_end = max(
        (before.rfind(form.casefold()) + len(form) for form in target_forms
         if form and form.casefold() in before),
        default=-1,
    )
    if target_end < 0:
        return False
    # Somebody else named between the target and the verb: they are the
    # likelier subject, and the existing attacker search will find them.
    gap = before[target_end:]
    for candidate in candidates:
        if candidate and candidate.casefold() in gap:
            return False
    return True


def _relevant_sentence(
    sentences: list[str],
    target_forms: list[str],
    candidates: Iterable[str] = (),
) -> str | None:
    best = None
    best_score = 0
    category_terms = [term for terms in CATEGORY_TERMS.values() for term in terms]
    for sentence in sentences:
        lowered = sentence.casefold()
        has_target = any(form.casefold() in lowered for form in target_forms if form)
        if not has_target:
            continue
        score = 2
        has_verb = bool(attack_markers(sentence))
        if has_verb:
            score += 3
        if has_verb or any(term.casefold() in lowered for term in category_terms):
            score += 2
        # A sentence where the target is the one accusing is still about
        # the target, so it stays eligible; it just loses to any sentence
        # where something was said against them.
        if has_verb and _target_is_the_speaker(sentence, target_forms, candidates):
            score -= 3
        if score > best_score or (score == best_score and len(sentence) > len(best or "")):
            best = sentence
            best_score = score
    return best if best_score >= 4 else None


#: The word that introduces the agent of a passive: "обвинет од Филипче",
#: "kritikuar nga Rrjeti". Without these the attacker of every passive
#: sentence stands on the wrong side of the verb and is never found.
AGENT_MARKERS = ("од ", "nga ", "by ")


def _attacker_after_passive(
    sentence: str,
    candidates: Iterable[str],
    target_forms: list[str],
    marker_index: int,
    marker_word: str,
) -> str | None:
    """`X беше обвинет од Y` -- Y comes after the verb, introduced by `од`."""
    if not marker_word.endswith(PASSIVE_ENDINGS):
        return None
    lowered = sentence.casefold()
    after_at = marker_index + len(marker_word)
    target_keys = {value.casefold() for value in target_forms if value}
    ranked = []
    for candidate in _unique(candidates):
        if not candidate or candidate.casefold() in target_keys:
            continue
        at = lowered.find(candidate.casefold(), after_at)
        if at < 0:
            continue
        lead_in = lowered[max(after_at, at - 12): at]
        if not lead_in.endswith(AGENT_MARKERS):
            continue
        ranked.append((at - after_at, -len(candidate), candidate))
    return min(ranked)[2] if ranked else None


def _attacker_before_marker(
    sentence: str,
    candidates: Iterable[str],
    target_forms: list[str],
) -> str | None:
    lowered = sentence.casefold()
    marker = _first_marker(sentence)
    marker_index = marker[0] if marker else -1
    if marker_index < 0:
        return None
    target_keys = {value.casefold() for value in target_forms if value}
    ranked = []
    for candidate in _unique(candidates):
        if not candidate or candidate.casefold() in target_keys:
            continue
        candidate_index = lowered.rfind(candidate.casefold(), 0, marker_index)
        if candidate_index < 0:
            continue
        distance = marker_index - (candidate_index + len(candidate))
        if 0 <= distance <= 140:
            ranked.append((distance, -len(candidate), candidate))
    return min(ranked)[2] if ranked else None


#: The noun forms of an accusation, by the stem they are built on.
#:
#: "Filipçe ka refuzuar akuzat se partinë e drejton nën ndikimin e
#: Zaev" is Filipçe rejecting an accusation, and the analyzer read it
#: as Filipçe making one against Zaev -- the nearest name before the
#: word, which is how a verb is attributed and not how a noun is. A
#: noun of accusation gets the treatment an insult already gets: it may
#: say an attack happened, it may not say who made it. Whose accusation
#: it is lives in a genitive or a subordinate clause, and the position
#: of the nearest name says nothing about it.
#:
#: Written as endings on the stems the marker list already holds,
#: because both languages build these productively, and matched
#: exactly: "нападна" is a verb that begins like the noun "нападот",
#: and "sulmoi" like "sulmi".
NOMINAL_TAILS = {
    # обвинување, обвинувања, обвинувањата -- the verbal noun
    "обвин": ("увањe", "ување", "увањето", "увања", "увањата"),
    # критика, критиките
    "критик": ("а", "ата", "и", "ите"),
    # akuza, akuzat, akuzave
    "akuz": ("a", "at", "ave", "es", "ës", "en", "ën"),
    "kritik": ("a", "at", "ave", "es", "ës"),
    "sulm": ("", "i", "it", "in", "et", "eve"),
    "accus": ("ation", "ations"),
    "criticis": ("m", "ms"),
    "criticiz": ("m", "ms"),
}


#: Verbs of answering an accusation rather than making one.
#:
#: The nominal rule above, applied on its own, cost three correct
#: attributions to remove one wrong one -- measured, not guessed. A
#: Macedonian genitive does name the author ("критиката на СДСМ кон
#: владата" is SDSM's criticism), so a noun of accusation is not
#: unattributable by itself. What makes it unattributable is somebody
#: answering it: the name beside the word is then the person it was
#: made against.
ANSWERING_STEMS = (
    "отфрли", "отфрла", "негира", "демантира", "демант", "одби", "одбива",
    "refuzo", "refuzua", "mohon", "mohoi", "mohua", "demanto", "hodhi poshte",
    "hodhi poshtë", "kundërshton", "kundershton",
    "reject", "denie", "denied", "denies", "dismiss",
)


def _is_nominal(word: str) -> bool:
    """Whether this marker names an accusation rather than making one."""
    for stem, tails in NOMINAL_TAILS.items():
        if word.startswith(stem) and word[len(stem):] in tails:
            return True
    return False


def _is_being_answered(lowered: str, position: int) -> bool:
    """Whether somebody is rejecting this accusation rather than making it.

    Looks only at what stands before the word in its own sentence: a
    rejection reported after it ("X accused Y, who denied it") leaves
    the accusation attributable to X.
    """
    sentence_start = max(
        lowered.rfind(mark, 0, position) for mark in (".", "!", "?", "\n")
    )
    before = lowered[max(0, sentence_start + 1): position]
    return any(stem in before for stem in ANSWERING_STEMS)


def attack_markers(text: str) -> list[tuple[int, str, str]]:
    """Every attack word in `text`, as (position, whole word, verb|epithet).

    Position and word are both taken from the casefolded string, which is
    also what the attacker search works on, so the two agree.
    """
    lowered = (text or "").casefold()
    hits = []
    for kind, pattern in _MARKER_RES:
        for match in pattern.finditer(lowered):
            tail = _WORD_TAIL.match(lowered, match.end())
            word = lowered[match.start(): tail.end() if tail else match.end()]
            if word.startswith(NOT_A_MARKER):
                continue
            if (
                kind == "verb"
                and _is_nominal(word)
                and _is_being_answered(lowered, match.start())
            ):
                # An accusation somebody is answering is not an
                # accusation they are making. It still says an attack
                # happened; it does not say who made it.
                kind = "epithet"
            hits.append((match.start(), word, kind))
    hits.sort()
    return hits


def _first_marker(text: str) -> tuple[int, str, str] | None:
    hits = attack_markers(text)
    return hits[0] if hits else None


def _quote_from_text(text: str | None) -> str | None:
    if not text:
        return None
    match = QUOTE_RE.search(text)
    return _clip(match.group(1).strip(), 320) if match else None


def _sentences(text: str) -> list[str]:
    return [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+|\n+", text or "")
        if part.strip()
    ]


def _unique(values: Iterable[str]) -> list[str]:
    seen = set()
    result = []
    for value in values:
        clean = " ".join(str(value or "").split())
        key = clean.casefold()
        if clean and key not in seen:
            seen.add(key)
            result.append(clean)
    return result


def _clip(value: str | None, limit: int) -> str | None:
    if not value:
        return None
    clean = " ".join(value.split())
    return clean if len(clean) <= limit else clean[: limit - 3].rstrip() + "..."
