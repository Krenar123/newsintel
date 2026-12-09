# Sentiment toward a named entity

45 entity mentions sampled at random from production on 9 December
2026, each with the exact `context_snippet` the pipeline hands the
analyser, labelled by Claude — **not by a Macedonian or Albanian
speaker**.

## What the label means

How the **entity** is portrayed in this context, not whether the news
is good or bad. A location where a crime happened is `neutral`; a
government accused of defending big capital is `negative`. The
distinction matters because this product sells "who is being attacked",
and an entity merely present in a grim story is not under attack.

Sentiment labelling is more subjective than category labelling, and a
few of these are genuinely arguable — a party whose accusations are
publicly rejected (mention 32) could defensibly be called neutral.

## Why "accuracy" is the wrong headline here

33 of 45 are neutral, so **always answering `neutral` scores 73.3%**.
Any arm must be judged against that floor, not against zero. The
number that matters for this product is **recall on negative**:

    arm      overall   negative recall   positive recall
    always-neutral  73.3%     0/6              0/6
    vader           75.6%     0/6              1/6

VADER is an English lexicon. It is not wrong so much as absent: it
returns 0.0 for Macedonian and Albanian because it matches nothing,
and that happens to be the right answer three times in four.
