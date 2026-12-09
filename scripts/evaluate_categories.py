#!/usr/bin/env python3
"""Score article categorisation against a labelled sample.

The shipped categoriser had never been measured. It reported 0.71-0.95
confidence while assigning 65% of Macedonian articles to `sports` and
76% of Albanian ones to `tech`, and had found 25 political articles in
11,433 for a product whose subject is politics.

Arms:
  ml       what ships -- TF-IDF/Naive Bayes over an English keyword
           list's labels, which is what produced those numbers
  keyword  the keyword scorer alone, English words only
  llm      the model that already reads every article for entities

A gold label here is Claude's reading of a headline, not a Macedonian
speaker's. `alt` holds a second defensible category where the story is
genuinely two things; `--strict` refuses to accept it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import types
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402
from src.processing.categorizer import Categorizer  # noqa: E402
from src.processing.llm_categorizer import LLMCategorizer  # noqa: E402

ARMS = ("ml", "keyword", "llm")


class _Cache:
    """Record responses once, replay them for nothing afterwards."""

    def __init__(self, directory: Path, live, *, offline: bool):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self._live = live
        self._offline = offline
        self.hits = self.misses = 0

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
                "No cached response for this article and --offline was asked "
                "for. Run once without --offline, with a key, to record it."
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


def classify(arm, record, *, categorizer, llm):
    title, text = record["title"], record["text"]
    if arm == "llm":
        result = llm.classify(title, text)
        return (result.category or "", result.confidence,
                result.input_tokens, result.output_tokens)
    if arm == "keyword":
        r = categorizer.categorize_keyword(text, title)
    else:
        r = categorizer.categorize(text, title)
    return (r.category, r.confidence, 0, 0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("gold", nargs="?",
                    default="evals/categorisation/gold.jsonl", type=Path)
    ap.add_argument("--arm", choices=ARMS, default="ml")
    ap.add_argument("--cache", type=Path)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--strict", action="store_true",
                    help="do not accept the `alt` label")
    ap.add_argument("--show", action="store_true", help="print every miss")
    args = ap.parse_args()

    records = [json.loads(l) for l in args.gold.read_text(
        encoding="utf-8").splitlines() if l.strip()]

    # The `ml` arm must load the trained model the way the pipeline
    # does, or it silently measures the keyword fallback instead and
    # reports it as the shipped behaviour.
    model_path = Path(settings.models_dir) / "categorizer.pkl"
    categorizer = Categorizer(model_path=model_path)
    if args.arm == "ml" and categorizer.ml_pipeline is None:
        raise SystemExit(
            f"The ml arm needs the trained model at {model_path}, which is "
            "not there. Without it this would score the keyword fallback "
            "and call it the shipped categoriser."
        )
    llm = None
    if args.arm == "llm":
        live = None
        if not args.offline:
            key = settings.ai_api_key or settings.anthropic_api_key
            if not key:
                raise SystemExit(
                    "The llm arm needs AI_API_KEY in the environment, or "
                    "--offline with a populated --cache."
                )
            import anthropic
            live = anthropic.Anthropic(
                api_key=key, timeout=settings.ai_timeout_seconds
            )
        if args.cache is not None:
            client = types.SimpleNamespace(messages=_Cache(
                args.cache, live, offline=args.offline))
        elif args.offline:
            raise SystemExit("--offline needs --cache to replay from.")
        else:
            client = live
        llm = LLMCategorizer(enabled=True, client=client)

    hits = exact = 0
    by_lang = defaultdict(lambda: [0, 0])
    predicted = Counter()
    misses = []
    tokens = [0, 0]

    for record in records:
        got, confidence, tin, tout = classify(
            args.arm, record, categorizer=categorizer, llm=llm)
        tokens[0] += tin
        tokens[1] += tout
        predicted[got or "(none)"] += 1
        accept = {record["gold"]}
        if not args.strict and record.get("alt"):
            accept.add(record["alt"])
        ok = got in accept
        exact += got == record["gold"]
        hits += ok
        by_lang[record["language"]][0] += ok
        by_lang[record["language"]][1] += 1
        if not ok:
            misses.append((record["article_id"], record["language"],
                           record["gold"], got, confidence,
                           record["title"][:70]))

    total = len(records)
    print(f"Categorisation [{args.arm}]: {hits}/{total} = "
          f"{hits / total * 100:.1f}%  (exact-label only: "
          f"{exact / total * 100:.1f}%)")
    print("  by language: " + "  ".join(
        f"{lang} {c}/{n}" for lang, (c, n) in sorted(by_lang.items())))
    print("  predicted:   " + "  ".join(
        f"{k}={v}" for k, v in predicted.most_common()))
    if tokens[0]:
        cost = (tokens[0] / 1e6 * float(settings.ai_bulk_input_price)
                + tokens[1] / 1e6 * float(settings.ai_bulk_output_price))
        print(f"  cost: ${cost:.4f} for {total} articles "
              f"(${cost / total * 1000:.2f} per 1,000)")
    if args.show:
        for aid, lang, gold, got, confidence, title in misses:
            print(f"    {aid} [{lang}] gold={gold:<11} got={got or '-':<11} "
                  f"conf={confidence:.2f}  {title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
