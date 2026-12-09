#!/usr/bin/env python3
"""Evaluate entity extraction on reviewer-labelled real article excerpts."""

import argparse
import functools
import hashlib
import json
import math
import sys
import types
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import settings
from src.processing.entities import EntityExtractor
from src.processing.llm_entities import LLMEntityExtractor


#: What the extractor is allowed to use, so one gold set scores several
#: pipelines and the comparison is a measurement rather than a memory of
#: what it used to do.
ARMS = {
    "registry": "Curated registry only -- what shipped while no NER model was installed.",
    "local": "Registry plus the local spaCy models (and GLiNER when enabled).",
    "llm": "Registry, local models, and the configured extraction model.",
    "registry+llm": (
        "Registry and the extraction model, with the local models off -- "
        "asks whether spaCy still earns its place once a model is answering."
    ),
}


class _CachedMessages:
    """Record model responses on the way out, replay them on the way back.

    An eval nobody can re-run is a number in a commit message. The cache
    makes a scored run reproducible without paying for it twice, and it
    is what lets a change to the parsing or admission rules be scored
    against responses that were already paid for.
    """

    def __init__(self, directory: Path, live, *, offline: bool):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self._live = live
        self._offline = offline
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _key(params: dict) -> str:
        content = "".join(
            str(message.get("content", "")) for message in params.get("messages", [])
        )
        payload = f"{params.get('model')}\n{params.get('system')}\n{content}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]

    def create(self, **params):
        path = self.directory / f"{self._key(params)}.json"
        if path.exists():
            self.hits += 1
            stored = json.loads(path.read_text(encoding="utf-8"))
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text=stored["raw"])],
                usage=types.SimpleNamespace(
                    input_tokens=stored.get("input_tokens", 0),
                    output_tokens=stored.get("output_tokens", 0),
                ),
            )
        self.misses += 1
        if self._offline or self._live is None:
            raise LookupError(
                "No cached response for this article and --offline was requested. "
                "Run once without --offline, with a key configured, to record it."
            )
        response = self._live.messages.create(**params)
        raw = "".join(
            block.text for block in response.content
            if getattr(block, "type", "") == "text"
        )
        usage = getattr(response, "usage", None)
        path.write_text(
            json.dumps({
                "raw": raw,
                "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
                "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        return response


def build_extractor(arm: str, *, cache: Path = None, offline: bool = False):
    """An extractor restricted to one arm, and the cache it is using."""
    extractor = EntityExtractor(languages=["mk", "sq", "en"])
    recorder = None
    if arm in ("registry", "registry+llm"):
        extractor._nlp_models = {}
        extractor._gliner = None
    if arm in ("registry", "local"):
        extractor._llm = LLMEntityExtractor(enabled=False)
        return extractor, recorder

    live = None
    if not offline:
        key = settings.ai_api_key or settings.anthropic_api_key
        if not key:
            raise SystemExit(
                "The llm arm needs AI_API_KEY (or ANTHROPIC_API_KEY) in the "
                "environment, or --offline with a populated --cache."
            )
        import anthropic

        live = anthropic.Anthropic(api_key=key, timeout=settings.ai_timeout_seconds)
    if cache is not None:
        recorder = _CachedMessages(cache, live, offline=offline)
        client = types.SimpleNamespace(messages=recorder)
    elif offline:
        raise SystemExit("--offline needs --cache to replay from.")
    else:
        client = live
    extractor._llm = LLMEntityExtractor(enabled=True, client=client)
    return extractor, recorder


@functools.lru_cache(maxsize=1)
def _alias_index() -> dict[str, str]:
    """Every alias the country registry knows, mapped to its canonical name.

    The product's job is not to echo the spelling in front of it, it is
    to say which entity was mentioned. The registry is where that
    mapping lives: it is what turns "Владата" into the Government,
    "Afrim Gashi" into Африм Гаши, and "Македонија" into Северна
    Македонија. An evaluator that compares raw strings scores all three
    of those as a miss and a false alarm at once, and the measurement
    then says more about which spelling the labeller happened to write
    than about which extractor read the article.

    So both sides are resolved through it before they are compared.
    This applies identically to every arm, and a name the registry has
    never heard of -- which is most of what an extractor discovers --
    passes through untouched and is still compared on its surface form.
    """
    from src.processing.entity_registry import EntityRegistry, canonicalize

    path = ROOT / "config" / "entities" / "north_macedonia.yaml"
    registry = EntityRegistry.load(path)
    index: dict[str, str] = {}
    for entity in registry.entities:
        target = canonicalize(entity.canonical_name or entity.name)
        index[canonicalize(entity.name)] = target
        for alias in entity.aliases:
            index.setdefault(canonicalize(alias.value), target)
    return index


def resolve(key: tuple[str, str]) -> tuple[str, str]:
    """A mention mapped to the identity it names, where one is known.

    The type is deliberately left alone: resolving it too would hide a
    model that found the right name and called it the wrong kind of
    thing, which is the single most common failure the local models
    have on Macedonian.
    """
    name, entity_type = key
    return _alias_index().get(name, name), entity_type


def _key(name: str, entity_type: str) -> tuple[str, str]:
    return EntityExtractor._canonicalize(name), entity_type


#: Definite-article suffixes in Macedonian, and the Albanian endings that
#: do the same job. They are inflection, not identity: an extractor that
#: writes "Собранието" and one that writes "Собрание" found the same
#: institution, and scoring them as a miss plus a false alarm would
#: reward whichever extractor happened to share the labeller's habit
#: rather than the one that reads the article better.
#:
#: Deliberately excluded: the single-letter endings -а, -и, -о, -е.
#: "Петров" and "Петрова" are two different people, and a rule that
#: strips one vowel cannot tell them apart.
_ARTICLE_SUFFIXES = (
    "ите", "ата", "ето", "ава", "ева", "ово",
    "от", "та", "то", "те", "ов", "ва", "во", "ве", "он", "на", "но",
    "it", "ut", "ët", "ja", "së", "ve",
)

#: Below this, stripping two characters changes which word it is.
_MIN_STEM = 4


def _stems(canonical: str) -> set[str]:
    """The canonical form, plus it with one article suffix removed."""
    forms = {canonical}
    for suffix in _ARTICLE_SUFFIXES:
        if canonical.endswith(suffix) and len(canonical) - len(suffix) >= _MIN_STEM:
            forms.add(canonical[: -len(suffix)])
    return forms


def same_entity(left: tuple[str, str], right: tuple[str, str]) -> bool:
    """Whether two (canonical, type) keys name the same thing."""
    left = resolve(left)
    right = resolve(right)
    if left[1] != right[1]:
        return False
    if left[0] == right[0]:
        return True
    return bool(_stems(left[0]) & _stems(right[0]))


def align(predicted: set, gold: set) -> tuple[set, set, set]:
    """Split predictions into hits, false alarms, and misses.

    Each gold entity is claimed at most once, so an extractor cannot
    raise its own recall by emitting "Собрание" and "Собранието" as two
    rows against one label.
    """
    unclaimed = set(gold)
    hits = set()
    for candidate in sorted(predicted):
        match = next(
            (item for item in sorted(unclaimed) if same_entity(candidate, item)),
            None,
        )
        if match is not None:
            unclaimed.discard(match)
            hits.add(candidate)
    return hits, predicted - hits, unclaimed


def _wilson_lower(successes: int, total: int, z: float = 1.96) -> float:
    if total == 0:
        return 0.0
    proportion = successes / total
    denominator = 1 + (z * z / total)
    centre = proportion + z * z / (2 * total)
    margin = z * math.sqrt((proportion * (1 - proportion) + z * z / (4 * total)) / total)
    return max(0.0, (centre - margin) / denominator)


def _metrics(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "true_positive": tp,
        "false_positive": fp,
        "false_negative": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "precision_wilson_95_lower": round(_wilson_lower(tp, tp + fp), 4),
        "recall_wilson_95_lower": round(_wilson_lower(tp, tp + fn), 4),
    }


def evaluate(
    paths: list[Path],
    split: str,
    *,
    arm: str = "local",
    cache: Path = None,
    offline: bool = False,
) -> dict:
    records = []
    seen_ids = set()
    for path in paths:
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                record = json.loads(line)
                if record.get("split") != split:
                    continue
                record_id = record.get("record_id")
                if not record_id or record_id in seen_ids:
                    raise ValueError(f"Duplicate or missing record_id at {path}:{line_number}")
                seen_ids.add(record_id)
                gold = (record.get("annotation") or {}).get("gold_entities")
                if gold is None:
                    continue
                records.append(record)

    extractor, recorder = build_extractor(arm, cache=cache, offline=offline)
    spend = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "calls": 0,
             "failed_calls": 0, "dropped_candidates": 0}
    totals = {"tp": 0, "fp": 0, "fn": 0}
    publishable_totals = {"tp": 0, "fp": 0, "fn": 0}
    breakdown = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    failures = []
    sources = set()

    for record in records:
        result = extractor.extract(
            str(record.get("text", "")),
            language=str(record.get("language", "mk")),
            max_entities=200,
        )
        if result.llm:
            spend["calls"] += 1
            spend["input_tokens"] += int(result.llm.get("input_tokens") or 0)
            spend["output_tokens"] += int(result.llm.get("output_tokens") or 0)
            spend["cost_usd"] += float(result.llm.get("cost_usd") or 0.0)
            spend["dropped_candidates"] += int(result.llm.get("dropped") or 0)
            if not result.llm.get("ok"):
                spend["failed_calls"] += 1
        gold = {
            _key(str(item["name"]), str(item["type"]))
            for item in record["annotation"]["gold_entities"]
        }
        actual = {(item.canonical_name, item.entity_type) for item in result.entities}
        publishable = {
            (item.canonical_name, item.entity_type)
            for item in result.entities
            if item.publishable
        }
        true_positive, false_positive, false_negative = align(actual, gold)
        pub_true_positive, pub_false_positive, pub_false_negative = align(
            publishable, gold
        )

        totals["tp"] += len(true_positive)
        totals["fp"] += len(false_positive)
        totals["fn"] += len(false_negative)
        publishable_totals["tp"] += len(pub_true_positive)
        publishable_totals["fp"] += len(pub_false_positive)
        publishable_totals["fn"] += len(pub_false_negative)
        language = str(record.get("language") or "unknown")
        source = str(record.get("source") or "unknown")
        sources.add(source)
        for label in (f"language:{language}", f"source:{source}"):
            breakdown[label]["tp"] += len(true_positive)
            breakdown[label]["fp"] += len(false_positive)
            breakdown[label]["fn"] += len(false_negative)
        for entity_type in ("person", "organization", "location"):
            typed_gold = {item for item in gold if item[1] == entity_type}
            typed_actual = {item for item in actual if item[1] == entity_type}
            typed_tp, typed_fp, typed_fn = align(typed_actual, typed_gold)
            breakdown[f"type:{entity_type}"]["tp"] += len(typed_tp)
            breakdown[f"type:{entity_type}"]["fp"] += len(typed_fp)
            breakdown[f"type:{entity_type}"]["fn"] += len(typed_fn)

        if false_positive or false_negative or pub_false_positive:
            failures.append({
                "record_id": record["record_id"],
                "source": source,
                "false_positive": sorted(f"{name} [{kind}]" for name, kind in false_positive),
                "false_negative": sorted(f"{name} [{kind}]" for name, kind in false_negative),
                "publishable_false_positive": sorted(
                    f"{name} [{kind}]" for name, kind in pub_false_positive
                ),
            })

    per_article = spend["cost_usd"] / len(records) if records else 0.0
    return {
        "split": split,
        "arm": arm,
        "arm_description": ARMS[arm],
        "records": len(records),
        "sources": len(sources),
        "spend": {
            **spend,
            "cost_usd": round(spend["cost_usd"], 6),
            "cost_usd_per_article": round(per_article, 6),
            # What ingesting a thousand articles a day would add to the
            # bill, which is the number the pricing question needs.
            "cost_usd_per_1000_articles": round(per_article * 1000, 4),
            "cache_hits": getattr(recorder, "hits", 0),
            "cache_misses": getattr(recorder, "misses", 0),
        },
        "overall": _metrics(totals["tp"], totals["fp"], totals["fn"]),
        "publishable": _metrics(
            publishable_totals["tp"],
            publishable_totals["fp"],
            publishable_totals["fn"],
        ),
        "breakdown": {
            label: _metrics(values["tp"], values["fp"], values["fn"])
            for label, values in sorted(breakdown.items())
        },
        "failures": failures[:100],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--split", choices=["calibration", "holdout"], default="holdout")
    parser.add_argument(
        "--extractor", choices=sorted(ARMS), default="local",
        help="; ".join(f"{name}: {why}" for name, why in sorted(ARMS.items())),
    )
    parser.add_argument(
        "--cache", type=Path, default=None,
        help="Directory of recorded model responses, written on a live run "
             "and replayed on later ones.",
    )
    parser.add_argument(
        "--offline", action="store_true",
        help="Replay from --cache only; never send a request or spend anything.",
    )
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    report = evaluate(
        args.inputs, args.split,
        arm=args.extractor, cache=args.cache, offline=args.offline,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        overall = report["overall"]
        publishable = report["publishable"]
        print(
            f"Entity corpus {report['split']} [{report['arm']}]: "
            f"{report['records']} articles, "
            f"{report['sources']} sources, precision={overall['precision']:.1%}, "
            f"recall={overall['recall']:.1%}, publishable precision="
            f"{publishable['precision']:.1%}, publishable recall={publishable['recall']:.1%}"
        )
        spend = report["spend"]
        if spend["calls"]:
            print(
                f"  model: {spend['calls']} calls "
                f"({spend['failed_calls']} failed, "
                f"{spend['dropped_candidates']} candidates refused), "
                f"${spend['cost_usd']:.4f} total, "
                f"${spend['cost_usd_per_1000_articles']:.2f} per 1,000 articles"
            )
        for failure in report["failures"][:20]:
            print(f"  FAIL {failure['record_id']}: {failure}")

    if not args.production:
        passed = report["records"] > 0 and not report["failures"]
        report["production_gate"] = {"requested": False, "passed": passed}
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(
                json.dumps(report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        return 0 if passed else 1

    # Production gates require both excellent point estimates and enough
    # independent real-world evidence for the lower confidence bound to matter.
    publishable = report["publishable"]
    overall = report["overall"]
    passed = (
        report["records"] >= 100
        and report["sources"] >= 10
        and publishable["precision"] >= 0.995
        and publishable["precision_wilson_95_lower"] >= 0.98
        and publishable["recall"] >= 0.97
        and overall["precision"] >= 0.95
        and overall["recall"] >= 0.95
    )
    report["production_gate"] = {
        "requested": True,
        "passed": passed,
        "minimum_records": 100,
        "minimum_sources": 10,
        "minimum_publishable_precision": 0.995,
        "minimum_publishable_precision_wilson_95_lower": 0.98,
        "minimum_publishable_recall": 0.97,
        "minimum_candidate_precision": 0.95,
        "minimum_candidate_recall": 0.95,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if not passed and not args.json:
        print(
            "PRODUCTION GATE FAILED: need >=100 blinded holdout articles, >=10 sources, "
            ">=99.5% publishable precision (>=98% Wilson lower bound), >=97% "
            "publishable recall, and >=95% candidate precision/recall."
        )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
