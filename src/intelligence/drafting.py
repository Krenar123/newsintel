"""Turning source-backed evidence into text a client can publish.

Everything here is a pure function of the evidence it is handed: no
database, no HTTP, no model call. The grounded-AI drafts live in
src/intelligence/grounded_ai.py; these are the deterministic templates
that exist whether or not a provider is configured, which is why the
product still produces something when the key is missing.

Each language is written out in full rather than translated from the
English. A client approves one text and publishes it, so a draft must
never borrow another language's wording.
"""

from typing import Optional


def party_briefing_strategy(
    topic: str,
    objective: Optional[str],
    audience: Optional[str],
    tone: Optional[str],
    evidence_brief: list[dict],
    citation_pack: list[dict],
    claim_support_matrix: list[dict],
    claims_to_verify: list[str],
    do_not_say: list[str],
    risk_warnings: list[str],
    legal_context: list[dict],
    grounding_contract: dict,
    attack_categories: dict,
    source_count: int,
    article_count: int,
) -> dict:
    """Build a press-conference strategy without inventing beyond stored evidence."""
    legal_review_required = bool(
        grounding_contract.get("legal_review_required")
        or any(item.get("requires_lawyer_review") for item in legal_context)
    )
    unsupported = [
        item.get("claim")
        for item in claim_support_matrix
        if item.get("status") == "unsupported_by_current_data" and item.get("claim")
    ][:5]
    # A burst belongs on this list, not on the supported one. Scored
    # only on "single_source" it landed on neither, so a claim four
    # outlets carried in one moment vanished from the talking points
    # and from the warnings alike.
    single_source = [
        item.get("claim")
        for item in claim_support_matrix
        if item.get("status") in ("single_source", "same_moment") and item.get("claim")
    ][:5]
    supported = [
        item.get("claim")
        for item in claim_support_matrix
        if item.get("status") == "source_supported" and item.get("claim")
    ][:5]
    top_attack = None
    if attack_categories:
        top_attack = sorted(attack_categories.items(), key=lambda row: row[1], reverse=True)[0][0].replace("_", " ")

    if grounding_contract.get("decision") == "hold" or unsupported or legal_review_required:
        public_posture = "Internal prep until review clears blockers"
        publication_gate = "Do not use final public language until unsupported and legal-review items are cleared."
    elif source_count >= 2 and citation_pack:
        public_posture = "Cited press-conference frame"
        publication_gate = "Usable for press prep if every factual line keeps a citation or source reference attached."
    else:
        public_posture = "Holding frame only"
        publication_gate = "Use a short position statement and avoid detailed claims until more source evidence is available."

    first_source = citation_pack[0] if citation_pack else {}
    primary_line = (
        f"For {audience or 'the public'}, keep the main line on {topic}: "
        f"{objective or 'we will speak with facts, dates, and source-backed claims'}."
    )
    if first_source:
        primary_line += f" Start from [{first_source.get('label')}] {first_source.get('source_name')} and do not go beyond what that source reports."

    opening_frame = (
        f"The stored database found {article_count} relevant items across {source_count} sources for {topic}."
        + (f" The main attack/risk theme to prepare for is {top_attack}." if top_attack else "")
    )

    evidence_to_use = [{
        "label": item.get("label"),
        "source_name": item.get("source_name"),
        "claim": item.get("claim") or item.get("inline"),
        "url": item.get("url"),
        "safe_use": item.get("safe_use"),
    } for item in citation_pack[:5]]

    return {
        "public_posture": public_posture,
        "decision": grounding_contract.get("decision") or "caution",
        "primary_line": primary_line,
        "opening_frame": opening_frame,
        "message_angle": (
            f"Address {top_attack} calmly with citations and no counter-accusations."
            if top_attack else
            "Lead with the party position, then source-backed facts, then what should happen next."
        ),
        "publication_gate": publication_gate,
        "tone_guidance": tone or "statesmanlike",
        "evidence_to_use": evidence_to_use,
        "supported_claims": supported,
        "claims_to_avoid": [
            *unsupported,
            *single_source,
            *claims_to_verify[:4],
            *do_not_say[:4],
        ][:10],
        "questions_to_answer_before_publish": [
            "Which exact source or document supports each factual sentence?",
            "Which claims are single-source and need softer wording?",
            "Does any line imply criminality, corruption, illegality, or constitutional/legal conclusions?",
            "What is the one action the party wants the public or institutions to take?",
        ],
        "operator_notes": [
            "Keep the press statement shorter than the internal briefing.",
            "Use citations for factual claims and avoid legal conclusions without counsel.",
            *risk_warnings[:3],
        ][:6],
    }


