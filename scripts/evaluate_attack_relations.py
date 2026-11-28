#!/usr/bin/env python3
"""Score `analyze_attack_text` against the hand-labelled attack-relation set.

Three questions, in the order they matter to somebody being written about:

  detection   -- when an article attacks the person being watched, does the
                 product notice, and when it says there was an attack, was
                 there one?
  attribution -- when it puts a name to the attacker, is that the right
                 name? A wrong name here is the most expensive mistake this
                 product can make.
  reach       -- of the real attacks it notices, how many can it attribute
                 at all, and how many go out as "speaker not established"?

Two arms, because two different things can be broken:

  registry -- the candidate attackers production has: the registry entities
              found in the article. This is what a client sees.
  oracle   -- the same, plus the attacker the label names. Nothing real
              supplies this; it separates "the sentence logic cannot find
              the attacker" from "the registry never heard of them".

The set is stratified: pairs whose target shares a sentence with an attack
word (176 of 945 in the corpus it was drawn from) and the rest. Numbers are
reported per stratum and then weighted to the corpus, because an unweighted
average of the two would be an average of nothing.
"""

import argparse
import json
import random
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.processing.attack_analysis import analyze_attack_text

DEFAULT_BATCHES = [
    ROOT / "evals" / "attack_relations" / "batch_random.jsonl",
    ROOT / "evals" / "attack_relations" / "batch_lexicon.jsonl",
]


