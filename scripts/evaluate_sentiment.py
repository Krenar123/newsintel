#!/usr/bin/env python3
"""Score sentiment toward a named entity against a labelled sample.

33 of 45 mentions are neutral, so **answering `neutral` every time
scores 73.3%**. Overall accuracy is therefore close to meaningless on
its own and the script prints that floor alongside every arm. The
number this product lives on is recall on `negative`: it sells "who is
being attacked".

Arms:
  constant  always `neutral` -- the floor any arm must beat
  vader     what ships: an English lexicon, given the context with the
            entity name stripped out, exactly as the pipeline calls it
  llm       the model, given the entity and its context together
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import types
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402
from src.processing.llm_sentiment import LLMSentimentAnalyzer  # noqa: E402
from src.processing.sentiment import SentimentAnalyzer  # noqa: E402

ARMS = ("constant", "vader", "llm")
NEUTRAL_BAND = 0.05


def bucket(score: float) -> str:
    """The same thresholds `search/engine.py` filters on."""
    if score is None:
        return "neutral"
    if score <= -NEUTRAL_BAND:
        return "negative"
    if score >= NEUTRAL_BAND:
        return "positive"
    return "neutral"


class _Cache:
    def __init__(self, directory: Path, live, *, offline: bool):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self._live, self._offline = live, offline

    @staticmethod
    def _key(params: dict) -> str:
        content = "".join(
            str(m.get("content", "")) for m in params.get("messages", [])
        )
        blob = f"{params.get('model')}\n{params.get('system')}\n{content}"
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]

    def create(self, **params):
        path = self.directory / f"{self._key(params)}.json"
        if path.exists():
            stored = json.loads(path.read_text(encoding="utf-8"))
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text=stored["raw"])],
                usage=types.SimpleNamespace(
                    input_tokens=stored.get("input_tokens", 0),
                    output_tokens=stored.get("output_tokens", 0)),
            )
        if self._offline or self._live is None:
            raise LookupError(
                "No cached response and --offline was asked for. Run once "
                "without --offline, with a key, to record it."
            )
        response = self._live.messages.create(**params)
        raw = "".join(
            b.text for b in response.content if getattr(b, "type", "") == "text"
        )
        usage = getattr(response, "usage", None)
        path.write_text(json.dumps({
            "raw": raw,
            "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
            "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
        }, ensure_ascii=False), encoding="utf-8")
        return response


def predict(arm, records, *, llm=None):
    if arm == "constant":
        return ["neutral"] * len(records)
    if arm == "vader":
        analyzer = SentimentAnalyzer()
        return [
            bucket(analyzer.score_text(
                r["context"], language=r["language"]).compound)
            for r in records
        ]
    items = [(r["entity"], r["context"]) for r in records]
    size = int(settings.llm_sentiment_max_items)
    out = ["neutral"] * len(records)
    tokens = [0, 0]
    for start in range(0, len(items), size):
        chunk = items[start:start + size]
        batch = llm.score_many(chunk)
        tokens[0] += batch.input_tokens
        tokens[1] += batch.output_tokens
        for i in range(len(chunk)):
            out[start + i] = batch.stances.get(i, "neutral")
    predict.tokens = tokens
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("gold", nargs="?",
                    default="evals/sentiment/gold.jsonl", type=Path)
    ap.add_argument("--arm", choices=ARMS, default="vader")
    ap.add_argument("--cache", type=Path)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    records = [json.loads(l) for l in args.gold.read_text(
        encoding="utf-8").splitlines() if l.strip()]

    llm = None
    predict.tokens = [0, 0]
    if args.arm == "llm":
        live = None
        if not args.offline:
            key = settings.ai_api_key or settings.anthropic_api_key
            if not key:
                raise SystemExit("The llm arm needs AI_API_KEY, or --offline.")
            import anthropic
            live = anthropic.Anthropic(
                api_key=key, timeout=settings.ai_timeout_seconds)
        if args.cache is not None:
            client = types.SimpleNamespace(
                messages=_Cache(args.cache, live, offline=args.offline))
        elif args.offline:
            raise SystemExit("--offline needs --cache to replay from.")
        else:
            client = live
        llm = LLMSentimentAnalyzer(enabled=True, client=client)

    got = predict(args.arm, records, llm=llm)
    gold = [r["gold"] for r in records]
    total = len(records)
    correct = sum(g == p for g, p in zip(gold, got))

    print(f"Sentiment [{args.arm}]: {correct}/{total} = "
          f"{correct / total * 100:.1f}%   "
          f"(always-neutral floor: "
          f"{gold.count('neutral') / total * 100:.1f}%)")
    for label in ("negative", "positive"):
        n = gold.count(label)
        hit = sum(1 for g, p in zip(gold, got) if g == label and p == label)
        claimed = got.count(label)
        wrong = claimed - hit
        print(f"  {label:<9} recall {hit}/{n}"
              f"   claimed {claimed}, of which wrong {wrong}")
    print("  predicted: " + "  ".join(
        f"{k}={v}" for k, v in Counter(got).most_common()))
    if predict.tokens[0]:
        cost = (predict.tokens[0] / 1e6 * float(settings.ai_bulk_input_price)
                + predict.tokens[1] / 1e6 * float(settings.ai_bulk_output_price))
        print(f"  cost: ${cost:.4f} for {total} mentions "
              f"(${cost / total * 1000:.2f} per 1,000)")
    if args.show:
        for r, g, p in zip(records, gold, got):
            if g != p:
                print(f"    [{r['language']}] {r['entity'][:34]:<34} "
                      f"gold={g:<8} got={p:<8} {r['context'][:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
