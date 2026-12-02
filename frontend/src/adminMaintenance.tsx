/*  The jobs an operator has to run by hand, with a screen.
 *
 *  Three of these were documented as `curl` lines and two of them
 *  are in the memory notes as "re-run after any change to the
 *  registry" -- which is to say, work somebody is expected to
 *  remember to do, with no reminder and no way to do it.
 *
 *  All three change data or send mail, and all three already take
 *  the harmless side by default on the server. `DryRunAction` is
 *  that discipline on the screen: look, then decide.
 */

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import { DryRunAction } from "./dryRunAction";
import { Panel, Pill } from "./ui";

export function AdminMaintenance({ countryCode = "mk" }: { countryCode?: string }) {
  const review = useQuery({
    queryKey: ["entity-review-summary"],
    queryFn: api.entityReviewSummary,
  });

  const queued = review.data?.total_queued ?? 0;

  return (
    <Panel
      eyebrow="Maintenance"
      title="Jobs to run by hand"
      action={
        review.isError
          ? <Pill tone="coral">Queue not loaded</Pill>
          : <Pill tone={queued ? "gold" : "green"}>{queued} awaiting review</Pill>
      }
    >
      {review.isError ? (
        <p className="dry-run-problem">
          Could not read the review queue. That is not the same as the queue
          being empty.
        </p>
      ) : review.data ? (
        <p className="maintenance-queue">
          {review.data.note
            ?? `${review.data.corroborated} corroborated, `
               + `${review.data.repeated} repeated, ${review.data.thin} thin.`}
        </p>
      ) : null}

      <DryRunAction
        label="Recanonicalise the entity table"
        detail={
          // No backticks: this is a page, not a README, and they
          // render as the characters they are.
          "The canonical name is written once and every lookup compares "
          + "against it, so a change to the canonicaliser quietly splits "
          + "the table in two. Run this after any such change."
        }
        onPreview={() => api.recanonicaliseEntities(true)}
        onApply={() => api.recanonicaliseEntities(false)}
        countOf={(report) => report.stale + report.merges}
        describe={(report, applied) =>
          applied
            ? `Rewrote ${report.rewritten}, merged ${report.merges} away.`
            : report.stale + report.merges === 0
              ? `All ${report.entities} rows are already current.`
              : `${report.stale} of ${report.entities} rows are stale, and `
                + `${report.merges} would be merged away. Nothing changed.`
        }
        confirm={(count) =>
          `This rewrites ${count} row(s) of the column every lookup depends `
          + `on, and merges collisions away. It cannot be undone.`
        }
        applyLabel={(count) => `Rewrite ${count}`}
      />

      <DryRunAction
        label="Attach registry entities to watchlist names"
        detail={
          "A watchlist name with no entity behind it matches on text "
          + "alone, so it misses every inflected form."
        }
        previewLabel="Check"
        onPreview={() => api.resolveWatchlistNames(false, countryCode)}
        onApply={() => api.resolveWatchlistNames(true, countryCode)}
        countOf={(report) => report.resolved.length}
        describe={(report, applied) =>
          `${report.considered} name(s) looked at. `
          + `${report.resolved.length} ${applied ? "attached" : "would be attached"}, `
          + `${report.ambiguous.length} ambiguous, `
          + `${report.unresolved.length} with nothing in the registry.`
        }
        confirm={(count) => `This attaches ${count} name(s) to registry entities.`}
        applyLabel={(count) => `Attach ${count}`}
      />

      <DryRunAction
        label="Send today's client briefs"
        detail="The scheduler does this; this is the button for when it has not."
        onPreview={() => api.sendDailyBriefs(true, countryCode)}
        onApply={() => api.sendDailyBriefs(false, countryCode)}
        countOf={(report) => report.would_send ?? 0}
        describe={(report, applied) => {
          /* This route reports why per client rather than one
             reason for the run -- an address missing and an opt-out
             are different problems and the operator can fix one of
             them. The first draft read a `skipped_reason` that the
             weekly send has and this one does not; the build said
             so. */
          const held = [
            report.skipped_no_address
              ? `${report.skipped_no_address} with no address`
              : "",
            report.skipped_opted_out
              ? `${report.skipped_opted_out} opted out`
              : "",
          ].filter(Boolean).join(", ");
          const tail = held ? ` Held back: ${held}.` : "";
          return applied
            ? `Sent ${report.sent}, ${report.failed} failed.${tail}`
            : `Nothing was sent. ${report.would_send ?? 0} of `
              + `${report.considered} would go out.${tail}`;
        }}
        confirm={(count) =>
          `This emails ${count} client(s) their brief. It cannot be undone.`
        }
        applyLabel={(count) => `Send to ${count}`}
      />
    </Panel>
  );
}
