import json

from scripts.evaluate_entity_annotations import evaluate


def test_real_article_evaluator_uses_only_labelled_requested_split(tmp_path):
    records = [
        {
            "record_id": "article-1",
            "split": "holdout",
            "language": "mk",
            "source": "Fixture Source",
            "text": "Христијан Мицкоски беше во Скопје.",
            "annotation": {
                "gold_entities": [
                    {"name": "Христијан Мицкоски", "type": "person"},
                    {"name": "Скопје", "type": "location"},
                ]
            },
        },
        {
            "record_id": "article-2",
            "split": "calibration",
            "language": "mk",
            "source": "Fixture Source",
            "text": "Венко Филипче даде изјава.",
            "annotation": {
                "gold_entities": [{"name": "Венко Филипче", "type": "person"}]
            },
        },
        {
            "record_id": "article-3",
            "split": "holdout",
            "language": "mk",
            "source": "Fixture Source",
            "text": "Ова сè уште не е означено.",
            "annotation": {"gold_entities": None},
        },
    ]
    path = tmp_path / "batch.jsonl"
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )

    report = evaluate([path], "holdout")

    assert report["records"] == 1
    assert report["sources"] == 1
    assert report["publishable"]["precision"] == 1.0
    assert report["publishable"]["recall"] == 1.0
    assert report["failures"] == []


# --- Scoring an inflected language -------------------------------------

from scripts.evaluate_entity_annotations import align, build_extractor, same_entity


def test_the_definite_article_is_not_a_different_entity():
    """Macedonian attaches it as a suffix. An extractor that writes
    Собранието and one that writes Собрание found the same institution,
    and scoring them apart would rank extractors by whose spelling
    habit matched the labeller's."""
    assert same_entity(("собранието", "organization"), ("собрание", "organization"))
    assert same_entity(("владата", "organization"), ("влада", "organization"))


def test_two_people_are_not_merged_by_a_single_letter():
    """The reason the rule stops at multi-letter suffixes."""
    assert not same_entity(("петров", "person"), ("петрова", "person"))
    assert not same_entity(("иванов", "person"), ("иванова", "person"))


def test_a_name_is_not_merged_with_a_different_name():
    assert not same_entity(("скопје", "location"), ("битола", "location"))


def test_the_same_name_under_two_types_is_not_a_hit():
    assert not same_entity(("мицкоски", "person"), ("мицкоски", "organization"))


def test_one_label_can_only_be_claimed_once():
    """Otherwise an extractor raises its recall by emitting two
    spellings of one name."""
    hits, false_alarms, misses = align(
        {("собрание", "organization"), ("собранието", "organization")},
        {("собрание", "organization")},
    )
    assert len(hits) == 1
    assert len(false_alarms) == 1
    assert misses == set()


def test_the_registry_arm_does_not_use_a_local_model():
    """Otherwise 'what shipped while no model was installed' silently
    measures something else."""
    extractor, _ = build_extractor("registry")
    assert extractor._nlp_models == {}
    assert extractor._gliner is None
    assert extractor._llm.available is False


def test_the_local_arm_never_sends_a_request():
    extractor, recorder = build_extractor("local")
    assert extractor._llm.available is False
    assert recorder is None


def test_offline_without_a_cache_is_refused_rather_than_billed():
    import pytest

    with pytest.raises(SystemExit):
        build_extractor("llm", cache=None, offline=True)


def test_offline_replays_a_recorded_response_without_a_client(tmp_path):
    import json as _json

    from scripts.evaluate_entity_annotations import _CachedMessages

    recorder = _CachedMessages(tmp_path, None, offline=True)
    params = {
        "model": "claude-haiku-5-5",
        "system": "s",
        "messages": [{"role": "user", "content": "ARTICLE\nМицкоски"}],
    }
    stored = {"raw": '{"entities": []}', "input_tokens": 7, "output_tokens": 3}
    (tmp_path / f"{_CachedMessages._key(params)}.json").write_text(
        _json.dumps(stored), encoding="utf-8"
    )

    response = recorder.create(**params)

    assert response.content[0].text == '{"entities": []}'
    assert response.usage.input_tokens == 7
    assert recorder.hits == 1


def test_a_missing_recording_is_an_error_offline_not_a_silent_zero(tmp_path):
    import pytest

    from scripts.evaluate_entity_annotations import _CachedMessages

    recorder = _CachedMessages(tmp_path, None, offline=True)
    with pytest.raises(LookupError):
        recorder.create(model="m", system="s", messages=[{"role": "user", "content": "x"}])


# --- What the annotation batch is allowed to contain --------------------