def _party_press_translations(
    topic: str,
    strongest: str,
    source_name: str,
    legal_area: Optional[str],
) -> dict:
    """Macedonian and Albanian versions of the two publishable drafts.

    Written per language rather than translated from the English, for the
    same reason the response templates are: a client approves one text and
    publishes it, so a sentence must not borrow another language's wording.
    Only the press statement and the social response are here. The rebuttal
    and the Q&A are instructions to a spokesperson, not text to publish.

    The topic, the strongest sourced claim and the source name are data and
    pass through as they stand -- a claim stays in the language its source
    wrote it in, which is the same rule the evidence quotes follow.

    These strings still need a native speaker's review before a client
    publishes them, as the Albanian response templates do.
    """
    mk_legal = (
        f"\u041f\u0440\u0430\u0432\u043d\u0430 \u0440\u0435\u0444\u0435\u0440\u0435\u043d\u0446\u0430 \u0437\u0430 \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430: {legal_area}."
        if legal_area else
        "\u041f\u0440\u0430\u0432\u043d\u0438\u043e\u0442 \u043a\u043e\u043d\u0442\u0435\u043a\u0441\u0442 \u043d\u0435 \u0435 \u043f\u043e\u0442\u0432\u0440\u0434\u0435\u043d \u0432\u043e \u043e\u0432\u043e\u0458 \u0431\u0440\u0438\u0444\u0438\u043d\u0433; \u043f\u0440\u043e\u0432\u0435\u0440\u0435\u0442\u0435 \u0441\u043e \u043e\u0444\u0438\u0446\u0438\u0458\u0430\u043b\u043d\u0438 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0438 \u0438\u043b\u0438 \u0441\u043e \u0430\u0434\u0432\u043e\u043a\u0430\u0442."
    )
    sq_legal = (
        f"Referenc\u00eb juridike p\u00ebr verifikim: {legal_area}."
        if legal_area else
        "Konteksti juridik nuk \u00ebsht\u00eb konfirmuar n\u00eb k\u00ebt\u00eb brifing; verifikojeni me dokumente zyrtare ose me avokat."
    )
    return {
        "mk": {
            "press_statement": (
                f"\u041d\u0430\u0448\u0438\u043e\u0442 \u0441\u0442\u0430\u0432 \u0437\u0430 {topic} \u0441\u0435 \u0432\u043e\u0434\u0438 \u043e\u0434 \u0458\u0430\u0432\u043d\u0438\u043e\u0442 \u0438\u043d\u0442\u0435\u0440\u0435\u0441 \u0438 \u043e\u0434 \u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d\u0438 \u0438\u043d\u0444\u043e\u0440\u043c\u0430\u0446\u0438\u0438. "
                f"\u0414\u043e\u0441\u0435\u0433\u0430\u0448\u043d\u0430\u0442\u0430 \u0438\u0437\u0432\u043e\u0440\u043d\u0430 \u0442\u0440\u0430\u0433\u0430 \u0432\u043a\u043b\u0443\u0447\u0443\u0432\u0430: {strongest} ({source_name}). "
                "\u040c\u0435 \u0441\u0435 \u043f\u043e\u0442\u043f\u0438\u0440\u0430\u043c\u0435 \u043d\u0430 \u0444\u0430\u043a\u0442\u0438, \u0434\u0430\u0442\u0443\u043c\u0438 \u0438 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0438, \u0438 \u045c\u0435 \u043a\u043e\u0440\u0438\u0433\u0438\u0440\u0430\u043c\u0435 \u0441\u0435\u043a\u043e\u0458 \u043d\u0435\u043f\u043e\u0442\u043a\u0440\u0435\u043f\u0435\u043d \u043d\u0430\u0432\u043e\u0434."
            ),
            "short_social_response": (
                f"\u0417\u0430 {topic}: \u045c\u0435 \u043e\u0434\u0433\u043e\u0432\u043e\u0440\u0438\u043c\u0435 \u0441\u043e \u0444\u0430\u043a\u0442\u0438, \u043d\u0435 \u0441\u043e \u0448\u043f\u0435\u043a\u0443\u043b\u0430\u0446\u0438\u0438. "
                f"\u041d\u0430\u0448\u0438\u043e\u0442 \u0442\u0438\u043c \u0458\u0430 \u043f\u0440\u0435\u0433\u043b\u0435\u0434\u0443\u0432\u0430 \u0438\u0437\u0432\u043e\u0440\u043d\u0430\u0442\u0430 \u043f\u043e\u043a\u0440\u0438\u0435\u043d\u043e\u0441\u0442 \u0438 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0438\u0442\u0435. {mk_legal}"
            ),
        },
        "sq": {
            "press_statement": (
                f"Q\u00ebndrimi yn\u00eb p\u00ebr {topic} udh\u00ebhiqet nga interesi publik dhe nga informacioni i verifikuar. "
                f"Gjurma aktuale e burimeve p\u00ebrfshin: {strongest} ({source_name}). "
                "Do t\u00eb mb\u00ebshtetemi n\u00eb fakte, data dhe dokumente, dhe do t\u00eb korrigjojm\u00eb \u00e7do pretendim t\u00eb pamb\u00ebshtetur."
            ),
            "short_social_response": (
                f"P\u00ebr {topic}: do t\u00eb p\u00ebrgjigjemi me fakte, jo me spekulime. "
                f"Ekipi yn\u00eb po shqyrton mbulimin e burimuar dhe dokumentet. {sq_legal}"
            ),
        },
    }


