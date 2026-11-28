# -*- coding: utf-8 -*-
"""What the client chat must not get wrong, and what the eval set must be.

Two kinds of test live here. The first kind guards the question set in
`evals/chat_answers`: a graded set that has drifted out of shape measures
nothing, and the shapes it must keep are not obvious from reading it. The
second kind guards each defect the set measured, with a sentence from the
corpus or the smallest version of one. The numbers are in that
directory's README; these are the properties that hold whatever the
numbers are.
"""

import json
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parent.parent / "evals" / "chat_answers"


def question_set():
    import yaml
    return yaml.safe_load((EVALS / "questions.yaml").read_text(encoding="utf-8"))


def judgements():
    rows = []
    for line in (EVALS / "judgements.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


class TestTheQuestionSet:
    def test_every_question_says_what_a_right_answer_looks_like(self):
        for question in question_set()["questions"]:
            expect = question["expect"]
            assert expect["modes"], f"{question['id']} accepts no mode"
            assert isinstance(expect["answerable"], bool)
            assert expect["recall"] in ("enumerated", "open", "not_applicable")

    def test_a_question_scored_on_recall_has_a_rule_and_a_gold_set(self):
        """Recall without an enumeration is recall against the retriever.

        An `enumerated` question promises that somebody listed the
        articles that answer it by a rule written from the question,
        read every one, and found at least one. Without that the
        denominator is whatever the system happened to return.
        """
        rows = judgements()
        for question in question_set()["questions"]:
            if question["expect"]["recall"] != "enumerated":
                continue
            assert question.get("gold", {}).get("rule"), f"{question['id']} has no rule"
            gold = [
                row for row in rows
                if row["question_id"] == question["id"]
                and row["relevant"] and row["in_rule"]
            ]
            assert gold, f"{question['id']} enumerates nothing relevant"

    def test_a_question_with_no_answer_is_not_also_scored_on_its_citations(self):
        """One failure, one number.

        A question the product should refuse is scored on the refusal.
        Judging its citations too would charge the same mistake twice and
        would make precision depend on how many articles an abstention
        printed.
        """
        unanswerable = {
            question["id"] for question in question_set()["questions"]
            if not question["expect"]["answerable"]
        }
        assert unanswerable, "the set has stopped testing abstention"
        judged = {row["question_id"] for row in judgements()}
        assert not (unanswerable & judged), (
            "judgements exist for a question that cannot be answered"
        )

    def test_the_starter_prompts_are_recorded_as_the_interface_sends_them(self):
        """Including the English labels inside Macedonian sentences.

        The dashboard composes three of its four buttons from watchlist
        and risk labels, which are stored in English. Tidying them up in
        the eval would measure a question the product never asks.
        """
        starters = [
            question for question in question_set()["questions"]
            if str(question["asked_as"]).startswith("starter.")
        ]
        assert len(starters) >= 8, "the buttons clients actually press are barely covered"
        assert any(
            question["language"] == "mk" and "attack signals" in question["question"]
            for question in starters
        ), "the English-label-in-a-Macedonian-question case has been edited away"

    def test_every_judgement_carries_the_title_it_was_made_from(self):
        """So a different corpus cannot be scored against these labels.

        Article ids are corpus-local. The runner compares each stored
        title with the one recorded here and stops if they differ.
        """
        for row in judgements():
            assert row["title"].strip(), f"{row['question_id']}:{row['article_id']}"
            assert row["source"].strip()

    def test_no_article_is_judged_twice_for_one_question(self):
        seen = set()
        for row in judgements():
            key = (row["question_id"], row["article_id"])
            assert key not in seen, f"{key} judged twice"
            seen.add(key)

    def test_the_set_covers_more_than_one_language(self):
        languages = {
            question["language"] for question in question_set()["questions"]
        }
        assert {"mk", "sq", "en"} <= languages

    def test_the_split_is_drawn_by_hash_and_not_by_hand(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from scripts.evaluate_chat_answers import split_of
        ids = [question["id"] for question in question_set()["questions"]]
        holdout = [item for item in ids if split_of(item) == "holdout"]
        assert holdout, "nothing is held out"
        assert len(holdout) < len(ids) / 2
        assert split_of(ids[0]) == split_of(ids[0]), "the split is not stable"


class TestWhatTheQuestionIsSearchedFor:
    """A question is asked with words; only some of them are about anything."""

    def test_a_macedonian_question_about_nothing_but_the_client_searches_for_nothing(self):
        """`Што е кажано за мене оваа недела?` has no subject in it.

        The first button on every dashboard. Left to the ranker, "оваа"
        and "недела" were the query: the top citation was an article
        about Sunday as a working day, and a bear in a library sat at
        number six, under a confidence of "high". Retrieving nothing is
        the honest outcome -- it is what lets the scope fallback answer
        with the client's own coverage.
        """
        from src.intelligence.retrieval import query_terms
        assert query_terms("Што е кажано за мене оваа недела?") == ()

    def test_an_english_question_does_not_search_for_its_auxiliaries(self):
        """`has`, `been`, `said`, `come`, `up`, `our`, `needs`.

        None of them was a stopword, and the only article in a
        Macedonian corpus carrying English words was one with a quoted
        English tweet in it -- a Formula One story. Every English
        starter prompt, on every English-language client, cited it and
        nothing else.
        """
        from src.intelligence.retrieval import query_terms
        for question in (
            "What has been said about me this week?",
            "Has this come up before?",
            "Which of our accounts needs attention?",
        ):
            assert query_terms(question) == (), question

    def test_an_albanian_question_about_nothing_but_the_client_searches_for_nothing(self):
        from src.intelligence.retrieval import query_terms
        assert query_terms("Çfarë është thënë për mua këtë javë?") == ()

    def test_the_subject_of_a_question_survives(self):
        """The lists must not eat the words that carry the question."""
        from src.intelligence.retrieval import query_terms
        assert "филипче" in query_terms("Кој го нападна Филипче во Собранието?")
        assert "алта" in query_terms("Што се случува со Алта банка?")
        assert "буџетот" in query_terms("Што кажа Мицкоски за буџетот?")
        assert "vlen" in query_terms("Cilat media shkruajnë për VLEN-in?")


class TestWordsThatCannotTellArticlesApart:
    """The guard for the asking words nobody put on a list."""

    @staticmethod
    def _pool(size, shared_word, rare_word_at, shared_share=1.0):
        """`shared_share` of the pool carries the common word.

        Half, by default in the tests that exercise the guard: a word in
        every document scores nothing anyway, so a fixture built that
        way cannot tell whether the guard is doing the work or the
        relevance floor is.
        """
        from src.intelligence.retrieval import RetrievalDocument
        documents = []
        carriers = max(1, round(size * shared_share))
        for index in range(size):
            carries = index < carriers or index == rare_word_at
            title = f"{shared_word if carries else 'друга'} наслов број {index}"
            if index == rare_word_at:
                title = f"{title} хидроцентрала"
            documents.append(RetrievalDocument(
                document_id=index + 1, title=title, source_id=index + 1,
            ))
        return documents

    def test_a_word_in_almost_every_article_does_not_order_anything(self):
        """`се` was in 99% of one client's window, `го` in 69%.

        A question whose only searchable words are those two was
        answered with whatever they happened to rank highest, under a
        confidence of "high". It is still the client's coverage and
        still worth showing -- a client who watches one subject has a
        window where every article carries its name -- but it is not an
        answer narrowed to the question, and the product now says so.
        """
        from src.intelligence.retrieval import rank_documents
        documents = self._pool(60, "вонреден", rare_word_at=None)
        outcome = rank_documents("вонреден", documents, limit=8)
        assert outcome.did_not_narrow
        assert outcome.results, "their own coverage is still worth showing"

    def test_a_word_that_narrows_is_preferred_to_one_that_does_not(self):
        from src.intelligence.retrieval import rank_documents
        documents = self._pool(60, "вонреден", rare_word_at=17, shared_share=0.5)
        outcome = rank_documents("вонреден хидроцентрала", documents, limit=8)
        assert not outcome.did_not_narrow
        # Only the one document the rare word picks out. The other 59
        # carry the common word and nothing else, and a list of 8 of
        # them is not an answer to a question about a power station.
        assert [item.document.document_id for item in outcome.results] == [18]

    def test_a_question_with_one_telling_word_still_answers(self):
        from src.intelligence.retrieval import rank_documents
        documents = self._pool(60, "вонреден", rare_word_at=17, shared_share=0.5)
        outcome = rank_documents("вонреден хидроцентрала", documents, limit=8)
        assert not outcome.abstained
        assert [item.document.document_id for item in outcome.results] == [18]

    def test_a_share_of_three_documents_says_nothing_about_a_word(self):
        """Two documents out of three is 67%, and means nothing.

        A rule phrased as a proportion throws away the word that
        matters whenever the pool is small -- a single story's cluster,
        a client whose window holds four articles. Here the question
        names a person in two of the three documents and a subject in
        one of them, and without a floor under the share the person is
        declared meaningless and the one document about both is ranked
        as though it were about neither.
        """
        from src.intelligence.retrieval import RetrievalDocument, rank_documents
        documents = [
            RetrievalDocument(document_id=1, source_id=1,
                              title="Мицкоски за буџетот во Собранието"),
            RetrievalDocument(document_id=2, source_id=2,
                              title="Мицкоски на средба во Брисел"),
            RetrievalDocument(document_id=3, source_id=3,
                              title="Сообраќајна несреќа кај Велес"),
        ]
        outcome = rank_documents("Што кажа Мицкоски за буџетот?", documents, limit=8)
        assert [item.document.document_id for item in outcome.results] == [1, 2]
        assert outcome.results[0].matched_word_count == 2


class TestHowFarBackAQuestionCanReach:
    """The window the client chose, not the newest corner of it."""

    @staticmethod
    def _workspace(tmp_path, article_count=40):
        import datetime as dt
        from src.models.database import (
            Article, Client, ClientType, ClientWatchlistItem, Source,
            SubscriptionPlan, WatchlistItemType, create_all_tables, get_engine,
            get_session_factory,
        )
        from src.search.normalization import search_blob

        engine = get_engine(f"sqlite:///{tmp_path}/window.db")
        create_all_tables(engine)
        session = get_session_factory(engine)()
        source = Source(
            name="Portal", url="https://portal.example",
            country_code="mk", language="mk",
        )
        account = Client(
            name="War room", email="war@example.com",
            client_type=ClientType.POLITICAL_PARTY,
            plan=SubscriptionPlan.PRO, country_code="mk", language="mk",
        )
        session.add_all([source, account])
        session.flush()
        item = ClientWatchlistItem(
            client_id=account.id, item_type=WatchlistItemType.KEYWORD,
            label="Party", value="партија",
        )
        session.add(item)
        start = dt.datetime(2026, 11, 1, 12, 0)
        for index in range(article_count):
            # The oldest article is the only one about the bank.
            subject = "хидроцентрала" if index == 0 else "состанок"
            title = f"партија {subject} {index}"
            session.add(Article(
                source_id=source.id, title=title, url=f"https://portal.example/{index}",
                content=f"{title} текст на статијата за партија.",
                published_at=start + dt.timedelta(hours=index),
                language="mk", search_text=search_blob(title, title),
                content_hash=f"hash-{index}", word_count=8,
            ))
        session.commit()
        return session, account, [item], dt.datetime(2026, 10, 27)

    def test_the_newest_articles_are_all_a_bare_read_can_reach(self, tmp_path):
        """What the cap does, stated as a test rather than as a surprise."""
        from src.search.client_articles import matching_watchlist_articles
        session, account, watchlist, since = self._workspace(tmp_path)
        newest = matching_watchlist_articles(session, account, watchlist, since, limit=5)
        assert len(newest) == 5
        assert all("хидроцентрала" not in article.title for article in newest)

    def test_narrowing_by_the_question_reaches_past_the_cap(self, tmp_path):
        """A fortnight-old bank failure, asked about from a busy window.

        On the eval corpus a party war room matched 744 articles in its
        thirty-day window and the newest hundred and twenty of them
        covered under three hours, so every question was answered from
        one evening. The restrictions line still told the client they
        were being answered over thirty days.
        """
        from src.search.client_articles import matching_watchlist_articles
        session, account, watchlist, since = self._workspace(tmp_path)
        found = matching_watchlist_articles(
            session, account, watchlist, since, limit=5,
            also_matching=["хидроцентрала"],
        )
        assert [article.title for article in found] == ["партија хидроцентрала 0"]

    def test_asking_for_words_that_cannot_be_searched_returns_nothing(self, tmp_path):
        """Not the newest articles instead.

        Falling back to recency here would answer a question nobody
        asked, with the confidence of a question somebody did.
        """
        from src.search.client_articles import matching_watchlist_articles
        session, account, watchlist, since = self._workspace(tmp_path)
        assert matching_watchlist_articles(
            session, account, watchlist, since, limit=5, also_matching=["   ", ""],
        ) == []


class TestWhichQuestionGotAnswered:
    """Routing, when the product writes part of the question itself."""

    def test_a_question_about_outlets_is_not_an_attack_timeline(self):
        """`Кои портали го движат personal attack signals?`

        The dashboard builds this button by pasting the client's own
        risk label into a Macedonian sentence, and the labels are stored
        in English. The router saw "attack" and answered with the attack
        mode; the client had asked which outlets were carrying it.
        """
        from src.api.main import _client_chat_mode
        assert _client_chat_mode(
            "Кои портали го движат personal attack signals?", "auto"
        ) == "sources"
        assert _client_chat_mode(
            "Which outlets are driving personal attack signals?", "auto"
        ) == "sources"

    def test_a_question_about_an_attack_still_reaches_the_attack_mode(self):
        from src.api.main import _client_chat_mode
        assert _client_chat_mode("Кој го нападна Филипче?", "auto") == "attacks"

    def test_asking_what_somebody_said_is_not_asking_for_help_saying_it(self):
        """`Која е реакцијата на СДСМ за парите за спортот?`

        A question about a reaction that happened was routed to the
        desk that drafts one, and the article carrying SDSM's actual
        reaction was never cited. The two are told apart by who the
        sentence is about: help is asked for in the first person.
        """
        from src.api.main import _client_chat_mode
        assert _client_chat_mode(
            "Која е реакцијата на СДСМ за парите за спортот?", "auto"
        ) != "response_help"

    def test_asking_for_help_with_a_response_still_reaches_it(self):
        """The prompt the workspace offers, in all three languages."""
        from src.api.main import _client_chat_mode
        for question in (
            "Што можам безбедно да кажам како одговор?",
            "What can I safely say in response?",
            "Çfarë mund të them si përgjigje?",
        ):
            assert _client_chat_mode(question, "auto") == "response_help", question


class TestWhatTheConfidenceIsAbout:
    def test_an_answer_the_question_did_not_reach_is_not_high_confidence(self):
        """Six articles from three sources, and none of them asked for.

        On the eval corpus "Што е кажано за мене оваа недела?" was
        answered with twelve articles from eight sources -- a bear in a
        library among them -- under a confidence of "high", computed
        from how many articles came back rather than from whether any
        of them was about the question.
        """
        from src.api.main import _chat_confidence_level
        assert _chat_confidence_level(
            source_count=8, article_count=12, query_coverage=0.5,
            answered_from_scope=True,
        ) == "medium"

    def test_an_answer_the_question_did_reach_still_can_be_high(self):
        from src.api.main import _chat_confidence_level
        assert _chat_confidence_level(
            source_count=8, article_count=12, query_coverage=0.5,
            answered_from_scope=False,
        ) == "high"

    def test_nothing_found_is_low_whatever_else_is_true(self):
        from src.api.main import _chat_confidence_level
        assert _chat_confidence_level(
            source_count=0, article_count=0, query_coverage=0.0,
            answered_from_scope=False,
        ) == "low"


class TestSayingWhatIsNotThere:
    """A question about something the corpus has never seen."""

    @staticmethod
    def _window():
        """A client's window: a tenth of it about Skopje, none about an
        earthquake. Sized so that "Скопје" is a word that tells some
        articles from others, which is what it is in a real window."""
        from src.intelligence.retrieval import RetrievalDocument
        documents = []
        for index in range(1, 41):
            city = "Скопје" if index <= 4 else f"Град{index}"
            documents.append(RetrievalDocument(
                document_id=index, source_id=index,
                title=f"{city} инвестира во училишта {index}",
            ))
        return documents

    def test_a_word_no_article_contains_is_reported(self):
        """`земјотрес` appears in no article in this corpus.

        The question was answered with eight articles about Skopje, and
        nothing in the answer said that the earthquake was not among
        them. A word the permitted scope does not contain is the one
        thing the product knows for certain about such a question.
        """
        from src.intelligence.retrieval import rank_documents
        outcome = rank_documents("земјотресот во Скопје", self._window(), limit=8)
        assert outcome.missing_terms == ("земјотресот",)
        assert outcome.results, "the Skopje coverage is still worth showing"

    def test_a_question_whose_every_word_is_present_reports_nothing_missing(self):
        from src.intelligence.retrieval import rank_documents
        assert rank_documents("Скопје", self._window(), limit=8).missing_terms == ()


class TestHowMuchOfTheQuestionWasAnswered:
    @staticmethod
    def _documents():
        from src.intelligence.retrieval import RetrievalDocument
        both = RetrievalDocument(
            document_id=1, source_id=1,
            title="Мицкоски за буџетот: двете години ќе бидат предизвик",
        )
        name_only = RetrievalDocument(
            document_id=2, source_id=2,
            title="Мицкоски, Мицкоски и пак Мицкоски на средба со Мицкоски",
            content="Мицкоски " * 40,
        )
        return [both, name_only]

    def test_a_second_report_of_the_whole_story_beats_a_loud_half_of_it(self):
        """Spreading across sources must not promote a partial match.

        One outlet carrying two reports of the thing asked about is
        penalised for being the same outlet twice -- rightly, a list of
        citations reads as a count of sources. Applied to the raw score
        that penalty let an article repeating one of the question's two
        words sixty times overtake the second report of the subject
        itself. The spread is an adjustment within one level of
        answering the question, not a reason to answer less of it.
        """
        from src.intelligence.retrieval import RetrievalDocument, rank_documents
        documents = [
            RetrievalDocument(document_id=1, source_id=1,
                              title="Мицкоски за буџетот во Собранието денеска"),
            RetrievalDocument(document_id=2, source_id=1,
                              title="Мицкоски и буџетот пред пратениците вечерва"),
            RetrievalDocument(document_id=3, source_id=3,
                              title="Буџетот, буџетот и пак буџетот на Собранието",
                              content="буџетот " * 60),
        ] + [
            RetrievalDocument(document_id=index, source_id=index,
                              title=f"Друга вест {index}")
            for index in range(4, 30)
        ]
        outcome = rank_documents("Што кажа Мицкоски за буџетот?", documents, limit=2)
        assert [item.document.document_id for item in outcome.results] == [1, 2]

    def test_a_document_carrying_both_words_comes_first(self):
        """One word repeated outscores two words mentioned once.

        Asked what the prime minister said about the budget, the chat
        put four articles that carry only his name above the ones about
        the budget, because a name in a title eight times scores higher
        than a name and a budget once each.
        """
        from src.intelligence.retrieval import rank_documents
        outcome = rank_documents(
            "Што кажа Мицкоски за буџетот?", self._documents(), limit=2,
        )
        assert [item.document.document_id for item in outcome.results] == [1, 2]
        assert outcome.results[0].matched_word_count == 2
        assert outcome.results[1].matched_word_count == 1

    def test_a_spelling_is_not_a_second_word(self):
        """`Мицкоски` and `mickoski` are one word asked for once.

        Every document is indexed in both scripts, so counting the
        transliteration separately let a document carrying half the
        question report full coverage.
        """
        from src.intelligence.retrieval import rank_documents
        outcome = rank_documents(
            "Што кажа Мицкоски за буџетот?", self._documents(), limit=2,
        )
        name_only = outcome.results[1]
        assert name_only.matched_terms == ("мицкоски", "mickoski")
        assert name_only.matched_word_count == 1
        assert name_only.query_coverage == 0.5


class TestWhenTheProductHasNothingOnTheSubject:
    """The fallback answers about the client, not about anything else."""

    def test_a_subject_outside_the_watchlist_is_not_swapped_for_one_inside_it(self):
        from src.api.main import _chat_uses_scope_context
        assert not _chat_uses_scope_context("Што пишуваат за земјотресот во Скопје?")
        assert not _chat_uses_scope_context("Кои портали го движат граѓански фронт?")

    def test_a_question_about_the_client_still_reaches_their_own_coverage(self):
        from src.api.main import _chat_uses_scope_context
        assert _chat_uses_scope_context("Who is criticizing me and why?")
        assert _chat_uses_scope_context("Што е кажано за мене оваа недела?")

    def test_two_ordinary_words_that_never_appear_together_are_reported(self):
        """`Граѓански Фронт` is a party; it is also two common words.

        The client's own watchlist offers the button, and nothing in
        the window mentions the party. Both words are ordinary enough to
        match separately -- "граѓански" in civic-society coverage,
        "фронт" in a war report -- so eight articles came back and read
        as coverage of the party.
        """
        from src.intelligence.retrieval import RetrievalDocument, rank_documents
        documents = [
            RetrievalDocument(
                document_id=1, source_id=1, title="Граѓански организации бараат измени",
            ),
            RetrievalDocument(
                document_id=2, source_id=2, title="Се отвора нов фронт во Северна Африка",
            ),
        ] + [
            RetrievalDocument(document_id=index, source_id=index, title=f"Вест {index}")
            for index in range(3, 25)
        ]
        outcome = rank_documents("Кои портали го движат граѓански фронт?", documents, limit=8)
        assert outcome.unmatched_together == ("граѓански", "фронт")

    def test_a_question_one_article_answers_whole_reports_nothing(self):
        from src.intelligence.retrieval import RetrievalDocument, rank_documents
        documents = [
            RetrievalDocument(
                document_id=1, source_id=1, title="Граѓански фронт бара оставка",
            ),
        ] + [
            RetrievalDocument(document_id=index, source_id=index, title=f"Вест {index}")
            for index in range(2, 25)
        ]
        outcome = rank_documents("Кои портали го движат граѓански фронт?", documents, limit=8)
        assert outcome.unmatched_together == ()


class TestWhatAClientIsTold:
    """End to end, because the point is what reaches the screen."""

    @staticmethod
    def _answer(tmp_path, question, also_watching=None):
        import datetime as dt
        from src.models.database import (
            Article, Client, ClientType, ClientWatchlistItem, Source,
            SubscriptionPlan, WatchlistItemType, create_all_tables, get_engine,
            get_session_factory,
        )
        from src.search.normalization import search_blob
        import src.api.main as api

        engine = get_engine(f"sqlite:///{tmp_path}/told.db")
        create_all_tables(engine)
        session = get_session_factory(engine)()
        source = Source(
            name="Portal", url="https://told.example", country_code="mk",
            language="mk",
        )
        account = Client(
            name="Figure", email="figure@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO, country_code="mk", language="mk",
        )
        session.add_all([source, account])
        session.flush()
        items = [
            ClientWatchlistItem(
                client_id=account.id, item_type=WatchlistItemType.KEYWORD,
                label="Алта банка", value="Алта банка, Алта",
            ),
            # A second covered subject, so that the first one's name is
            # not in every article this client can see. A window where
            # one word is in all of it cannot show whether a fix that
            # chooses between words is working.
            ClientWatchlistItem(
                client_id=account.id, item_type=WatchlistItemType.KEYWORD,
                label="Собрание", value="Собрание",
            ),
        ]
        if also_watching:
            # A second thing they are monitored for, with no coverage at
            # all -- which is the shape that matters, because the
            # dashboard offers a button for it regardless.
            items.append(ClientWatchlistItem(
                client_id=account.id, item_type=WatchlistItemType.KEYWORD,
                label=also_watching[0], value=also_watching[1],
            ))
        session.add_all(items)
        start = dt.datetime(2026, 11, 20, 9, 0)
        for index in range(42):
            title = (
                f"Алта банка под истрага, епизода {index}" if index < 12
                else f"Собрание расправа {index}"
            )
            session.add(Article(
                source_id=source.id, title=title,
                url=f"https://told.example/{index}",
                content=f"{title}. Народната банка одговара за влезот.",
                published_at=start + dt.timedelta(hours=index),
                language="mk", search_text=search_blob(title, title),
                content_hash=f"told-{index}", word_count=9,
            ))
        session.commit()
        try:
            return api._build_client_chat_response(
                db=session, client=account, watchlist=items, question=question,
                mode="auto", since=dt.datetime(2026, 11, 1),
                allow_wider_context=False, requested_wider_context=False,
                conversation_history=[], requested_days=30, effective_days=30,
            )
        finally:
            session.close()

    def test_a_subject_the_scope_has_never_carried_is_said_so(self, tmp_path):
        """Not swapped for the coverage the client does have.

        "Што пишуваат за земјотресот во Скопје?" was answered with
        eight articles about Skopje in a corpus with no earthquake in
        it, and nothing on the screen said the earthquake was missing.
        """
        payload = self._answer(tmp_path, "Што пишуваат за земјотресот во Скопје?")
        assert "земјотресот" in payload["unanswered"]["missing_terms"]
        assert any(
            line.startswith("No stored article in this scope contains:")
            and "земјотресот" in line
            for line in payload["restrictions"]
        ), payload["restrictions"]

    def test_a_question_the_scope_does_answer_says_nothing_is_missing(self, tmp_path):
        payload = self._answer(tmp_path, "Што се случува со Алта банка?")
        assert payload["unanswered"]["missing_terms"] == []
        assert payload["unanswered"]["not_together"] == []
        assert payload["citations"], "the Alta coverage is right there"

    def test_a_history_question_with_nothing_to_look_up_cites_nothing(self, tmp_path):
        """The answer already said there was no name to look up.

        It said it beside eight citations, which is what a history
        looks like. Either the product has a history or it does not.
        """
        payload = self._answer(tmp_path, "Дали ова се случило порано?")
        assert payload["unanswered"]["needs_a_subject"] is True
        assert payload["citations"] == []

    def test_a_watchlist_item_with_no_coverage_is_not_answered_with_another(
        self, tmp_path
    ):
        """Граѓански Фронт is on the watchlist and in no article.

        The dashboard offers the button because the item is there. The
        retry that makes "what is being said about me" work used to
        reach for the rest of the watchlist here, and answered a
        question about a party with coverage of a bank.
        """
        payload = self._answer(
            tmp_path, "Кои портали го движат граѓански фронт?",
            also_watching=("Граѓански Фронт", "Граѓански Фронт, ГФ"),
        )
        assert payload["citations"] == []
        assert payload["unanswered"]["missing_terms"]

    def test_a_desk_answer_survives_a_question_the_retriever_cannot_match(
        self, tmp_path
    ):
        """"What needs independent verification?" is a reporter's whole job.

        Its words are English and the corpus is Macedonian, so the
        lexical retriever has nothing -- and once the retriever stopped
        answering questions it had no answer to, the reply became "I did
        not find stored coverage", printed beside a desk panel listing
        three stories. The verification desk and the source count are
        built from the database, not from the retriever.
        """
        payload = self._answer(tmp_path, "Which sources reported this?")
        assert "did not find stored coverage" not in payload["answer"]
        assert "watchlist matched" in payload["answer"]
