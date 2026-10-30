/** Source configuration actions, as plain functions over the query cache.
 *
 *  Same reasoning as entityActions: editing a source is done from the
 *  config editor, the ingestion health panel and the source drilldown
 *  drawer, and what those three share is the request and the caches it
 *  invalidates, not a status string.
 *
 *  A source's settings feed almost every operational number on the
 *  platform -- which is why the list below is seven keys long and why it
 *  is written once rather than at each call site.
 */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { SourceUpdateInput } from "./api";

const SOURCE_KEYS = [
  "sources",
  "source-config-validation",
  "source-health",
  "source-reliability",
  "launch-checklist",
  "intelligence-qa",
  "ops-fix-queue",
];

function refresh(queryClient: QueryClient) {
  for (const key of SOURCE_KEYS) {
    queryClient.invalidateQueries({ queryKey: [key] });
  }
}

export async function updateSourceConfig(
  queryClient: QueryClient,
  sourceId: number,
  input: SourceUpdateInput,
): Promise<string> {
  try {
    await api.updateSource(sourceId, input);
    refresh(queryClient);
    return "Source updated.";
  } catch (error) {
    return error instanceof Error ? error.message : "Could not update source";
  }
}

export async function syncSourcesFromConfig(queryClient: QueryClient): Promise<string> {
  try {
    const result = await api.syncSourcesFromConfig();
    refresh(queryClient);
    return (
      `Source sync complete: ${result.created_count} created, `
      + `${result.updated_count} updated, ${result.unchanged_count} unchanged.`
    );
  } catch (error) {
    return error instanceof Error ? error.message : "Source sync failed";
  }
}