def fold(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


@dataclass
class Tally:
    #: pairs seen
    n: int = 0
    #: gold says an attack is in the text
    gold_attacks: int = 0
    #: the product reported something -- named or not
    flagged: int = 0
    detect_tp: int = 0
    detect_fp: int = 0
    detect_fn: int = 0
    #: of gold attacks: a name was put to it, and it was right / wrong
    named_right: int = 0
    named_wrong: int = 0
    unattributed: int = 0
    missed: int = 0
    #: a name was put on a pair that is not an attack at all
    named_on_non_attack: int = 0
    examples: list = field(default_factory=list)

    def rate(self, hits: int, total: int) -> float | None:
        return (hits / total) if total else None

    @property
    def precision(self):
        return self.rate(self.detect_tp, self.detect_tp + self.detect_fp)

    @property
    def recall(self):
        return self.rate(self.detect_tp, self.detect_tp + self.detect_fn)

    @property
    def f1(self):
        p, r = self.precision, self.recall
        return (2 * p * r / (p + r)) if (p and r) else None

    @property
    def named_total(self):
        return self.named_right + self.named_wrong + self.named_on_non_attack

    @property
    def attribution_precision(self):
        """Of every name the product printed, how many were right."""
        return self.rate(self.named_right, self.named_total)


def accepted_names(annotation: dict) -> list[str]:
    names = [annotation.get("attacker"), *(annotation.get("attacker_accepted") or [])]
    return [fold(name) for name in names if name]


def attacker_is_right(
    reported: str | None,
    annotation: dict,
    canonical: dict[str, str] | None = None,
) -> bool:
    """Whether the name printed is the one the label means.

    `canonical` maps the spellings an article uses to the name the
    registry holds, and both sides go through it. A label written from
    the text says "Rrjeti për Mbrojtjen nga Diskriminimi"; the product
    prints "Мрежа за заштита од дискриминација", which is the same body
    under the name a client is shown. Comparing the strings called that
    wrong, and would call every Albanian surface form wrong the moment
    the registry learned to resolve it -- scoring a registry fix as a
    regression.
    """
    if not reported:
        return False
    resolve = {fold(form): fold(name) for form, name in (canonical or {}).items()}
    reported_fold = resolve.get(fold(reported), fold(reported))
    for name in accepted_names(annotation):
        for candidate in {name, resolve.get(name, name)}:
            if reported_fold == candidate:
                return True
            # "СДСМ" for "Панче Милевски-Панта од ... на СДСМ" and the
            # like: a name the label accepts, found inside it, is the
            # same answer.
            if reported_fold in candidate.split() or reported_fold in candidate:
                return True
    return False


def score(records: list[dict], arm: str) -> Tally:
    tally = Tally()
    for record in records:
        annotation = record["annotation"]
        if annotation.get("attack") is None:
            continue
        candidates = list(record["candidate_attackers"])
        if arm == "oracle":
            for name in [annotation.get("attacker"), *(annotation.get("attacker_accepted") or [])]:
                if name and name not in candidates:
                    candidates.append(name)
        canonical = record.get("candidate_canonical") or {}
        result = analyze_attack_text(
            title=record.get("title") or "",
            content=record.get("text") or "",
            target=record["target"],
            target_aliases=record.get("target_aliases") or [],
            candidate_attackers=candidates,
        )
        # Production maps whatever form was matched back to the entity's
        # own name before a client sees it; score what the client sees.
        if result["attacker"]:
            result["attacker"] = canonical.get(result["attacker"], result["attacker"])
        flagged = bool(result["is_attack"] or result["unattributed_attack"])
        gold = bool(annotation["attack"])
        tally.n += 1
        tally.gold_attacks += int(gold)
        tally.flagged += int(flagged)
        if gold and flagged:
            tally.detect_tp += 1
        elif flagged and not gold:
            tally.detect_fp += 1
            if result["attacker"]:
                tally.named_on_non_attack += 1
                tally.examples.append(("named an attacker where there is no attack", record, result))
        elif gold and not flagged:
            tally.detect_fn += 1
        if gold:
            if not flagged:
                tally.missed += 1
            elif not result["attacker"]:
                tally.unattributed += 1
            elif attacker_is_right(result["attacker"], annotation, canonical):
                tally.named_right += 1
            else:
                tally.named_wrong += 1
                tally.examples.append(("named the wrong attacker", record, result))
    return tally


def weighted(by_stratum: dict[bool, Tally], sizes: dict[bool, int]) -> dict:
    """Scale each stratum's counts to its share of the corpus."""
    totals = {"tp": 0.0, "fp": 0.0, "fn": 0.0, "gold": 0.0, "named": 0.0, "named_right": 0.0}
    for in_lexicon, tally in by_stratum.items():
        if not tally.n:
            continue
        weight = sizes[in_lexicon] / tally.n
        totals["tp"] += tally.detect_tp * weight
        totals["fp"] += tally.detect_fp * weight
        totals["fn"] += tally.detect_fn * weight
        totals["gold"] += tally.gold_attacks * weight
        totals["named"] += tally.named_total * weight
        totals["named_right"] += tally.named_right * weight
    precision = totals["tp"] / (totals["tp"] + totals["fp"]) if (totals["tp"] + totals["fp"]) else None
    recall = totals["tp"] / (totals["tp"] + totals["fn"]) if (totals["tp"] + totals["fn"]) else None
    return {
        "estimated_attacks_in_corpus": round(totals["gold"]),
        "precision": precision,
        "recall": recall,
        "attribution_precision": (
            totals["named_right"] / totals["named"] if totals["named"] else None
        ),
    }


def bootstrap_prevalence(records: list[dict], sizes: dict[bool, int], rounds: int, seed: int):
    rng = random.Random(seed)
    strata = {True: [], False: []}
    for record in records:
        if record["annotation"].get("attack") is None:
            continue
        strata[bool(record["in_lexicon_frame"])].append(bool(record["annotation"]["attack"]))
    total = sum(sizes.values())
    draws = []
    for _ in range(rounds):
        estimate = 0.0
        for in_lexicon, values in strata.items():
            if not values:
                continue
            sample = [values[rng.randrange(len(values))] for _ in values]
            estimate += sizes[in_lexicon] * (sum(sample) / len(sample))
        draws.append(estimate / total)
    draws.sort()
    return draws[int(0.025 * rounds)], draws[int(0.975 * rounds)]


def pct(value):
    return "n/a" if value is None else f"{value * 100:.0f}%"


def report(label: str, tally: Tally) -> None:
    print(f"\n{label}  ({tally.n} pairs, {tally.gold_attacks} of them attacks)")
    print(f"  detection      precision {pct(tally.precision)}  recall {pct(tally.recall)}"
          f"  (flagged {tally.flagged})")
    print(f"  of real attacks: named right {tally.named_right}  named wrong {tally.named_wrong}"
          f"  unattributed {tally.unattributed}  missed {tally.missed}")
    print(f"  of {tally.named_total} names printed: {tally.named_right} right, "
          f"{tally.named_wrong} wrong person, {tally.named_on_non_attack} on a pair with no attack"
          f"  -> {pct(tally.attribution_precision)} right")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, action="append", default=None)
    parser.add_argument("--arm", choices=("registry", "oracle", "both"), default="both")
    parser.add_argument("--corpus-pairs", type=int, default=945)
    parser.add_argument("--lexicon-pairs", type=int, default=176)
    parser.add_argument("--split", choices=("all", "calibration", "holdout"), default="all")
    parser.add_argument("--language", default=None)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261128)
    parser.add_argument("--examples", type=int, default=0, help="print this many failure cases")
    args = parser.parse_args()

    records = []
    for path in (args.batch or DEFAULT_BATCHES):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    if args.split != "all":
        records = [r for r in records if r.get("split") == args.split]
    if args.language:
        records = [r for r in records if r.get("language") == args.language]
    labelled = [r for r in records if r["annotation"].get("attack") is not None]
    if not labelled:
        raise SystemExit("nothing labelled in that selection")

    sizes = {True: args.lexicon_pairs, False: args.corpus_pairs - args.lexicon_pairs}
    print(f"{len(labelled)} labelled pairs; corpus {args.corpus_pairs} pairs, "
          f"{args.lexicon_pairs} of them in the lexicon stratum")
    low, high = bootstrap_prevalence(labelled, sizes, args.bootstrap, args.seed)
    print(f"estimated share of pairs that carry an attack: "
          f"{pct(low)} to {pct(high)} (95% bootstrap)")

    arms = ("registry", "oracle") if args.arm == "both" else (args.arm,)
    for arm in arms:
        print(f"\n=== arm: {arm} ===")
        by_stratum = {}
        for in_lexicon in (True, False):
            subset = [r for r in labelled if bool(r["in_lexicon_frame"]) is in_lexicon]
            if not subset:
                continue
            tally = score(subset, arm)
            by_stratum[in_lexicon] = tally
            report("in the lexicon stratum" if in_lexicon else "outside it", tally)
        whole = score(labelled, arm)
        report("the labelled set as a whole (unweighted)", whole)
        if len(by_stratum) > 1:
            estimate = weighted(by_stratum, sizes)
            print(f"\n  weighted to the corpus: ~{estimate['estimated_attacks_in_corpus']} attacks, "
                  f"detection precision {pct(estimate['precision'])}, "
                  f"recall {pct(estimate['recall'])}, "
                  f"attribution precision {pct(estimate['attribution_precision'])}")
        for kind, record, result in whole.examples[: args.examples]:
            print(f"\n  {kind}: {record['record_id']} target={record['target']}")
            print(f"    said: {result['attacker']}  gold: {record['annotation']['attacker']}")
            print(f"    on: {(result['allegation'] or '')[:180]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
