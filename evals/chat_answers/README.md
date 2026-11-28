# Chat answer eval

What this answers: **when a client asks their workspace a question, is
the answer about what they asked, do the citations under it support it,
and when the product has nothing, does it say so.**

The chat is the surface the product is sold on. It is also the one with
no number against it: `tests/fixtures/rag_retrieval_mk.yaml` holds ten
documents written by hand and five queries over them, which
`scripts/evaluate_rag_retrieval.py` scores. That is a unit test for the
ranker. It cannot say how often a real client gets an answer about
something else.

## What it measured, 28 November 2026

26 questions asked of six client workspaces over the 1,578-article
corpus collected on 26 November, in the window 27 October to 26
November. 489 (question, article) judgements, every one of them read.

| | as shipped that morning | after the fixes below |
|---|---|---|
| answered the question that was asked | 23/26 (88%) | **25/26 (96%)** |
| citations that were about it | 23/150 (**15%**) | **58/166 (35%)** |
| of the articles that answer the question, found | 4/57 (**7%**) | **27/57 (47%)** |
| said so when it had nothing | 0/4 | **4/4** |

**What that means in a sentence.** A client asking their workspace a
question used to get eight citations of which one was about what they
asked, and the product never once said it had nothing. It now gets
roughly three in eight, finds about half the articles that answer the
question, and says so when the subject is not in its corpus. Three in
eight is not good. It is the difference between a screen that is mostly
noise and one a person can work with, and the remaining noise is
described below.

The fixes were read off the seventeen calibration questions. On the nine
held out -- chosen by a hash of the question id, not by hand -- the same
code answers 8 of 9 questions in the right mode, 18 of 46 citations
belong, and it finds 5 of the 8 articles with an enumerated gold set.
Nine questions is an anecdote; it is there to catch tuning to the set,
and it did not.

**By language**, which is where the set says something the headline does
not:

| | questions | right mode | citations that belong | articles found |
|---|---|---|---|---|
| Macedonian | 14 | 14/14 | 24/88 (27%) | 15/35 (43%) |
| Albanian | 5 | 5/5 | 21/40 (52%) | 12/13 (92%) |
| English | 7 | 6/7 | 13/38 (34%) | **0/9 (0%)** |

The English row is the finding. See **What cannot be fixed this way**.

## What was wrong, and what was fixed

Each of these was found by reading what the product answered, and each
has a guard in `tests/test_chat_answers.py` that was confirmed to fail
when the fix is reverted.

1. **The thirty-day window was the last three hours.** The chat reads
   the client's matched articles newest first and keeps 120 of them.
   A party war room in this corpus matched 744 articles over thirty
   days, and the newest 120 of those spanned under three hours;
   everything older was unreachable whatever the question. The
   restrictions line went on saying the answer covered thirty days.
   This one defect accounts for almost all of the missing recall:
   lifting the cap, with nothing else changed, took the shipped
   figure from 7% to 47%. The fix is not a bigger cap -- it is a
   second read of the same permitted scope, narrowed to the words of
   the question, so the 120 are the ones the question is about.
2. **The question was searched for with the words it was asked in.**
   "Што е кажано за мене оваа недела?" has no subject in it: every word
   belongs to the asking. The query became оваа and недела, the top
   citation was an article about Sunday as a working day, a bear in a
   library sat at number six, and the confidence read "high". Every
   English prompt the product offers -- it ships an English interface --
   retrieved on has, been, said, come, up, our, needs, and found the
   one article in a Macedonian corpus with English in it: a Formula One
   story quoting a tweet.
3. **A list of asking words is a list of the few somebody thought of.**
   So there is a second rule that needs no maintaining: a word matching
   more than a third of the client's permitted articles cannot tell one
   of them from another, and is not allowed to be a document's only
   evidence. On this set се was in 99% of a client's window and го in
   69%, while every word that carried the subject of a question sat at
   15% or below. The rule has a floor under it -- two documents out of
   three is 67% and means nothing -- because a share is not evidence
   about a word when the pool is small.
4. **A spelling was counted as a second word.** Every document is
   indexed in Cyrillic and in Latin, so Мицкоски and mickoski both
   match, and a document carrying half the question reported full
   coverage of it. Coverage is now over the question's words.
5. **How loudly a document answered came before how much of it.** Asked
   what the prime minister said about the budget, four of the eight
   citations carried only his name, because a name eight times in a
   title outscores a name and a budget once each.
6. **The question the product wrote itself was routed by its own
   label.** Three of the four one-click prompts are built by pasting a
   watchlist or risk label into a sentence, and the labels are stored
   in English, so "Кои портали го движат personal attack signals?" was
   read as a question about attacks and answered with an attack
   timeline. A question that names the kind of answer it wants has said
   more than a topic word buried in its subject.
7. **Asking what somebody said was read as asking for help saying it.**
   "Која е реакцијата на СДСМ за парите за спортот?" went to the desk
   that drafts a response, and the article carrying SDSM's actual
   reaction was never cited. Response help is asked for in the first
   person.
8. **It never said it had nothing.** Of four questions in this set that
   cannot be answered -- a subject with no coverage in the window, a
   question with no subject in it -- the product answered all four with
   eight citations each. It now reports the words of the question that
   no permitted article contains, the words that no one article
   contains together (Граѓански Фронт is a party and also two common
   words, both in this corpus and never side by side), and the case
   where the question narrowed nothing at all. A history question with
   no name to look up now cites nothing, rather than printing eight
   articles under a sentence saying there is no history to show.
9. **Confidence counted what came back.** Three sources and six
   articles and the answer read "high", whatever those articles were
   about. An answer the question's own words did not reach is the
   client's recent coverage chosen by their watchlist -- often the best
   available answer, never a confident one.

## What cannot be fixed this way

