/** Facebook page monitoring, for an administrator.
 *
 *  Public pages only, and the product treats them as one more source
 *  rather than a different kind of truth: a post is stored, attributed and
 *  cited the same way an article is. The panels here add a page, show
 *  whether the token and the last fetch are healthy, and list what is
 *  being watched.
 *
 *  The page list is also read by the watchlist form on a client workspace,
 *  which is why it is fetched by key here rather than moved: React Query
 *  hands both readers the same cached list.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { Activity, Globe2, Newspaper } from "lucide-react";

import { api } from "./api";
import type {
  Article,
  FacebookFetchResult,
  FacebookPageMonitorInput,
  FacebookStatus,
} from "./api";
import { ArticleCard, FacebookPageCard } from "./cards";
import { Metric, Panel, Pill, dateLabel } from "./ui";

/** The drawer this panel can open belongs to the page around it, so the
 *  handler comes in rather than the selection state moving here. */
export function AdminFacebookPages({
  onInspectArticle,
}: {
  onInspectArticle: (article: Article) => void;
}) {
  const queryClient = useQueryClient();
  const [facebookForm, setFacebookForm] = useState<FacebookPageMonitorInput>({
    name: "",
    url: "",
    page_handle: "",
    page_id: "",
    country_code: "mk",
    language: "mk",
    monitor_type: "political_figure",
    source_type: "social_media",
    political_leaning: "unknown",
    ownership: "official page",
    reliability_score: 0.65,
    is_active: true,
    notes: "",
  });
  const [facebookSaveStatus, setFacebookSaveStatus] = useState("");
  const [facebookFetchStatus, setFacebookFetchStatus] = useState("");
  const [lastFacebookFetch, setLastFacebookFetch] = useState<FacebookFetchResult | undefined>();

  const facebookPages = useQuery({
    queryKey: ["facebook-pages"],
    queryFn: api.facebookPages,
  });
  const facebookStatus = useQuery<FacebookStatus>({
    queryKey: ["facebook-status"],
    queryFn: api.facebookStatus,
  });
  const facebookPageData = facebookPages.data ?? [];
  const facebookOps = facebookStatus.data;

  async function saveFacebookPage(event: React.FormEvent) {
    event.preventDefault();
    setFacebookSaveStatus("Saving...");
    try {
      await api.createFacebookPage(facebookForm);
      setFacebookSaveStatus("Saved");
      setFacebookForm({
        ...facebookForm,
        name: "",
        url: "",
        page_handle: "",
        page_id: "",
        notes: "",
      });
      queryClient.invalidateQueries({ queryKey: ["facebook-pages"] });
      queryClient.invalidateQueries({ queryKey: ["sources"] });
    } catch (error) {
      setFacebookSaveStatus(error instanceof Error ? error.message : "Save failed");
    }
  }

  async function fetchFacebookNow() {
    setFacebookFetchStatus("Fetching Facebook pages...");
    try {
      const result = await api.fetchFacebook();
      setLastFacebookFetch(result);
      setFacebookFetchStatus("Facebook fetch finished");
      queryClient.invalidateQueries({ queryKey: ["facebook-status"] });
      queryClient.invalidateQueries({ queryKey: ["articles"] });
      queryClient.invalidateQueries({ queryKey: ["sources"] });
      queryClient.invalidateQueries({ queryKey: ["narratives"] });
    } catch (error) {
      setFacebookFetchStatus(error instanceof Error ? error.message : "Facebook fetch failed");
    }
  }

  return (
    <>
              <Panel
                eyebrow="Operations"
                title="Facebook Ingestion"
                action={<Pill tone={facebookOps?.token_configured ? "green" : "coral"}>{facebookOps?.token_configured ? "token ready" : "no token"}</Pill>}
              >
                <div className="metric-grid compact-metrics">
                  <Metric label="Pages" value={facebookOps?.configured_pages ?? "-"} caption="configured" icon={Globe2} />
                  <Metric label="Active" value={facebookOps?.active_pages ?? "-"} caption="monitored" icon={Activity} />
                  <Metric label="Posts" value={facebookOps?.recent_facebook_posts_7d ?? "-"} caption="last 7 days" icon={Newspaper} />
                </div>
                <div className="drawer-section">
                  <div className="card-meta">
                    <Pill>API {facebookOps?.api_version || "-"}</Pill>
                    <Pill tone={facebookOps?.never_fetched_pages ? "gold" : "green"}>
                      {facebookOps?.never_fetched_pages ?? 0} never fetched
                    </Pill>
                  </div>
                  {facebookOps?.latest_post ? (
                    <ArticleCard article={facebookOps.latest_post} onInspect={onInspectArticle} />
                  ) : (
                    <div className="empty-state">No Facebook posts stored yet.</div>
                  )}
                  <button className="primary-button" type="button" onClick={fetchFacebookNow}>
                    Fetch Facebook Now
                  </button>
                  {facebookFetchStatus ? <p className="muted">{facebookFetchStatus}</p> : null}
                  {lastFacebookFetch ? (
                    <div className="card-meta">
                      <Pill tone="gold">{lastFacebookFetch.raw_posts} raw</Pill>
                      <Pill tone="green">{lastFacebookFetch.ingestion.new} new</Pill>
                      <Pill>{lastFacebookFetch.ingestion.duplicate} duplicates</Pill>
                      <Pill>{lastFacebookFetch.processing.processed} processed</Pill>
                    </div>
                  ) : null}
                </div>
              </Panel>

              <Panel eyebrow="Facebook / Meta" title="Add Public Page Monitor">
                <form className="admin-form" onSubmit={saveFacebookPage}>
                  <label>
                    Display name
                    <input
                      value={facebookForm.name}
                      onChange={(event) => setFacebookForm({ ...facebookForm, name: event.target.value })}
                      placeholder="Politician, media page, journalist"
                      required
                    />
                  </label>
                  <label>
                    Facebook URL
                    <input
                      value={facebookForm.url}
                      onChange={(event) => setFacebookForm({ ...facebookForm, url: event.target.value })}
                      placeholder="https://www.facebook.com/page"
                      required
                    />
                  </label>
                  <div className="form-grid">
                    <label>
                      Page handle
                      <input
                        value={facebookForm.page_handle}
                        onChange={(event) => setFacebookForm({ ...facebookForm, page_handle: event.target.value })}
                        placeholder="optional"
                      />
                    </label>
                    <label>
                      Page ID
                      <input
                        value={facebookForm.page_id}
                        onChange={(event) => setFacebookForm({ ...facebookForm, page_id: event.target.value })}
                        placeholder="optional"
                      />
                    </label>
                  </div>
                  <div className="form-grid">
                    <label>
                      Type
                      <select
                        value={facebookForm.monitor_type}
                        onChange={(event) => setFacebookForm({ ...facebookForm, monitor_type: event.target.value })}
                      >
                        <option value="political_figure">Political figure</option>
                        <option value="political_party">Political party</option>
                        <option value="journalist">Journalist</option>
                        <option value="media">Media</option>
                        <option value="government">Government</option>
                        <option value="institution">Institution</option>
                        <option value="activist">Activist</option>
                      </select>
                    </label>
                    <label>
                      Language
                      <select
                        value={facebookForm.language}
                        onChange={(event) => setFacebookForm({ ...facebookForm, language: event.target.value })}
                      >
                        <option value="mk">Macedonian</option>
                        <option value="sq">Albanian</option>
                        <option value="en">English</option>
                      </select>
                    </label>
                  </div>
                  <div className="form-grid">
                    <label>
                      Political leaning
                      <select
                        value={facebookForm.political_leaning}
                        onChange={(event) => setFacebookForm({ ...facebookForm, political_leaning: event.target.value })}
                      >
                        <option value="unknown">Unknown</option>
                        <option value="government">Government</option>
                        <option value="opposition">Opposition</option>
                        <option value="left">Left</option>
                        <option value="center">Center</option>
                        <option value="right">Right</option>
                      </select>
                    </label>
                    <label>
                      Reliability
                      <input
                        type="number"
                        min="0"
                        max="1"
                        step="0.05"
                        value={facebookForm.reliability_score}
                        onChange={(event) => setFacebookForm({ ...facebookForm, reliability_score: Number(event.target.value) })}
                      />
                    </label>
                  </div>
                  <label>
                    Ownership / notes
                    <input
                      value={facebookForm.ownership || ""}
                      onChange={(event) => setFacebookForm({ ...facebookForm, ownership: event.target.value })}
                      placeholder="official page, public page, party page"
                    />
                  </label>
                  <button className="primary-button" type="submit">Add Facebook Page</button>
                  {facebookSaveStatus ? <p className="muted">{facebookSaveStatus}</p> : null}
                </form>
              </Panel>

              <Panel
                eyebrow="Sources"
                title="Facebook Watchlist"
                action={<Pill tone="gold">{facebookPageData.length} pages</Pill>}
              >
                <div className="source-list">
                  {facebookPageData.length ? (
                    facebookPageData.map((page) => <FacebookPageCard page={page} key={page.id} />)
                  ) : (
                    <div className="empty-state">No Facebook Pages configured yet.</div>
                  )}
                </div>
              </Panel>
    </>
  );
}
