/*  What you watch, after the day you signed up.
 *
 *  Onboarding (section E) has the client pick what to follow, and
 *  the two routes behind it were opened to the client's own token on
 *  29 November so they could. Then the only form that calls them
 *  stayed in the staff console, so from the second day on a client
 *  wanting to add a name had to ask an operator to type it. The
 *  server was ready; the page was not.
 *
 *  Adding is capped by the plan. The refusal is a 402 carrying what
 *  is used and what the limit is, and `allowanceRefusal` turns that
 *  into a sentence -- the client should learn they are at their
 *  limit from the product, not from nothing happening.
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  ApiError, allowanceRefusal, api,
  type Entity, type WatchlistItem,
} from "./api";
import { useLanguage } from "./language";
import { Pill } from "./ui";

function problem(error: unknown, fallback: string): string {
  return allowanceRefusal(error)
    ?? (error instanceof ApiError && error.detail ? String(error.detail) : "")
    ?? fallback;
}

/** One thing being watched, with the way to stop. */
function WatchedRow({
  item,
  onRemove,
  removing,
  t,
}: {
  item: WatchlistItem;
  onRemove: (id: number) => void;
  removing: boolean;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  return (
    <li className="watched-row">
      <div>
        <strong>{item.label}</strong>
        {item.item_type !== "entity" ? <Pill>{item.item_type}</Pill> : null}
        {!item.alert_enabled ? <Pill>{t("watch.noAlerts")}</Pill> : null}
      </div>
      <button
        type="button"
        className="link-button"
        disabled={removing}
        onClick={() => onRemove(item.id)}
      >
        {removing ? t("watch.removing") : t("watch.remove")}
      </button>
    </li>
  );
}

export function WatchlistEditor({ clientId }: { clientId: number }) {
  const { t } = useLanguage();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Entity[]>([]);
  const [searching, setSearching] = useState(false);
  const [note, setNote] = useState("");
  const [requested, setRequested] = useState<string[]>([]);

  const watchlist = useQuery({
    queryKey: ["watchlist", clientId],
    queryFn: () => api.clientWatchlist(clientId),
    enabled: Boolean(clientId),
  });

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["watchlist", clientId] });
    // The dashboard counts and the status line are built from this.
    queryClient.invalidateQueries({ queryKey: ["client-dashboard", clientId] });
  };

  const add = useMutation({
    mutationFn: (entity: Entity) =>
      api.createWatchlistItem(clientId, {
        item_type: "entity",
        label: entity.name,
        value: entity.name,
        entity_id: entity.id,
        priority: 1,
      }),
    onSuccess: () => {
      setNote("");
      setQuery("");
      setResults([]);
      refresh();
    },
    onError: (error) => setNote(problem(error, t("watch.addFailed"))),
  });

  const remove = useMutation({
    mutationFn: (itemId: number) => api.deleteWatchlistItem(clientId, itemId),
    onSuccess: () => {
      setNote("");
      refresh();
    },
    onError: (error) => setNote(problem(error, t("watch.removeFailed"))),
  });

  async function search(event: React.FormEvent) {
    event.preventDefault();
    const term = query.trim();
    if (!term) return;
    setSearching(true);
    setNote("");
    try {
      const params = new URLSearchParams({ q: term, limit: "8" });
      setResults(await api.entities(params));
    } catch (error) {
      setNote(problem(error, t("watch.searchFailed")));
    } finally {
      setSearching(false);
    }
  }

  async function requestMissing() {
    const term = query.trim();
    if (!term) return;
    try {
      await api.requestEntity(clientId, { name: term });
      setRequested((current) => [...current, term]);
      setQuery("");
      setResults([]);
      setNote("");
    } catch (error) {
      setNote(problem(error, t("watch.requestFailed")));
    }
  }

  const items = watchlist.data ?? [];
  const watchedIds = new Set(items.map((item) => item.entity_id ?? -1));

  // Three states. A failed read rendering the empty state would tell
  // a client nothing is being watched, which is the one thing they
  // are paying for.
  if (watchlist.isError) {
    return <div className="empty-state">{t("watch.loadFailed")}</div>;
  }

  return (
    <div className="watchlist-editor">
      <p className="watch-intro">{t("watch.intro")}</p>

      {watchlist.isLoading ? (
        <div className="empty-state">{t("watch.loading")}</div>
      ) : items.length ? (
        <ul className="watched-list">
          {items.map((item) => (
            <WatchedRow
              key={item.id}
              item={item}
              t={t}
              removing={remove.isPending && remove.variables === item.id}
              onRemove={(id) => remove.mutate(id)}
            />
          ))}
        </ul>
      ) : (
        <div className="empty-state">{t("watch.none")}</div>
      )}

      <form className="watch-search" onSubmit={search}>
        <input
          type="search"
          value={query}
          placeholder={t("watch.searchPlaceholder")}
          aria-label={t("watch.searchPlaceholder")}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button type="submit" disabled={searching || !query.trim()}>
          {searching ? t("watch.searching") : t("watch.search")}
        </button>
      </form>

      {results.length ? (
        <ul className="watch-results">
          {results.map((entity) => (
            <li key={entity.id}>
              <span>{entity.name}</span>
              {watchedIds.has(entity.id) ? (
                <Pill tone="green">{t("watch.already")}</Pill>
              ) : (
                <button
                  type="button"
                  className="link-button"
                  disabled={add.isPending}
                  onClick={() => add.mutate(entity)}
                >
                  {t("watch.add")}
                </button>
              )}
            </li>
          ))}
        </ul>
      ) : null}

      {/* Nothing found is not the end of it: the registry is curated,
          so a name that is not in it is a name somebody has to add,
          and the client should be able to say so rather than
          concluding the product has never heard of their opponent. */}
      {query.trim() && !searching && results.length === 0 ? (
        <p className="watch-missing">
          {t("watch.notFound")}{" "}
          <button type="button" className="link-button" onClick={requestMissing}>
            {t("watch.request", { name: query.trim() })}
          </button>
        </p>
      ) : null}

      {requested.length ? (
        <p className="watch-requested">
          {t("watch.requested", { names: requested.join(", ") })}
        </p>
      ) : null}

      {note ? <p className="watch-note">{note}</p> : null}
    </div>
  );
}
