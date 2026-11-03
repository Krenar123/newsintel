/** Acting on a client's watchlist risk: open a case, or start watching.
 *
 *  Both are offered from the war room and from the client workspace, and
 *  both only write a sentence for the operator to read, so they are
 *  plain functions and each caller keeps its own status line.
 *
 *  Opening a response pack is deliberately not here. It returns
 *  something the page puts in a drawer, so it stays a callback from the
 *  page that owns the drawer, the same way source drilldown does.
 */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { ClientDashboard } from "./api";

type WatchlistEntry = ClientDashboard["watchlist"][number];

function message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

/** A case file is the evidence trail that a response was considered, so
 *  it is built from the response pack rather than from the risk row:
 *  the summary, posture, legal flags and source articles all have to be
 *  the ones the operator was shown. */
export async function saveRiskItemAsIncident(
  queryClient: QueryClient,
  clientId: number,
  watchlistItemId: number,
): Promise<string> {
  try {
    const pack = await api.responsePack(clientId, watchlistItemId);
    await api.createIncident(clientId, {
      watchlist_item_id: pack.watchlist_item.id,
      title: pack.watchlist_item.label,
      severity: pack.severity,
      status: pack.severity === "critical" ? "legal_review" : "open",
      summary: pack.situation_summary,
      recommended_posture: pack.recommended_posture,
      legal_review_flags: pack.legal_review_flags,
      evidence_steps: pack.evidence_steps,
      draft_responses: pack.draft_responses,
      source_article_ids: pack.source_articles.map((article) => article.id),
    });
    queryClient.invalidateQueries({ queryKey: ["client-incidents", clientId] });
    return "Case saved with evidence trail.";
  } catch (error) {
    return message(error, "Could not save case");
  }
}

/** Takes the watchlist entry rather than its id, so the caller that
 *  already has the row does not make this one go looking for it. */
export async function createWatchlistAlert(
  queryClient: QueryClient,
  item: WatchlistEntry,
  userEmail: string,
  clientId?: number,
): Promise<string> {
  // Stamped with the account it is for, not only the person who
  // clicked. An operator setting these up from a client's workspace
  // owned them by email, so the client opened Alerts and found
  // nothing while being monitored.
  const owner = clientId !== undefined ? { client_id: clientId } : {};
  const criteria = item.entity_id
    ? { entity_id: item.entity_id, source: "watchlist", ...owner }
    : { keywords: [item.value || item.label], match_all: false, source: "watchlist", source_id: item.source_id, ...owner };
  try {
    await api.createAlert({
      name: `Watchlist: ${item.label}`,
      user_email: userEmail,
      alert_type: item.entity_id ? "entity" : "keyword",
      channel: "in_app",
      criteria,
      country_code: "mk",
      // A top-priority name is worth interrupting someone for sooner.
      cooldown_minutes: item.priority <= 2 ? 30 : 120,
    });
    queryClient.invalidateQueries({ queryKey: ["alerts"] });
    return `Alert created for ${item.label}.`;
  } catch (error) {
    return message(error, "Could not create alert");
  }
}
