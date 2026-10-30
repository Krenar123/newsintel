/** Attack review: a person deciding whether the machine was right to call
 *  something an attack.
 *
 *  Detection is automatic and generous, which is the correct trade for a
 *  defence product -- missing a real attack costs the client more than
 *  showing them one extra story. The cost of that trade is paid here: a
 *  rejected detection stops appearing in the client's dashboard and daily
 *  brief, so this queue is the only thing standing between a false
 *  positive and a client being told they are under attack when they are
 *  not.
 *
 *  Nothing outside this panel reads the queue or confirms a detection, so
 *  the query, the status line and the action all live here rather than in
 *  App or a shared actions module.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CircleDot, ShieldCheck, Trash2 } from "lucide-react";

import { api } from "./api";
import type { AttackReviewQueue } from "./api";
import { Metric, Panel, Pill } from "./ui";

export function AdminAttackReview() {
  const queryClient = useQueryClient();
  const [attackReviewStatus, setAttackReviewStatus] = useState("");

  const attackReviewQueue = useQuery<AttackReviewQueue>({
    queryKey: ["attack-review-queue"],
    queryFn: () => api.attackReviewQueue(),
  });
  const attackReviewData = attackReviewQueue.data;

  async function reviewAttackDetection(
    watchlistItemId: number,
    articleId: number,
    status: "confirmed" | "rejected",
  ) {
    setAttackReviewStatus(status === "confirmed" ? "Confirming detection..." : "Removing false positive...");
    try {
      await api.reviewAttack(watchlistItemId, articleId, {
        status,
        notes: status === "confirmed"
          ? "Confirmed in the admin attack-quality queue."
          : "Rejected in the admin attack-quality queue; excluded from client attack views.",
      });
      setAttackReviewStatus(status === "confirmed" ? "Attack relation confirmed." : "False positive removed from client views.");
      // A decision here changes what the client is shown, not just this
      // queue, so the two client-facing reads have to go with it.
      queryClient.invalidateQueries({ queryKey: ["attack-review-queue"] });
      queryClient.invalidateQueries({ queryKey: ["client-dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["client-daily-brief"] });
    } catch (error) {
      setAttackReviewStatus(error instanceof Error ? error.message : "Could not save attack review");
    }
  }

  return (
    <Panel
      eyebrow="Intelligence Quality"
      title="Attack Review Queue"
      className="span-2"
      action={<Pill tone={(attackReviewData?.summary.unreviewed ?? 0) ? "gold" : "green"}>
        {attackReviewData?.summary.unreviewed ?? 0} unreviewed
      </Pill>}
    >
      {attackReviewData ? (
        <div className="stack">
          <div className="metric-grid compact-metrics">
            <Metric label="Detected" value={attackReviewData.summary.total} caption="target relations" icon={Bell} />
            <Metric label="Unreviewed" value={attackReviewData.summary.unreviewed} caption="needs decision" icon={CircleDot} />
            <Metric label="Confirmed" value={attackReviewData.summary.confirmed} caption="human checked" icon={ShieldCheck} />
            <Metric label="Rejected" value={attackReviewData.summary.rejected} caption="hidden from clients" icon={Trash2} />
          </div>
          <div className="attack-review-list">
            {attackReviewData.candidates.slice(0, 12).map((item) => (
              <article className="attack-review-card" key={`${item.watchlist_item_id}-${item.article_id}`}>
                <div className="attack-review-main">
                  <div className="card-meta">
                    <Pill tone={item.review_status === "confirmed" ? "green" : item.review_status === "rejected" ? "coral" : "gold"}>
                      {item.review_status}
                    </Pill>
                    <Pill>{Math.round(item.confidence * 100)}% confidence</Pill>
                    <Pill>{item.client_name}</Pill>
                    <Pill>{item.source_name}</Pill>
                  </div>
                  <strong>{item.attacker || "Unknown attacker"} → {item.target || item.watchlist_label}</strong>
                  <p>{item.allegation || "No exact allegation was extracted."}</p>
                  <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
                </div>
                <div className="attack-review-actions">
                  <button className="text-button" type="button" onClick={() => reviewAttackDetection(item.watchlist_item_id, item.article_id, "confirmed")}>
                    Confirm
                  </button>
                  <button className="text-button danger-action" type="button" onClick={() => reviewAttackDetection(item.watchlist_item_id, item.article_id, "rejected")}>
                    Not an attack
                  </button>
                </div>
              </article>
            ))}
            {!attackReviewData.candidates.length ? <div className="empty-state">No target-specific attack detections need review.</div> : null}
          </div>
          {attackReviewStatus ? <p className="muted" role="status">{attackReviewStatus}</p> : null}
        </div>
      ) : (
        <div className="empty-state">Attack review candidates are loading.</div>
      )}
    </Panel>
  );
}
