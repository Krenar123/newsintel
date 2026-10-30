/** Deciding which stored articles are fit to build intelligence on.
 *
 *  Scraping produces paywall stubs, navigation pages and truncated
 *  bodies. Excluding one takes it out of every downstream output -- the
 *  clusters, the risk scoring, the client packs -- which is why the
 *  three places that offer the decision (the admin audit, the admin
 *  cleanup panel and the war room's copy of it) must invalidate the same
 *  set and not three hand-written approximations of it.
 */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "./api";

/** Everything built on top of the article corpus. Excluding an article
 *  removes it from all of these, not just the audit it was flagged in. */
const QUALITY_KEYS = [
  "article-quality",
  "articles",
  "story-clusters",
  "story-spread",
  "political-risk",
  "launch-checklist",
  "intelligence-qa",
  "ops-fix-queue",
];

function refresh(queryClient: QueryClient) {
  for (const key of QUALITY_KEYS) {
    queryClient.invalidateQueries({ queryKey: [key] });
  }
}

function message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

export async function reviewArticleQuality(
  queryClient: QueryClient,
  articleId: number,
  status: "approved" | "needs_review" | "excluded",
): Promise<string> {
  try {
    await api.updateArticleQuality(articleId, {
      quality_status: status,
      quality_notes: status === "excluded"
        ? "Excluded from intelligence from admin article quality audit."
        : status === "approved"
          ? "Approved from admin article quality audit."
          : "Marked for manual review from admin article quality audit.",
    });
    refresh(queryClient);
    return status === "excluded"
      ? "Article excluded from intelligence outputs."
      : status === "approved"
        ? "Article approved."
        : "Article marked for review.";
  } catch (error) {
    return message(error, "Article quality review failed");
  }
}

export async function bulkExcludeQualityArticles(
  queryClient: QueryClient,
): Promise<string> {
  try {
    const result = await api.bulkExcludeQualityArticles();
    refresh(queryClient);
    return `Excluded ${result.excluded} flagged articles from intelligence outputs.`;
  } catch (error) {
    return message(error, "Bulk article exclusion failed");
  }
}
