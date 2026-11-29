/** Opening the door, and answering what comes through it.
 *
 *  docs/PRODUCT_DIRECTION.md section E. Two operator jobs that did not
 *  exist before 29 November 2026, because the operator *was* the
 *  onboarding: they created the client, created the user, and typed
 *  the watchlist. What is left for them is the part that needs
 *  judgement -- who gets an account, and which names belong in the
 *  registry.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { IssuedInvitation } from "./api";
import { Panel, Pill } from "./ui";

const PLANS = [
  ["", "Let the account type decide"],
  ["free", "Reader (free)"],
  ["basic", "Monitor"],
  ["pro", "Desk"],
  ["political_defense", "Defence"],
  ["campaign", "Campaign"],
  ["enterprise", "Enterprise"],
];

export function AdminOnboarding() {
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [organisation, setOrganisation] = useState("");
  const [plan, setPlan] = useState("");
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [issued, setIssued] = useState<IssuedInvitation | null>(null);

  const invitations = useQuery({
    queryKey: ["invitations"],
    queryFn: api.invitations,
  });
  const rows = invitations.data ?? [];
  const pending = rows.filter((row) => row.status === "pending");

  async function invite(event: React.FormEvent) {
    event.preventDefault();
    setStatus("Issuing...");
    setIssued(null);
    try {
      const result = await api.createInvitation({
        email: email.trim(),
        organisation_name: organisation.trim() || undefined,
        plan: plan || null,
        note: note.trim() || undefined,
      });
      setIssued(result);
      setStatus("");
      setEmail("");
      setOrganisation("");
      setNote("");
      queryClient.invalidateQueries({ queryKey: ["invitations"] });
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not issue");
    }
  }

  async function revoke(invitationId: number) {
    setStatus("Revoking...");
    try {
      await api.revokeInvitation(invitationId);
      setStatus("Revoked");
      queryClient.invalidateQueries({ queryKey: ["invitations"] });
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not revoke");
    }
  }

  return (
    <Panel
      eyebrow="Access"
      title="Invitations"
      action={<Pill tone={pending.length ? "gold" : "green"}>{pending.length} open</Pill>}
    >
      <form className="admin-form" onSubmit={invite}>
        <div className="form-grid">
          <label>
            Email
            <input
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="office@party.mk"
              required
            />
          </label>
          <label>
            Organisation
            <input
              value={organisation}
              onChange={(event) => setOrganisation(event.target.value)}
              placeholder="Shown on the sign-up screen"
            />
          </label>
        </div>
        <label>
          Plan sold
          <select value={plan} onChange={(event) => setPlan(event.target.value)}>
            {PLANS.map(([value, label]) => (
              <option value={value} key={value || "default"}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          Note
          <input
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Who asked, and when you spoke"
          />
        </label>
        <button className="primary-button" type="submit">Issue link</button>
        {status ? <p className="muted">{status}</p> : null}
      </form>

      {issued ? (
        <article className="source-card">
          <div className="source-main">
            <div>
              <div className="card-meta"><Pill tone="gold">send this once</Pill></div>
              <strong>{window.location.origin}{issued.accept_path}</strong>
              <p>
                Only a hash is stored, so this cannot be read back here
                later. A lost link is re-issued, not recovered.
              </p>
            </div>
          </div>
        </article>
      ) : null}

      <div className="source-list">
        {rows.map((row) => (
          <article className="source-card" key={row.id}>
            <div className="source-main">
              <div>
                <div className="card-meta">
                  <Pill tone={
                    row.status === "accepted" ? "green"
                      : row.status === "revoked" ? "coral" : "gold"
                  }>
                    {row.status}
                  </Pill>
                  <Pill>{row.plan ?? "plan by type"}</Pill>
                </div>
                <strong>{row.email}</strong>
                <p>
                  {row.organisation_name ? `${row.organisation_name} · ` : ""}
                  {row.status === "pending"
                    ? `open until ${row.expires_at.slice(0, 10)}`
                    : row.accepted_at
                      ? `accepted ${row.accepted_at.slice(0, 10)}`
                      : "closed"}
                </p>
              </div>
              {row.status === "pending" ? (
                <button type="button" onClick={() => revoke(row.id)}>Revoke</button>
              ) : null}
            </div>
          </article>
        ))}
      </div>
      {rows.length === 0 ? <p className="muted">No invitations yet.</p> : null}
    </Panel>
  );
}

export function AdminEntityRequests() {
  const queryClient = useQueryClient();
  const [entityIdFor, setEntityIdFor] = useState<Record<number, string>>({});
  const [status, setStatus] = useState("");

  const requests = useQuery({
    queryKey: ["entity-requests"],
    queryFn: () => api.entityRequests("pending"),
  });
  const rows = requests.data ?? [];

  async function decide(requestId: number, decision: "approved" | "declined") {
    setStatus("Saving...");
    try {
      const entityId = Number(entityIdFor[requestId] ?? "");
      await api.decideEntityRequest(requestId, {
        decision,
        entity_id: decision === "approved" && entityId ? entityId : undefined,
      });
      setStatus(decision === "approved" ? "Approved" : "Declined");
      queryClient.invalidateQueries({ queryKey: ["entity-requests"] });
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not save");
    }
  }

  return (
    <Panel
      eyebrow="Registry"
      title="Names clients asked for"
      action={<Pill tone={rows.length ? "gold" : "green"}>{rows.length} waiting</Pill>}
    >
      {/* Its own list, not a tier of the extraction queue: that one ranks
          by how many outlets carried a name, and a name a client typed
          has no mentions at all. */}
      <p className="muted">
        Approving points the request at a registry row. It does not create
        one — find or create the entity first, then paste its id.
      </p>
      <div className="source-list">
        {rows.map((row) => (
          <article className="source-card" key={row.id}>
            <div className="source-main">
              <div>
                <div className="card-meta">
                  <Pill>{row.entity_type}</Pill>
                  <Pill tone="gold">{row.client_name ?? `client ${row.client_id}`}</Pill>
                </div>
                <strong>{row.name}</strong>
                {row.note ? <p>{row.note}</p> : null}
              </div>
              <form
                className="admin-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  decide(row.id, "approved");
                }}
              >
                <label>
                  Registry entity id
                  <input
                    value={entityIdFor[row.id] ?? ""}
                    onChange={(event) =>
                      setEntityIdFor({ ...entityIdFor, [row.id]: event.target.value })
                    }
                    placeholder="e.g. 4812"
                  />
                </label>
                <button className="primary-button" type="submit">Approve</button>
                <button type="button" onClick={() => decide(row.id, "declined")}>
                  Decline
                </button>
              </form>
            </div>
          </article>
        ))}
      </div>
      {rows.length === 0 ? <p className="muted">Nothing waiting.</p> : null}
      {status ? <p className="muted">{status}</p> : null}
    </Panel>
  );
}
