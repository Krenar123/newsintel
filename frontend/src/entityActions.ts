/** Entity review actions, as plain functions over the query cache.
 *
 *  These were methods on the App component, which is what tied the entity
 *  review panel to App: approving an entity is done from four places, and
 *  all four wrote to one status string that only one panel displayed. The
 *  shared thing was never the state -- it was the request and the list of
 *  caches it invalidates.
 *
 *  So each function here takes the query client, does the work, and returns
 *  the sentence to show. A caller that displays a status keeps its own; a
 *  caller that just hides a row ignores the return value and lets the row
 *  disappear when the list refetches.
 *
 *  Getting the invalidation lists wrong is how stale numbers appear on
 *  pages nobody was looking at, so there are two named sets rather than a
 *  hand-written list per function.
 */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "./api";

/** Changing one entity: the review queue, the lexicon, and anything that
 *  counts entities. */
const ENTITY_KEYS = [
  "entity-review",
  "entity-lexicon-coverage",
  "entities",
  "trends",
];

/** A bulk change also moves the quality scores and the operator queues
 *  that are derived from them. */
const ENTITY_QUALITY_KEYS = [
  ...ENTITY_KEYS,
  "entity-quality-report",
  "intelligence-qa",
  "ops-fix-queue",
  "political-risk",
];

function refresh(queryClient: QueryClient, keys: string[]) {
  for (const key of keys) {
    queryClient.invalidateQueries({ queryKey: [key] });
  }
}

function message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

export async function reviewEntity(
  queryClient: QueryClient,
  entityId: number,
  status: string,
  entityType?: string,
): Promise<string> {
  try {
    await api.updateEntity(entityId, {
      status,
      entity_type: entityType,
      review_notes:
        status === "hidden"
          ? "Hidden from admin review queue"
          : "Reviewed in dashboard",
    });
    refresh(queryClient, ENTITY_KEYS);
    return "Saved";
  } catch (error) {
    return message(error, "Review failed");
  }
}

export async function mergeEntity(
  queryClient: QueryClient,
  entityId: number,
  targetEntityId: number,
): Promise<string> {
  try {
    await api.mergeEntity(entityId, targetEntityId);
    refresh(queryClient, ENTITY_KEYS);
    return "Merged";
  } catch (error) {
    return message(error, "Merge failed");
  }
}

export async function bulkHideNoiseEntities(
  queryClient: QueryClient,
): Promise<string> {
  try {
    const result = await api.bulkHideNoiseEntities();
    refresh(queryClient, ENTITY_QUALITY_KEYS);
    return `Auto-hidden ${result.hidden} noisy entities after checking ${result.checked}.`;
  } catch (error) {
    return message(error, "Bulk cleanup failed");
  }
}

export async function mergeLexiconAliases(
  queryClient: QueryClient,
): Promise<string> {
  try {
    const result = await api.mergeLexiconAliases();
    refresh(queryClient, ENTITY_QUALITY_KEYS);
    return `Merged ${result.merged} alias entities from ${result.checked_aliases} curated aliases.`;
  } catch (error) {
    return message(error, "Alias merge failed");
  }
}

export async function addEntityToLexicon(
  queryClient: QueryClient,
  entityId: number,
): Promise<string> {
  try {
    const result = await api.addEntityToLexicon(entityId);
    refresh(queryClient, ENTITY_QUALITY_KEYS);
    return result.status === "already_exists"
      ? `${result.name} is already in the curated lexicon.`
      : `${result.name} added to the curated lexicon. Backup created before writing.`;
  } catch (error) {
    return message(error, "Could not add entity to lexicon");
  }
}
