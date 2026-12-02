/*  Look before you change it.
 *
 *  Four routes in the admin API share one shape: they take
 *  `dry_run` (or `apply`), they default to the harmless side, and
 *  they report in full what the real run would do. Sending the
 *  weekly brief, sending the daily briefs, recanonicalising the
 *  entity table and resolving watchlist names.
 *
 *  Each of those server defaults is deliberate and documented --
 *  "rewriting the column every lookup depends on is not something
 *  to discover afterwards" -- and a screen can undo all of it by
 *  wiring a single button straight to the apply call. This is the
 *  discipline in one place rather than copied four times: the
 *  preview is the ordinary path, the real run is not rendered at
 *  all until a preview has said what it would do, and anything that
 *  makes the preview stale takes it away again.
 */

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ApiError } from "./api";

function problem(error: unknown): string {
  if (error instanceof ApiError && error.detail) return String(error.detail);
  return error instanceof Error ? error.message : "Something went wrong.";
}

export type DryRunActionProps<TPreview> = {
  /** What this does, in the operator's words. */
  label: string;
  /** One line on why it exists and when to run it. */
  detail?: string;
  previewLabel?: string;
  /** The harmless call. Returns whatever the route reports. */
  onPreview: () => Promise<TPreview>;
  /** The real one. Only reachable after a preview that counted something. */
  onApply: () => Promise<TPreview>;
  /** How many rows/messages the real run would touch. Zero means the
   *  real run is not offered: there is nothing to confirm. */
  countOf: (preview: TPreview) => number;
  /** What the preview said, as a sentence. */
  describe: (preview: TPreview, applied: boolean) => string;
  /** The sentence on the confirmation itself. */
  confirm: (count: number) => string;
  applyLabel: (count: number) => string;
};

export function DryRunAction<TPreview>({
  label,
  detail,
  previewLabel = "Dry run",
  onPreview,
  onApply,
  countOf,
  describe,
  confirm,
  applyLabel,
}: DryRunActionProps<TPreview>) {
  const [preview, setPreview] = useState<TPreview | null>(null);
  const [applied, setApplied] = useState(false);
  const [armed, setArmed] = useState(false);
  const [note, setNote] = useState("");

  const disarm = (message = "") => {
    setArmed(false);
    setNote(message);
  };

  const dryRun = useMutation({
    mutationFn: onPreview,
    onSuccess: (result) => {
      setPreview(result);
      setApplied(false);
      setArmed(countOf(result) > 0);
      setNote("");
    },
    onError: (error) => disarm(problem(error)),
  });

  const apply = useMutation({
    mutationFn: onApply,
    onSuccess: (result) => {
      setPreview(result);
      setApplied(true);
      disarm();
    },
    onError: (error) => disarm(problem(error)),
  });

  const count = preview ? countOf(preview) : 0;

  return (
    <div className="dry-run">
      <div className="dry-run-head">
        <div>
          <strong>{label}</strong>
          {detail ? <p className="dry-run-detail">{detail}</p> : null}
        </div>
        <button
          type="button"
          onClick={() => dryRun.mutate()}
          disabled={dryRun.isPending || apply.isPending}
        >
          {dryRun.isPending ? "Checking…" : previewLabel}
        </button>
      </div>

      {preview ? (
        <p className="dry-run-result">{describe(preview, applied)}</p>
      ) : null}

      {armed ? (
        <div className="dry-run-confirm">
          <p>{confirm(count)}</p>
          <button
            type="button"
            className="dry-run-danger"
            onClick={() => apply.mutate()}
            disabled={apply.isPending}
          >
            {apply.isPending ? "Working…" : applyLabel(count)}
          </button>
        </div>
      ) : null}

      {note ? <p className="dry-run-problem">{note}</p> : null}
    </div>
  );
}