**An English-language client cannot search this corpus.** Of the seven
English questions, the one with an enumerated gold set scores zero: the
word *budget* appears in no article in the client's window, because the
articles are in Macedonian and Albanian. Nothing in retrieval reaches
this. It needs the question translated before it is searched, or the
articles indexed in English, and until one of those exists the English
interface the product ships cannot answer a question about a subject.
The product now at least says which word it has never seen.

**A name in one language does not find the same name in the other.**
"Што се пишуваше за средбата на Филипче со Рама?" is answered by one
article in the window, an Albanian one, and neither arm finds it:
Filipçen and Ramën are the Albanian definite forms, and the ranker
matches whole words. The transliteration bridge is there and correct --
Филипче and Filipçe both normalise to filipche -- and the inflection
defeats it. A prefix rule would reach Filipçen and not Ramën; stemming
would reach both, and is a larger thing than this change.

**Relevance here is one annotator's reading.** For the questions scored
on precision alone, "about what this client is monitored for" means
their watchlist's own terms, which is the only definition of "me" the
product has for a client with no named persona.

## How the set is drawn

26 questions asked of six client workspaces over the 1,578-article
corpus collected on 26 November 2026, in the window 27 October to 26
November.

Twelve of them are not invented. The client dashboard builds four
one-click prompts from each client's own watchlist and risk list
(`frontend/src/clientDashboard.tsx`, `starterQuestions`), and they are
recorded here exactly as the interface composes them -- including
`Што стои зад personal attack signals?`, where a Macedonian button
carries an English watchlist label, because that is the string the
product sends. Tidying it up would measure a question the product never
asks. The rest are questions a client of that type would type, about
things that happened in the window.

The clients are the six demo workspaces the product seeds, used as they
are. Their watchlists are what defines "about me" for a client with no
named persona, and the runner reads them from the database rather than
from this file, so the set cannot drift away from the configuration it
was labelled against without the corpus check noticing.

### What a right answer is

Each question carries `expect`: the modes that count as answering what
was asked, whether it is answerable at all, and how recall is scored.

`recall: enumerated` means somebody wrote a rule from the question's own
words and their synonyms, ran it over the **whole** permitted window --
not the slice the product reads -- read every article it found, and
marked each relevant or not. Recall is complete with respect to that
rule and no further: an article that answers the question in words the
rule does not hold is not counted against the product. The rules are in
`questions.yaml` and several say in their own description where they
stop, usually at a language boundary.

`recall: open` means the honest gold set is "most of this client's
coverage" and there is no rule that enumerates it. Those questions are
scored on precision alone: is the article the product put under its
answer about what this client is monitored for.

`answerable: false` marks a question the product should refuse -- the
subject has no coverage in the window, or the question has no subject.
Those are scored on the refusal alone and their citations are not
judged. Charging one failure to two numbers would make precision depend
on how many articles an abstention printed.

### Where the judgements come from

`judgements.jsonl`, one line per (question, article): the rule's
candidates and everything either arm cited, each read and marked.
Pooling on the system's own output is fine for precision -- it is
exactly the set a client saw -- and never used for recall, which is why
the rules exist.

Each line carries the article's title as it stood when it was judged.
The runner compares them against the corpus and stops if any differs, so
these labels cannot be scored against a different snapshot by accident.

### The two arms

`shipped` is the production path exactly as a client meets it.
`full_window` is the same retriever with the hundred-and-twenty-article
cap lifted off the permitted pool. What the second finds and the first
does not is evidence the ranker never saw, as against evidence it saw
and ranked badly -- the same separation the attack eval's oracle arm
makes between the sentence logic and the registry.

On the morning's code the two arms were 7% and 47% recall, which is
what named the cap as the defect. On the fixed code they are 47% and
51%: the second read, narrowed to the question's words, reaches all but
two of the articles the cap was hiding, at a fraction of the cost --
ranking a client's whole window takes about forty-five minutes for
these 26 questions against six.

No AI provider is called. Without a key the grounded-AI wrapper leaves
the deterministic answer in place, and that is what ships today.

**One thing about the corpus these numbers were taken on.** 100 of its
1,578 articles had ever been through the processing pipeline, so 94% of
it carried no entity mentions -- and entity mentions feed the
retriever's entity bonus. Scored against a processed copy the same code
reads **37% / 51%**. The numbers above are what a client met on the day;
the processed pair is what the code does once the pipeline has caught
up. `/api/v1/admin/live-ops` now reports the backlog, which is how this
was found at all.

## What the labels are, and what they are not

One annotator. An article is relevant to a question when it is about
what the question asked; for the open questions, when it is about what
that client's watchlist says they are monitored for. Three boundaries
were drawn and are recorded in the rules' descriptions:

- A passing mention is not a subject. A column on authoritarianism that
  names Alta bank once does not answer "what is happening with Alta
  bank".
- A politician being quoted is not their party being written about. "Which
  media write about VLEN" counts articles about VLEN, not every article
  where somebody from VLEN speaks.
- Direction matters, as it does in the attack set. An article where the
  target does the accusing does not answer "who attacked them".

Nobody has checked these labels against a second reader, and the
Macedonian and Albanian are Claude's.

## Running it

```bash
DATABASE_URL=sqlite:///path/to/corpus.db python scripts/evaluate_chat_answers.py --arm both
```

```bash
DATABASE_URL=sqlite:///path/to/corpus.db python scripts/evaluate_chat_answers.py --split holdout --examples 30
```

`--language mk|sq|en` narrows it; `--json` prints the per-question rows.

## Extending it

Add a question to `questions.yaml`, give it a rule if its gold set can be
enumerated, then judge the rule's candidates and whatever the arms cite.
The schema is guarded by `tests/test_chat_answers.py::TestTheQuestionSet`.
