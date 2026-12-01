/*  What the alerts actually found.
 *
 *  The server has written `alert_notifications` since the alert engine
 *  shipped, and serves them at three routes. On 1 December 2026 the
 *  string "notification" appeared zero times under `frontend/src`: an
 *  alert fired, the row was written, and nobody was told. A client's
 *  Alerts page showed the rules and the risk items, and never once
 *  showed that a rule had matched something.
 *
 *  Two things the probe found before this was written, both fixed in
 *  `src/api/main.py`. A client could read the unread list but got 403
 *  on the history and on marking one read, because the listing had
 *  been widened to cover alerts an operator set up for the client and
 *  the other two routes still asked whether the caller's address had
 *  created the alert. A badge nobody could clear.
 *
 *  And `articles_matched` is not `payload.articles.length`. The engine
 *  keeps a sample. Printing the sample as the finding would under-
 *  report the thing the client pays to be told -- the same defect
 *  class as a cap reported as a count, which this product has had
 *  before.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type AlertNotification } from "./api";
import { Panel, Pill, dateLabel } from "./ui";

/** Newest first, and never more than the server sent. */
function ordered(rows: AlertNotification[]): AlertNotification[] {
  return [...rows].sort((a, b) => b.sent_at.localeCompare(a.sent_at));
}

/** How many matched, and how many of those are shown here.
 *
 *  One sentence, because two numbers in two places is how a reader
 *  ends up believing the smaller one.
 */
export function matchSentence(notification: AlertNotification): string {
  const matched = notification.articles_matched ?? 0;
  const shown = notification.payload?.articles?.length ?? 0;
  const noun = matched === 1 ? "article" : "articles";
  if (!matched) return "No articles recorded against this.";
  if (shown && shown < matched) {
    return `${matched} ${noun} matched; the ${shown} below are a sample.`;
  }
  return `${matched} ${noun} matched.`;
}

function NotificationCard({
  notification,
  alertName,
  onRead,
  reading,
  /** Under the rule itself, where naming the rule again is noise and
   *  the engine's own "Matched on X" reads as a heading when it is a
   *  sentence. The date and the count carry it. */
  compact = false,
}: {
  notification: AlertNotification;
  alertName?: string;
  onRead?: (id: number) => void;
  reading?: boolean;
  compact?: boolean;
}) {
  const articles = notification.payload?.articles ?? [];
  return (
    <article className="notification-card">
      <div className="notification-head">
        <div>
          {compact ? null : (
            <h4>{alertName ?? notification.payload?.message ?? "Alert"}</h4>
          )}
          <p className="notification-meta">
            {dateLabel(notification.sent_at)} &middot; {matchSentence(notification)}
          </p>
        </div>
        {onRead ? (
          <button
            type="button"
            className="text-button"
            disabled={reading}
            onClick={() => onRead(notification.id)}
          >
            {reading ? "Marking…" : "Mark read"}
          </button>
        ) : notification.is_read ? (
          <Pill>read</Pill>
        ) : null}
      </div>
      {articles.length ? (
        <ul className="notification-articles">
          {articles.map((article) => (
            <li key={article.id}>
              <a href={article.url} target="_blank" rel="noreferrer">
                {article.title}
              </a>
              <span className="notification-source">{article.source}</span>
              {article.reason ? (
                <span className="notification-reason">{article.reason}</span>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </article>
  );
}

/** The unread list, on the client's own Alerts page. */
export function UnreadNotifications({
  userEmail,
  alertNames,
}: {
  userEmail: string;
  alertNames?: Record<number, string>;
}) {
  const queryClient = useQueryClient();
  const unread = useQuery({
    queryKey: ["notifications", "unread", userEmail],
    queryFn: () => api.unreadNotifications(userEmail),
    enabled: Boolean(userEmail),
  });
  const markRead = useMutation({
    mutationFn: (id: number) => api.markNotificationRead(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  // Three states, not two. A failed request rendering the empty state
  // tells a client nothing has fired when the truth is that nobody
  // asked -- the same mistake the alert list made before it was fixed.
  if (unread.isError) {
    return (
      <Panel title="What your alerts found">
        <div className="empty-state">
          Could not check for new findings. This does not mean there are none
          &mdash; it means we could not look. Try again, and tell us if it
          persists.
        </div>
      </Panel>
    );
  }

  const rows = ordered(unread.data ?? []);

  return (
    <Panel
      title="What your alerts found"
      action={rows.length ? <Pill tone="coral">{rows.length} new</Pill> : null}
    >
      {unread.isLoading ? (
        <div className="empty-state">Checking&hellip;</div>
      ) : rows.length ? (
        <div className="notification-list">
          {rows.map((notification) => (
            <NotificationCard
              key={notification.id}
              notification={notification}
              alertName={alertNames?.[notification.alert_id]}
              reading={markRead.isPending && markRead.variables === notification.id}
              onRead={(id) => markRead.mutate(id)}
            />
          ))}
        </div>
      ) : (
        <div className="empty-state">
          Nothing new since you last looked. Your rules are still running.
        </div>
      )}
      {markRead.isError ? (
        <p className="notification-error">Could not mark that read. It is still listed.</p>
      ) : null}
    </Panel>
  );
}

/** Everything one rule has ever found, under that rule. */
export function AlertHistory({ alertId }: { alertId: number }) {
  const history = useQuery({
    queryKey: ["notifications", "alert", alertId],
    queryFn: () => api.alertNotifications(alertId),
  });

  if (history.isError) {
    return <p className="notification-meta">Could not load this rule&rsquo;s history.</p>;
  }
  if (history.isLoading) {
    return <p className="notification-meta">Loading&hellip;</p>;
  }
  const rows = ordered(history.data ?? []);
  if (!rows.length) {
    return <p className="notification-meta">This rule has not matched anything yet.</p>;
  }
  return (
    <div className="notification-list">
      {rows.map((notification) => (
        <NotificationCard key={notification.id} notification={notification} compact />
      ))}
    </div>
  );
}

/** How many findings are waiting, for the status line. */
export function useUnreadCount(userEmail?: string | null): number {
  const unread = useQuery({
    queryKey: ["notifications", "unread", userEmail],
    queryFn: () => api.unreadNotifications(userEmail as string),
    enabled: Boolean(userEmail),
  });
  return unread.data?.length ?? 0;
}
