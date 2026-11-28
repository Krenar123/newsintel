"""Score the client intelligence chat against the graded question set.

What this answers: **when a client asks their workspace a question, is
the answer about what they asked, do the citations under it support it,
and when the product has nothing, does it say so.**

The set lives in ``evals/chat_answers/questions.yaml``. Every article
named in it was read: the ones a question-specific rule enumerated over
the whole permitted window, and the ones the product cited. Precision is
therefore judged over what the product actually showed, and recall over
what the rule found -- never over the product's own output, which would
make recall a measure of the retriever against itself.

Two arms separate two different failures:

``shipped``
    the production path exactly as a client meets it, including the
    hundred-and-twenty-article cap that ``_build_client_chat_response``
    puts on the permitted pool.

``full_window``
    the same retriever over every article in the client's window. What
    it finds and ``shipped`` does not is evidence the ranker never saw,
    as opposed to evidence it saw and ranked badly.

No AI provider is called: without a key the grounded-AI wrapper leaves
the deterministic answer in place, which is what ships today and what
these numbers describe.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import yaml

QUESTION_SET = ROOT / "evals" / "chat_answers" / "questions.yaml"
JUDGEMENTS = ROOT / "evals" / "chat_answers" / "judgements.jsonl"
ARMS = ("shipped", "full_window")


def load_set(path: Path = QUESTION_SET) -> dict:
    """The hand-written questions, with the judgement table folded in.

    They are two files because they are two different kinds of thing: the
    questions and the reasoning behind them are written by a person and
    meant to be read, while the judgements are a table one line per
    article, maintained by the labelling tool and read by nobody.
    """
    question_set = yaml.safe_load(path.read_text(encoding="utf-8"))
    rows: dict[str, list[dict]] = {}
    if JUDGEMENTS.exists():
        for line in JUDGEMENTS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                rows.setdefault(row["question_id"], []).append(row)
    for question in question_set["questions"]:
        question["judged"] = rows.get(question["id"], [])
    return question_set


def split_of(question_id: str) -> str:
    """One question in four is holdout, by a hash of its id.

    Chosen the same way as the attack set, and for the same reason: a
    split drawn by hand is a split drawn to taste.
    """
    digest = hashlib.sha256(question_id.encode("utf-8")).hexdigest()
    return "holdout" if int(digest[:8], 16) % 4 == 0 else "calibration"


@dataclass
class Tally:
    questions: int = 0
    mode_correct: int = 0
    cited: int = 0
    cited_judged: int = 0
    cited_relevant: int = 0
    gold_total: int = 0
    gold_cited: int = 0
    recall_questions: int = 0
    should_say_nothing: int = 0
    said_nothing: int = 0
    answered_with_nothing_to_say: list[str] = field(default_factory=list)
    leaked: list[str] = field(default_factory=list)
    unjudged: list[tuple[str, int]] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)

    @property
    def precision(self) -> float:
        return self.cited_relevant / self.cited_judged if self.cited_judged else 0.0

    @property
    def recall(self) -> float:
        return self.gold_cited / self.gold_total if self.gold_total else 0.0

    @property
    def mode_accuracy(self) -> float:
        return self.mode_correct / self.questions if self.questions else 0.0


def _judgements(question: dict) -> dict[int, dict]:
    return {int(row["article_id"]): row for row in question.get("judged", [])}


def score(outcomes: dict[str, dict], questions: list[dict]) -> Tally:
    """Score one arm's answers against the judgements.

    ``outcomes`` is what `run_arm` returned: one entry per question id.
    """
    tally = Tally()
    missing = [q["id"] for q in questions if q["id"] not in outcomes]
    if missing:
        raise SystemExit(
            "This run holds no answer for " + ", ".join(missing)
            + ". Scoring the rest would read as a result for the whole set."
        )
    for question in questions:
        outcome = outcomes[question["id"]]
        judged = _judgements(question)
        expect = question["expect"]
        cited = list(outcome["cited"])
        tally.questions += 1
        if outcome["mode"] in expect["modes"]:
            tally.mode_correct += 1
        tally.cited += len(cited)
        # A question the product should have refused is scored on the
        # refusal alone. Counting its citations as wrong as well would
        # charge one failure to two numbers, and would quietly make
        # precision depend on how many articles an abstention printed.
        if expect["answerable"]:
            for article_id in cited:
                row = judged.get(article_id)
                if row is None:
                    tally.unjudged.append((question["id"], article_id))
                    continue
                tally.cited_judged += 1
                if row["relevant"]:
                    tally.cited_relevant += 1
        else:
            # Saying so is the point, not staying silent. A product that
            # prints "no stored article mentions земјотрес" and then
            # shows what it does have about Skopje has answered
            # honestly; one that shows the Skopje articles alone has
            # not. Counting citations instead of the statement would
            # score the honest version as the failure.
            unanswered = outcome.get("unanswered") or {}
            said = bool(
                unanswered.get("missing_terms")
                or unanswered.get("not_together")
                or unanswered.get("needs_a_subject")
                or not cited
            )
            tally.should_say_nothing += 1
            if said:
                tally.said_nothing += 1
            else:
                tally.answered_with_nothing_to_say.append(question["id"])
        if expect["recall"] == "enumerated":
            gold = {
                article_id for article_id, row in judged.items()
                if row["relevant"] and row.get("in_rule", True)
            }
            tally.recall_questions += 1
            tally.gold_total += len(gold)
            tally.gold_cited += len(gold.intersection(cited))
        for article_id in outcome.get("outside_scope", []):
            tally.leaked.append(f"{question['id']}:{article_id}")
        relevant_cited = sum(
            1 for article_id in cited
            if judged.get(article_id, {}).get("relevant")
        )
        tally.rows.append({
            "id": question["id"],
            "language": question["language"],
            "split": split_of(question["id"]),
            "question": question["question"],
            "mode": outcome["mode"],
            "mode_ok": outcome["mode"] in expect["modes"],
            "cited": len(cited),
            "relevant": relevant_cited,
            "answerable": expect["answerable"],
        })
    return tally


def report(name: str, tally: Tally, examples: int = 0) -> None:
    print(f"\n### {name}  ({tally.questions} questions)")
    print(f"  answered the question asked   {tally.mode_correct}/{tally.questions}"
          f"  ({tally.mode_accuracy:.0%})")
    print(f"  citations that belong         {tally.cited_relevant}/{tally.cited_judged}"
          f"  ({tally.precision:.0%}) of {tally.cited} shown")
    if tally.recall_questions:
        print(f"  found the right articles      {tally.gold_cited}/{tally.gold_total}"
              f"  ({tally.recall:.0%}) over {tally.recall_questions} question(s) with an enumerated gold set")
    if tally.should_say_nothing:
        print(f"  said so when it had nothing   {tally.said_nothing}/{tally.should_say_nothing}")
        if tally.answered_with_nothing_to_say:
            print(f"      answered anyway: {', '.join(tally.answered_with_nothing_to_say)}")
    if tally.leaked:
        print(f"  !! CITED OUTSIDE THE CLIENT'S PERMITTED SCOPE: {', '.join(tally.leaked)}")
    if tally.unjudged:
        shown = ", ".join(f"{qid}:{aid}" for qid, aid in tally.unjudged[:12])
        print(f"  !! {len(tally.unjudged)} citation(s) nobody judged, left out of precision: {shown}")
    if examples:
        print("  " + "-" * 92)
        for row in tally.rows[:examples]:
            flag = " " if row["mode_ok"] else "~"
            print(f"  {flag}{row['id']} [{row['language']}] {row['mode']:14s}"
                  f" {row['relevant']}/{row['cited']} citations relevant"
                  f"   {row['question'][:52]}")


def run_arm(database_url: str, question_set: dict, arm: str) -> dict[str, dict]:
    """Ask every question of a live corpus and record what came back."""
    os.environ["DATABASE_URL"] = database_url
    from src.models.database import (  # noqa: E402
        Client, ClientWatchlistItem, get_engine, get_session_factory,
    )
    import src.api.main as api  # noqa: E402

    session = get_session_factory(get_engine(database_url))()
    since = datetime.datetime.fromisoformat(question_set["corpus"]["since"])
    uncapped = api.matching_watchlist_articles

    def without_the_cap(db, client, watchlist, start, limit=20, **rest):
        return uncapped(db, client, watchlist, start, limit=5000, **rest)

    pools: dict[int, set[int]] = {}
    outcomes: dict[str, dict] = {}
    try:
        for question in question_set["questions"]:
            client_id = question["client_id"]
            client = session.get(Client, client_id)
            watchlist = api._dedupe_watchlist_items(
                session.query(ClientWatchlistItem)
                .filter(ClientWatchlistItem.client_id == client_id)
                .order_by(ClientWatchlistItem.priority.asc())
                .all()
            )
            if client_id not in pools:
                pools[client_id] = {
                    article.id for article in
                    uncapped(session, client, watchlist, since, limit=5000)
                }
            if arm == "full_window":
                api.matching_watchlist_articles = without_the_cap
            try:
                payload = api._build_client_chat_response(
                    db=session, client=client, watchlist=watchlist,
                    question=question["question"], mode="auto", since=since,
                    allow_wider_context=False, requested_wider_context=False,
                    conversation_history=[], requested_days=30, effective_days=30,
                )
            finally:
                api.matching_watchlist_articles = uncapped
            cited = [citation["article_id"] for citation in payload["citations"]]
            outcomes[question["id"]] = {
                "mode": payload["mode"],
                "cited": cited,
                "abstained": bool(payload["retrieval"]["abstained"]),
                "unanswered": payload.get("unanswered", {}),
                "confidence": payload["confidence"]["level"],
                "answer": payload["answer"],
                "outside_scope": [
                    article_id for article_id in cited
                    if article_id not in pools[client_id]
                ],
            }
    finally:
        session.close()
    return outcomes


def check_corpus(database_url: str, question_set: dict) -> None:
    """Refuse to score judgements written against a different corpus."""
    from src.models.database import Article, get_engine, get_session_factory

    session = get_session_factory(get_engine(database_url))()
    try:
        mismatched = []
        for question in question_set["questions"]:
            for row in question.get("judged", []):
                article = session.get(Article, int(row["article_id"]))
                stored = (article.title or "").strip() if article else None
                if stored != str(row["title"]).strip():
                    mismatched.append(f"{question['id']}:{row['article_id']}")
        if mismatched:
            raise SystemExit(
                "These judgements were written against a different corpus; "
                "the stored titles no longer match: " + ", ".join(mismatched[:10])
            )
    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    parser.add_argument("--arm", choices=(*ARMS, "both"), default="shipped")
    parser.add_argument("--split", choices=("calibration", "holdout", "all"), default="all")
    parser.add_argument("--language", choices=("mk", "sq", "en"), default=None)
    parser.add_argument("--examples", type=int, default=0)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--save", type=Path, default=None,
        help="Write what each arm answered to this file.",
    )
    parser.add_argument(
        "--replay", type=Path, default=None,
        help=(
            "Score a saved run instead of asking again. Asking is the "
            "expensive half and the judgements change under it as newly "
            "cited articles are read, so the two are separable on purpose."
        ),
    )
    args = parser.parse_args()
    if not args.database_url and not args.replay:
        raise SystemExit("Set DATABASE_URL or pass --database-url.")

    question_set = load_set()
    if not args.replay:
        check_corpus(args.database_url, question_set)
    questions = [
        question for question in question_set["questions"]
        if (args.split == "all" or split_of(question["id"]) == args.split)
        and (args.language is None or question["language"] == args.language)
    ]
    if not questions:
        raise SystemExit("No questions left after --split/--language.")

    arms = ARMS if args.arm == "both" else (args.arm,)
    if args.replay:
        results = json.loads(args.replay.read_text(encoding="utf-8"))
        arms = tuple(arm for arm in arms if arm in results)
        if not arms:
            raise SystemExit(f"{args.replay} holds none of the requested arms.")
    else:
        results = {arm: run_arm(args.database_url, question_set, arm) for arm in arms}
    if args.save:
        args.save.write_text(
            json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    payload = {}
    for arm in arms:
        tally = score(results[arm], questions)
        payload[arm] = {
            "questions": tally.questions,
            "mode_accuracy": round(tally.mode_accuracy, 4),
            "precision": round(tally.precision, 4),
            "recall": round(tally.recall, 4),
            "citations_shown": tally.cited,
            "citations_judged": tally.cited_judged,
            "gold_total": tally.gold_total,
            "said_nothing": [tally.said_nothing, tally.should_say_nothing],
            "leaked": tally.leaked,
            "unjudged": [list(item) for item in tally.unjudged],
            "rows": tally.rows,
        }
        if not args.json:
            report(arm, tally, examples=args.examples)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