def party_draft_outputs(
    topic: str,
    objective: Optional[str],
    audience: Optional[str],
    tone: Optional[str],
    evidence_brief: list[dict],
    claims_to_verify: list[str],
    legal_context: list[dict],
    briefing_strategy: Optional[dict] = None,
) -> dict:
    """Build structured communications drafts from source-backed inputs only."""
    briefing_strategy = briefing_strategy or {}
    audience_text = audience or "the public"
    tone_text = tone or "statesmanlike"
    strongest = evidence_brief[0]["claim"] if evidence_brief else "the currently available sourced coverage"
    source_name = evidence_brief[0]["source_name"] if evidence_brief else "stored sources"
    legal_note = (
        f"Legal reference to verify: {legal_context[0].get('area')}."
        if legal_context else
        "Legal context is not confirmed in this briefing; verify with official documents or counsel."
    )
    press_statement = (
        f"{briefing_strategy.get('primary_line') or f'Our position on {topic} is guided by the public interest and by verified information.'} "
        f"The current source trail includes {strongest} ({source_name}). "
        f"{briefing_strategy.get('publication_gate') or 'We will rely on facts, dates, and documents, and we will correct any unsupported claims.'}"
    )
    social_response = (
        f"On {topic}: we will respond with facts, not speculation. "
        f"{briefing_strategy.get('opening_frame') or 'Our team is reviewing sourced coverage and documents.'} {legal_note}"
    )
    rebuttal = (
        f"If attacked on {topic}, answer in a {tone_text} tone: {briefing_strategy.get('message_angle') or 'acknowledge the claim, cite the source trail'}, "
        "separate reported allegations from proven facts, and ask opponents to provide evidence for factual accusations."
    )
    qa_prep = [
        {
            "question": f"What is your strongest evidence on {topic}?",
            "answer": f"Use the source trail first: {strongest} ({source_name}). Do not go beyond what the article or document says.",
        },
        {
            "question": "Is this legally confirmed?",
            "answer": legal_note,
        },
        {
            "question": "What still needs verification?",
            "answer": claims_to_verify[0] if claims_to_verify else "Verify dates, names, numbers, and official documents before speaking.",
        },
    ]
    return {
        "press_statement": press_statement,
        "short_social_response": social_response,
        # Guidance for whoever speaks, not text to publish. The panel keeps
        # these apart from the drafts for that reason.
        "attack_rebuttal": rebuttal,
        "qa_prep": qa_prep,
        "translations": _party_press_translations(
            topic=topic,
            strongest=strongest,
            source_name=source_name,
            legal_area=legal_context[0].get("area") if legal_context else None,
        ),
    }


