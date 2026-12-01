/*  Who opened your file.
 *
 *  Section C keeps `client_data_access` so that "a political account
 *  asking who at your company opened my file should not have to ask
 *  a person". `GET /clients/{id}/access-log` has served it since,
 *  and no page called it, so the answer stayed inside the database
 *  and the promise was one the product could not keep.
 *
 *  Measured on the demo account before this was written: **676
 *  recorded reads, all 676 the client's own** -- four per page load
 *  across five routes. Rendering the record as it comes would be a
 *  page of the client watching themselves, with the one read that
 *  matters somewhere in the middle, and past the 500-row cap not
 *  returned at all. So the page asks for `scope=others` and reports
 *  the client's own total as a single line.
 *
 *  The routes are stored as templates, which is right for the record
 *  and wrong to show: "/api/v1/clients/{client_id}/briefs/daily" is
 *  not what somebody opened, it is how we fetched it.
 */

import { useQuery } from "@tanstack/react-query";

import { api, type ClientAccessEntry } from "./api";
import { useLanguage } from "./language";
import { Pill, dateLabel } from "./ui";

/** The stored route template, as a thing a person opened. */
export function readWhat(
  route: string,
  t: (key: string, vars?: Record<string, string | number>) => string,
): string {
  const tail = route.replace("/api/v1/clients/{client_id}", "");
  if (tail.startsWith("/chat")) return t("access.route.chat");
  if (tail.startsWith("/briefs")) return t("access.route.brief");
  if (tail.startsWith("/incidents")) return t("access.route.incidents");
  if (tail.startsWith("/saved-briefings")) return t("access.route.briefings");
  if (tail.startsWith("/watchlist")) return t("access.route.watchlist");
  if (tail.startsWith("/access-log")) return t("access.route.accessLog");
  if (tail.startsWith("/dashboard") || tail === "") {
    return t("access.route.dashboard");
  }
  // Anything unrecognised is still shown as a read, because a read
  // nobody has words for is still a read the client is entitled to.
  return t("access.route.other");
}

function AccessRow({
  entry,
  t,
}: {
  entry: ClientAccessEntry;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  const refused = entry.status_code === 403;
  return (
    <li className="access-row">
      <div className="access-who">
        <strong>{entry.actor_name ?? t("access.unknownActor")}</strong>
        {refused ? <Pill tone="coral">{t("access.refused")}</Pill> : null}
        {entry.actor_role !== "client" ? <Pill>{entry.actor_role}</Pill> : null}
      </div>
      <p className="access-what">
        {readWhat(entry.route, t)} &middot; {dateLabel(entry.at)}
      </p>
    </li>
  );
}

export function AccessRecord({ clientId }: { clientId: number }) {
  const { t } = useLanguage();
  const record = useQuery({
    queryKey: ["access-log", clientId],
    queryFn: () => api.clientAccessLog(clientId),
    enabled: Boolean(clientId),
  });

  // Three states. An error rendering as "nobody has opened your
  // account" would be the most reassuring possible way to be wrong.
  if (record.isError) {
    return <div className="empty-state">{t("access.failed")}</div>;
  }

  const entries = record.data?.entries ?? [];
  const others = record.data?.others_total ?? 0;
  const own = record.data?.own_total ?? 0;

  return (
    <div className="access-record">
      {/* No panel heading. The page is already called "Who opened
          your file" in the bar above; a box repeating it under
          itself is the furniture the interface rule was written
          against. */}
      <div className="access-head">
        <p className="access-intro">{t("access.intro")}</p>
        {others ? (
          <Pill tone="coral">{t("access.others", { count: others })}</Pill>
        ) : null}
      </div>
      {record.isLoading ? (
        <div className="empty-state">{t("access.loading")}</div>
      ) : entries.length ? (
        <ul className="access-list">
          {entries.map((entry, index) => (
            <AccessRow key={`${entry.at}-${index}`} entry={entry} t={t} />
          ))}
        </ul>
      ) : (
        <div className="empty-state">{t("access.none")}</div>
      )}
      {own ? <p className="access-own">{t("access.you", { count: own })}</p> : null}
      <p className="access-note">{t("access.note")}</p>
    </div>
  );
}