def test_an_article_with_no_entity_mentions_is_still_exported(tmp_path, monkeypatch):
    """Selecting through EntityMention -- which this did -- shows the
    evaluator only articles the current extractor already succeeded on,
    so recall is measured exactly where recall was never the problem.
    """
    import sys

    from src.clock import utc_now
    from src.models.database import (
        Article, Source, create_all_tables, get_engine, get_session_factory,
    )
    from scripts import export_entity_annotation_batch as exporter

    engine = get_engine(f"sqlite:///{tmp_path / 'batch.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    source = Source(name="Fixture", url="https://fixture.example", country_code="mk", language="mk")
    session.add(source)
    session.flush()
    for index in range(4):
        session.add(Article(
            source_id=source.id,
            title=f"Наслов {index}",
            content="Статија без пронајдени ентитети." * 30,
            url=f"https://fixture.example/{index}",
            content_hash=f"hash-{index}",
            language="mk",
            published_at=utc_now(),
        ))
    session.commit()
    session.close()

    output = tmp_path / "out.jsonl"
    monkeypatch.setattr(exporter.settings, "database_url", f"sqlite:///{tmp_path / 'batch.db'}")
    monkeypatch.setattr(sys, "argv", [
        "export", "--limit", "10", "--output", str(output),
    ])
    assert exporter.main() == 0

    lines = [line for line in output.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 4, "articles with no mentions were dropped from the batch"


def test_the_llm_arm_runs_end_to_end_from_recorded_responses(tmp_path):
    """The arm must be runnable by someone who was not there when it
    was written. This scores a recorded response rather than a live
    one, so it proves the plumbing without spending anything."""
    import json as _json

    from scripts.evaluate_entity_annotations import _CachedMessages, evaluate
    from src.processing.llm_entities import LLMEntityExtractor

    text = "Фросина Арсоска денес се обрати во Крушево."
    record = {
        "record_id": "article-1",
        "split": "holdout",
        "language": "mk",
        "source": "Fixture Source",
        "text": text,
        "annotation": {"gold_entities": [
            {"name": "Фросина Арсоска", "type": "person"},
            {"name": "Крушево", "type": "location"},
        ]},
    }
    batch = tmp_path / "gold.jsonl"
    batch.write_text(_json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

    cache = tmp_path / "responses"
    cache.mkdir()
    extractor = LLMEntityExtractor(enabled=True, client=object())
    params = extractor.request_params(text, language="mk")
    key = _CachedMessages._key(params)
    (cache / f"{key}.json").write_text(_json.dumps({
        "raw": _json.dumps({"entities": [
            {"name": "Фросина Арсоска", "type": "person", "span": "Фросина Арсоска"},
            {"name": "Крушево", "type": "location", "span": "Крушево"},
        ]}, ensure_ascii=False),
        "input_tokens": 500,
        "output_tokens": 60,
    }), encoding="utf-8")

    report = evaluate([batch], "holdout", arm="llm", cache=cache, offline=True)

    assert report["records"] == 1
    assert report["overall"]["recall"] == 1.0
    assert report["spend"]["calls"] == 1
    assert report["spend"]["cache_hits"] == 1
    assert report["spend"]["cost_usd"] > 0


def _seed_corpus(tmp_path, sources_and_counts):
    from src.clock import utc_now
    from src.models.database import (
        Article, Source, create_all_tables, get_engine, get_session_factory,
    )

    engine = get_engine(f"sqlite:///{tmp_path / 'batch.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    index = 0
    for name, count in sources_and_counts:
        source = Source(
            name=name, url=f"https://{name.lower()}.example",
            country_code="mk", language="mk",
        )
        session.add(source)
        session.flush()
        for _ in range(count):
            index += 1
            session.add(Article(
                source_id=source.id,
                title=f"Наслов {index}",
                content="Статија за ентитети." * 40,
                url=f"https://{name.lower()}.example/{index}",
                content_hash=f"hash-{index}",
                language="mk",
                published_at=utc_now(),
            ))
    session.commit()
    session.close()
    return f"sqlite:///{tmp_path / 'batch.db'}"


def _run_export(tmp_path, monkeypatch, url, argv):
    import sys

    from scripts import export_entity_annotation_batch as exporter

    monkeypatch.setattr(exporter.settings, "database_url", url)
    monkeypatch.setattr(sys, "argv", ["export", *argv])
    assert exporter.main() == 0


def test_a_top_up_can_be_limited_to_the_sources_the_gold_set_lacks(tmp_path, monkeypatch):
    """A gold set is extended one group of sources at a time. Without
    this the stratified pick spreads over every source in the corpus
    and mostly re-exports what is already labelled."""
    import json as _json

    url = _seed_corpus(tmp_path, [("Covered", 6), ("Sitel", 6), ("Kurir", 6)])
    output = tmp_path / "topup.jsonl"
    _run_export(tmp_path, monkeypatch, url, [
        "--limit", "8", "--output", str(output), "--source", "Sitel", "--source", "Kurir",
    ])

    records = [_json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line]
    assert records
    assert {record["source"] for record in records} == {"Sitel", "Kurir"}


def test_a_top_up_leaves_out_what_is_already_labelled(tmp_path, monkeypatch):
    import json as _json

    url = _seed_corpus(tmp_path, [("Sitel", 6)])
    first = tmp_path / "first.jsonl"
    _run_export(tmp_path, monkeypatch, url, [
        "--limit", "3", "--output", str(first), "--source", "Sitel",
    ])
    done = [_json.loads(line) for line in first.read_text(encoding="utf-8").splitlines() if line]
    for record in done:
        record["annotation"]["gold_entities"] = [{"name": "Скопје", "type": "location"}]
    first.write_text(
        "".join(_json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8"
    )

    second = tmp_path / "second.jsonl"
    _run_export(tmp_path, monkeypatch, url, [
        "--limit", "3", "--output", str(second), "--source", "Sitel",
        "--exclude-article-id", str(first),
    ])
    again = [_json.loads(line) for line in second.read_text(encoding="utf-8").splitlines() if line]

    assert again
    assert not ({r["article_id"] for r in again} & {r["article_id"] for r in done})
