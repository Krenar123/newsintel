/*  Publishing the free weekly brief.
 *
 *  The public page shipped on 2 December and nothing could put a
 *  brief on it: composing, counting the list and sending were three
 *  tested routes with no caller, so the only way to publish was a
 *  `curl`. That is the same gap section I was written about, newly
 *  made by giving the brief a reader.
 *
 *  The send is the one route in this product that puts something in
 *  a stranger's inbox. The server defaults `dry_run` to true for
 *  that reason; this screen keeps the dry run as the ordinary path
 *  and makes the real send a separate, deliberate act with the
 *  number it is about to mail written on it.
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  ApiError, api,
  type WeeklyBriefComposed, type WeeklyBriefSend,
} from "./api";
import { Panel, Pill } from "./ui";

/** Why nothing went out, as a sentence an operator can act on.
 *
 *  The server reports a reason for every one of these and the first
 *  version of this panel showed only the number, so "0 would go out"
 *  with a confirmed subscriber on the list looked like a bug in the
 *  list rather than a switch that is off.
 */
const SKIPPED: Record<string, string> = {
  no_brief_published: "No brief has been written for this week yet.",
  disabled: "Email is switched off (SMTP_ENABLED).",
  no_from_address: "No from-address is configured (BRIEF_EMAIL_FROM).",
  no_sender_identity: "No sender identity is configured, and the law here requires one on a mailing.",
  no_recipients: "Nobody on the list has confirmed.",
};

function problem(error: unknown): string {
  if (error instanceof ApiError && error.detail) return String(error.detail);
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function AdminNewsletter({ countryCode = "mk" }: { countryCode?: string }) {
  const queryClient = useQueryClient();
  const [composed, setComposed] = useState<WeeklyBriefComposed | null>(null);
  const [preview, setPreview] = useState<WeeklyBriefSend | null>(null);
  const [note, setNote] = useState("");
  /* Armed only by a dry run, and disarmed again by anything that
     changes what would go out. Nobody should be able to reach the
     real send without having just seen the number. */
  const [armed, setArmed] = useState(false);

  const list = useQuery({
    queryKey: ["weekly-subscribers", countryCode],
    queryFn: () => api.weeklyBriefSubscribers(countryCode),
  });

  const compose = useMutation({
    mutationFn: () => api.composeWeeklyBrief(countryCode),
    onSuccess: (result) => {
      setComposed(result);
      setPreview(null);
      setArmed(false);
      setNote("");
    },
    onError: (error) => setNote(problem(error)),
  });

  const dryRun = useMutation({
    mutationFn: () => api.sendWeeklyBrief(true, countryCode),
    onSuccess: (result) => {
      setPreview(result);
      setArmed((result.would_send ?? 0) > 0);
      setNote("");
    },
    onError: (error) => {
      setArmed(false);
      setNote(problem(error));
    },
  });

  const send = useMutation({
    mutationFn: () => api.sendWeeklyBrief(false, countryCode),
    onSuccess: (result) => {
      setPreview(result);
      setArmed(false);
      queryClient.invalidateQueries({ queryKey: ["weekly-subscribers"] });
    },
    onError: (error) => {
      setArmed(false);
      setNote(problem(error));
    },
  });

  const counts = list.data?.counts ?? {};
  const confirmed = counts.confirmed ?? 0;
  const pending = counts.pending ?? 0;
  const emailOff = list.data ? !list.data.email_enabled : false;

  return (
    <Panel
      eyebrow="Newsletter"
      title="The free weekly brief"
      action={
        list.isError
          ? <Pill tone="coral">Not loaded</Pill>
          : <Pill tone={confirmed ? "green" : "default"}>{confirmed} confirmed</Pill>
      }
    >
      {list.isError ? (
        <div className="empty-state">
          Could not read the list. That is not the same as the list being
          empty &mdash; do not send on the strength of it.
        </div>
      ) : (
        <p className="newsletter-counts">
          {confirmed} confirmed, {pending} waiting to confirm.
          {" "}Who is on the list is deliberately not shown anywhere.
        </p>
      )}

      {emailOff ? (
        <p className="newsletter-warning">
          Email is switched off (<code>SMTP_ENABLED</code>), so nothing can be
          sent and nobody can subscribe. The public page still reads.
        </p>
      ) : null}

      <div className="newsletter-actions">
        <button
          type="button"
          onClick={() => compose.mutate()}
          disabled={compose.isPending}
        >
          {compose.isPending ? "Writing…" : "Write this week's brief"}
        </button>
        <button
          type="button"
          onClick={() => dryRun.mutate()}
          disabled={dryRun.isPending || send.isPending}
        >
          {dryRun.isPending ? "Composing…" : "Dry run"}
        </button>
      </div>

      {composed ? (
        <p className="newsletter-note">
          Written: {composed.title} &mdash; {composed.stories} stor
          {composed.stories === 1 ? "y" : "ies"}. Re-running replaces this
          week's rather than adding a second.
        </p>
      ) : null}

      {preview ? (
        <div className="newsletter-preview">
          <p>
            {preview.dry_run ? (
              <>
                <strong>Nothing was sent.</strong> {preview.would_send ?? 0}{" "}
                message{(preview.would_send ?? 0) === 1 ? "" : "s"} would go out
                {preview.sample_subject ? `, subject "${preview.sample_subject}"` : ""}.
                {preview.skipped_reason ? (
                  <>
                    {" "}
                    {SKIPPED[preview.skipped_reason]
                      ?? `Reported reason: ${preview.skipped_reason}.`}
                  </>
                ) : null}
              </>
            ) : (
              <>
                <strong>Sent.</strong> {preview.sent ?? 0} delivered,{" "}
                {preview.failed ?? 0} failed, {preview.skipped ?? 0} skipped.
                {preview.skipped_reason ? (
                  <>
                    {" "}
                    {SKIPPED[preview.skipped_reason]
                      ?? `Reported reason: ${preview.skipped_reason}.`}
                  </>
                ) : null}
              </>
            )}
          </p>
        </div>
      ) : null}

      {/* The real send appears only after a dry run has said how many
          it would be. An operator who has not seen that number is an
          operator guessing at how many strangers they are mailing. */}
      {armed ? (
        <div className="newsletter-send">
          <p>
            This sends {preview?.would_send ?? 0} real message
            {(preview?.would_send ?? 0) === 1 ? "" : "s"}. It cannot be undone.
          </p>
          <button
            type="button"
            className="newsletter-danger"
            onClick={() => send.mutate()}
            disabled={send.isPending}
          >
            {send.isPending ? "Sending…" : `Send to ${preview?.would_send ?? 0}`}
          </button>
        </div>
      ) : null}

      {note ? <p className="newsletter-problem">{note}</p> : null}
    </Panel>
  );
}
