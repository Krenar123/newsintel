# -*- coding: utf-8 -*-
"""The free brief, in the language of whoever is reading it.

Section R gave it a public page and left its own prose in English:
the chrome was Macedonian and the headline, opening and disclaimer
were not, so a reader got a Macedonian page wrapped round an English
brief. That is the objection section D was written about with one
more step in it.

**Two things this file is really guarding.**

The sentences were already translated. `src/delivery/brief_email.py`
has carried the opening, the spread line, the disclaimer and the
month names in all three languages since the newsletter shipped and
has been sending them. A first pass at this added a second copy to
the phrasebook, which is how a product comes to say `портал` in the
email and `медиум` on the page for the same line. There is one table.

And `opening_sentence` fell through to the stored English whenever
there were no stories -- both silences, the collection gap and the
grouping not having run. That hole was in the email too, so on any
week the clusterer had not run, every subscriber got one English
sentence in an otherwise Macedonian message.
"""

import datetime as dt

import pytest

from src.delivery import brief_email
from src.intelligence import weekly_brief_text

WINDOW = {"start": "2026-11-30T00:00:00", "end": "2026-12-07T00:00:00"}


def _payload(**overrides):
    base = {
        "window": WINDOW,
        "article_count": 4,
        "stories": [],
        # What the composer stored, in English. It stays underneath.
        "opening": "4 articles were collected in 30 November – 6 December 2026.",
        "headline": "North Macedonia: the week of 30 November – 6 December 2026",
    }
    base.update(overrides)
    return base


def _story(source_count=3, **overrides):
    story = {
        "cluster_id": 1, "title": "Нешто се случи", "source_count": source_count,
        "article_count": source_count, "outlets": ["МКД", "Фокус"],
        "lead_source": "МКД", "lead_url": "https://example.mk/1",
    }
    story.update(overrides)
    return story


class TestNothingIsLeftInEnglish:
    @pytest.mark.parametrize("language", ["mk", "sq"])
    @pytest.mark.parametrize("payload_kind", ["ungrouped", "nothing", "stories"])
    def test_every_sentence_is_translated(self, language, payload_kind):
        payload = {
            "ungrouped": _payload(),
            "nothing": _payload(article_count=0),
            "stories": _payload(stories=[_story()]),
        }[payload_kind]

        rendered = weekly_brief_text.rendered(payload, language)

        english = [
            "the week of", "were collected", "was collected",
            "No stored coverage", "Every line here", "outlets reported this",
            "Only one outlet", "grouping has not run",
        ]
        blob = " ".join([
            rendered["headline"], rendered["opening"], rendered["disclaimer"],
            *[str(s.get("spread", "")) for s in rendered["stories"]],
        ])
        leaked = [phrase for phrase in english if phrase in blob]
        assert leaked == [], f"{leaked} left in English for {language}"

    @pytest.mark.parametrize("language", ["mk", "sq"])
    def test_the_month_is_named_in_that_language(self, language):
        rendered = weekly_brief_text.rendered(_payload(), language)
        assert "November" not in rendered["window_label"]
        assert "December" not in rendered["window_label"]
        assert rendered["window_label"] in rendered["headline"]

    def test_english_still_reads_as_english(self):
        rendered = weekly_brief_text.rendered(_payload(), "en")
        assert "North Macedonia: the week of" in rendered["headline"]
        assert "November" in rendered["window_label"]


class TestTheTwoSilencesSurviveTranslation:
    """They are different problems. Saying "no stored coverage" when
    articles were collected blames the scrapers for the clusterer."""

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_articles_but_no_clusters_says_the_grouping_did_not_run(self, language):
        words = brief_email.chrome(language)
        opening = weekly_brief_text.rendered(_payload(), language)["opening"]
        assert opening == words["opening_ungrouped_other"].format(
            articles=4,
            window=brief_email.window_label(_payload(), language),
        )

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_nothing_collected_says_it_is_a_gap(self, language):
        words = brief_email.chrome(language)
        opening = weekly_brief_text.rendered(
            _payload(article_count=0), language,
        )["opening"]
        assert opening == words["opening_nothing"].format(
            window=brief_email.window_label(_payload(), language),
        )

    def test_one_article_does_not_read_as_plural(self):
        opening = weekly_brief_text.rendered(
            _payload(article_count=1), "en",
        )["opening"]
        assert "1 article was collected" in opening
        assert "articles were" not in opening

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_neither_silence_falls_back_to_the_stored_english(self, language):
        """The hole this found: `opening_sentence` returned
        `payload["opening"]` for both, so the email sent one English
        sentence on any week the clusterer had not run."""
        stored = "THE STORED ENGLISH SENTENCE"
        for payload in (_payload(opening=stored), _payload(article_count=0, opening=stored)):
            rendered = weekly_brief_text.rendered(payload, language)
            assert rendered["opening"] != stored


class TestThereIsOnlyOneTable:
    def test_the_renderer_reads_the_email_chrome(self):
        """Not its own copy. Two tables for one sentence is how the
        page and the email come to use different words for `outlet`."""
        import pathlib
        source = (
            pathlib.Path(__file__).resolve().parents[1]
            / "src/intelligence/weekly_brief_text.py"
        ).read_text(encoding="utf-8")
        assert "brief_email.chrome(" in source
        assert "brief_email.opening_sentence(" in source
        assert "brief_email.spread_sentence(" in source

    def test_the_phrasebook_does_not_duplicate_them(self):
        """Only the headline lives there, because the email's subject
        is its own sentence and nothing had translated this one."""
        from src import phrasebook

        assert phrasebook.phrase("weekly.headline", "mk")
        for absent in ("weekly.disclaimer", "weekly.spread.one",
                       "weekly.opening.nothing"):
            with pytest.raises(phrasebook.MissingPhrase):
                phrasebook.phrase(absent, "mk")

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_the_page_and_the_email_say_the_same_thing(self, language):
        payload = _payload(stories=[_story()])
        words = brief_email.chrome(language)
        page = weekly_brief_text.rendered(payload, language)
        assert page["opening"] == brief_email.opening_sentence(
            payload, words, language,
        )
        assert page["disclaimer"] == words["disclaimer"]
        assert page["stories"][0]["spread"] == brief_email.spread_sentence(
            payload["stories"][0], words,
        )


class TestWhatIsNotOursToTranslate:
    def test_a_story_keeps_the_outlet_headline_it_was_published_under(self):
        payload = _payload(stories=[_story(title="Владата го објави тендерот")])
        rendered = weekly_brief_text.rendered(payload, "en")
        assert rendered["stories"][0]["title"] == "Владата го објави тендерот"

    def test_the_endpoint_lays_language_over_the_stored_payload(self):
        """Merged, not replaced: citations, article ids and the rest
        come through as collected."""
        import pathlib
        main = (
            pathlib.Path(__file__).resolve().parents[1] / "src/api/main.py"
        ).read_text(encoding="utf-8")
        block = main[main.index("def get_public_weekly_brief"):]
        block = block[:block.index("@app.post")]
        assert "**payload," in block and "**rendered," in block
        assert block.index("**payload,") < block.index("**rendered,")