def response_draft_version(
    version_id: str,
    tone: str,
    use_case: str,
    status: str,
    public_readiness: str,
    target: str,
    text: str,
    language: str = "en",
) -> dict:
    """Return an auditable response draft version.

    ``mk_text`` and ``sq_text`` are only set when this draft has a reviewed
    version in that language.
    """
    risk_level = "high" if status == "legal_review" or public_readiness == "hold" else "medium" if public_readiness == "caution" else "low"
    return {
        "version_id": version_id,
        "tone": tone,
        "use_case": use_case,
        "status": status,
        "public_readiness": public_readiness,
        "risk_level": risk_level,
        "language": language,
        "text": text,
        "mk_text": _mk_response_template(version_id, target),
        "sq_text": _sq_response_template(version_id, target),
    }


def _mk_response_template(version_id: str, target: str) -> Optional[str]:
    """Conservative Macedonian-facing response templates without unsourced claims.

    Returns None for a draft with no reviewed Macedonian version. Substituting
    another version's wording would let a client approve one text and publish
    a different one.
    """
    templates = {
        "holding_statement": (
            f"Ги следиме последните тврдења поврзани со {target}. "
            "Јавноста заслужува точни информации, затоа ги проверуваме конкретните наводи и ќе одговориме со факти, извори и датуми. "
            "Бараме сите јавни изјави да се темелат на проверени информации."
        ),
        "firm_rebuttal": (
            f"Тврдењата што се шират за {target} не смеат да се претставуваат како факт без докази. "
            "Ги отфрламе неподдржаните наводи и повикуваме секој што изнесува фактички тврдења да ги поткрепи со документи и проверливи извори."
        ),
        "request_correction": (
            f"Бараме изворот да ја појасни или коригира изјавата поврзана со {target}. "
            "Доколку се изнесуваат фактички наводи, тие треба да бидат поткрепени со докази и претставени одговорно."
        ),
        "press_qa_answer": (
            f"Нашиот став за {target} е дека мора јасно да се одвојат фактите од шпекулациите. "
            "Ќе се повикуваме само на извори, датуми и документи што можат да се проверат."
        ),
        "legal_review_hold": (
            "Бидејќи наводите може да засегаат углед и правни прашања, го зачувуваме доказниот материјал и ќе одговориме по правна проверка. "
            "До тогаш, бараме да не се повторуваат непроверени обвинувања."
        ),
    }
    return templates.get(version_id)


def _sq_response_template(version_id: str, target: str) -> Optional[str]:
    """Conservative Albanian-facing response templates without unsourced claims.

    Mirrors the Macedonian set: North Macedonia's Albanian-language clients
    should not have to publish in a second language. Returns None for a draft
    with no reviewed Albanian version, for the same reason as the Macedonian
    lookup above.
    """
    templates = {
        "holding_statement": (
            f"Po ndjekim pretendimet e fundit lidhur me {target}. "
            "Publiku meriton informacion të saktë, prandaj po verifikojmë pretendimet konkrete dhe do të përgjigjemi me fakte, burime dhe data. "
            "Kërkojmë që çdo deklaratë publike të bazohet në informacione të verifikuara."
        ),
        "firm_rebuttal": (
            f"Pretendimet që po përhapen për {target} nuk guxojnë të paraqiten si fakt pa prova. "
            "I hedhim poshtë pretendimet e pambështetura dhe i bëjmë thirrje kujtdo që paraqet pretendime faktike t'i mbështesë me dokumente dhe burime të verifikueshme."
        ),
        "request_correction": (
            f"Kërkojmë që burimi ta sqarojë ose ta korrigjojë deklaratën lidhur me {target}. "
            "Nëse paraqiten pretendime faktike, ato duhet të mbështeten me prova dhe të paraqiten në mënyrë të përgjegjshme."
        ),
        "press_qa_answer": (
            f"Qëndrimi ynë për {target} është se faktet duhet të ndahen qartë nga spekulimet. "
            "Do t'u referohemi vetëm burimeve, datave dhe dokumenteve që mund të verifikohen."
        ),
        "legal_review_hold": (
            "Meqenëse pretendimet mund të prekin reputacionin dhe çështje juridike, po ruajmë materialin provues dhe do të përgjigjemi pas shqyrtimit juridik. "
            "Deri atëherë, kërkojmë që akuzat e paverifikuara të mos përsëriten."
        ),
    }
    return templates.get(version_id)
