/*  The billing system, on a screen.
 *
 *  docs/PRODUCT_DIRECTION.md section 2 settled it: "an operator
 *  toggling an entitlement after a transfer arrives is the correct
 *  billing system for the first year." The toggle shipped as
 *  `POST /api/v1/admin/clients/{id}/entitlements` and had no screen,
 *  so every payment received was a `curl`.
 *
 *  One thing drove the design. A grant does not add to the plan's
 *  bundle, it *replaces* it -- `allowance` ignores the bundle
 *  entirely once any active row exists. So granting
 *  `watchlist_items = 0` to a party on Basic silently takes them from
 *  ten to none, and the next thing they see is a refusal. Measured on
 *  30 November 2026 against a Basic account: plan 10, grant 0, limit
 *  0, no warning anywhere. Every grant here shows what the number is
 *  now and what it will become, and says so plainly when that is a
 *  reduction.
 *
 *  Rows are additive and never edited, which is why there is no
 *  delete: a mistake is corrected by granting again, and both rows
 *  stay on the record. That is the billing history.
 */

import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type ClientEntitlements, type SellableFeature } from "./api";
import { Panel, Pill } from "./ui";

const UNLIMITED = -1;

/** What the pricing ladder actually sells, so the common case is two
 *  clicks and not four fields. Section 6's table is the source. */
const SALES: { label: string; feature: string; quantity: number; period: string }[] = [
  { label: "+1 watched entity", feature: "watchlist_items", quantity: 1, period: "monthly" },
  { label: "+50 chat questions", feature: "chat_question", quantity: 50, period: "monthly" },
  { label: "+1 response draft", feature: "response_draft", quantity: 1, period: "monthly" },
  { label: "+1 press brief", feature: "press_brief", quantity: 1, period: "monthly" },
  { label: "Facebook Page add-on", feature: "facebook_pages", quantity: 1, period: "monthly" },
];

const PERIODS = ["monthly", "weekly", "daily", "once"];

function shown(value: number | null | undefined, unlimited?: boolean): string {
  if (unlimited) return "unlimited";
  if (value === null || value === undefined) return "—";
  return String(value);
}

export function AdminEntitlements({ clientId }: { clientId?: number }) {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<number | undefined>(clientId);
  const [feature, setFeature] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [period, setPeriod] = useState("monthly");
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");

  const clients = useQuery({ queryKey: ["clients"], queryFn: api.clients });
  const catalogue = useQuery({
    queryKey: ["sellable-features"],
    queryFn: api.sellableFeatures,
  });

  const features: SellableFeature[] = catalogue.data?.features ?? [];
  const byName = useMemo(() => {
    const index = new Map<string, SellableFeature>();
    for (const row of features) index.set(row.name, row);
    return index;
  }, [features]);

  /* Declared apart from the two above, and that is deliberate.
     tests/test_dashboard_query_gates.py reads the lines around every
     `queryKey` and flags a key that is gated in one file and not in
     another, because that is how one reader is served a result
     another reader's gate excluded. The `clients` key is shared and
     ungated here, in App and in AdminUsers; this query waits for a
     choice and must not be read as gating that one. */
  const held = useQuery<ClientEntitlements>({
    queryKey: ["entitlements", selected],
    queryFn: () => api.clientEntitlements(selected!),
    enabled: Boolean(selected),
  });

  const current = feature ? held.data?.features?.[feature] : undefined;
  const asked = Number(quantity);
  /* The sentence that stops the accident. A grant replaces the plan,
     so "10 from the plan" becoming "0" has to be on screen before the
     button is pressed, not discovered by the client. */
  const change = useMemo(() => {
    if (!feature || !current || Number.isNaN(asked)) return null;
    const before = current.unlimited ? Infinity : (current.limit ?? 0);
    const after = asked === UNLIMITED ? Infinity : asked;
    return {
      before: shown(current.limit, current.unlimited),
      after: asked === UNLIMITED ? "unlimited" : String(asked),
      source: current.source,
      reduces: after < before,
    };
  }, [feature, current, asked]);

  async function grant(event: React.FormEvent) {
    event.preventDefault();
    if (!selected || !feature || Number.isNaN(asked)) return;
    setStatus("Recording...");
    try {
      await api.grantEntitlement(selected, {
        feature, quantity: asked, period, note: note.trim() || undefined,
      });
      setStatus("Recorded");
      setNote("");
      queryClient.invalidateQueries({ queryKey: ["entitlements", selected] });
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not record it");
    }
  }

  function prefill(sale: (typeof SALES)[number]) {
    setFeature(sale.feature);
    setQuantity(String(sale.quantity));
    setPeriod(sale.period);
  }

  const rows = Object.entries(held.data?.features ?? {});

  return (
    <Panel
      eyebrow="Billing"
      title="What this client has bought"
      action={
        held.data ? <Pill>{held.data.plan}</Pill> : null
      }
    >
      <p className="muted">
        Payment arrives by bank transfer against an invoice, so this is the
        billing system. Grants are additive and never edited — a mistake is
        corrected by granting again, and both rows stay on the record.
      </p>

      <label className="admin-form">
        Client
        <select
          value={selected ?? ""}
          onChange={(event) =>
            setSelected(event.target.value ? Number(event.target.value) : undefined)
          }
        >
          <option value="">Choose a client</option>
          {(clients.data ?? []).map((row) => (
            <option value={row.id} key={row.id}>{row.name}</option>
          ))}
        </select>
      </label>

      {!selected ? null : (
        <>
          <div className="source-list">
            {rows.map(([name, row]) => (
              <article className="source-card" key={name}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill tone={row.source === "grant" ? "green" : undefined}>
                        {row.source === "grant" ? "bought" : "plan"}
                      </Pill>
                      <Pill>{row.kind}</Pill>
                    </div>
                    <strong>{row.label}</strong>
                    <p>
                      {row.kind === "switch"
                        ? (row.enabled ? "on" : "off")
                        : `${shown(row.used)} used of ${shown(row.limit, row.unlimited)}`}
                      {row.resets_at
                        ? ` · back on ${new Date(row.resets_at).toLocaleDateString()}`
                        : ""}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setFeature(name);
                      setQuantity(String(row.limit ?? 1));
                    }}
                  >
                    Change
                  </button>
                </div>
              </article>
            ))}
          </div>

          <form className="admin-form" onSubmit={grant}>
            <p className="eyebrow">Record a sale</p>
            <div className="sale-buttons">
              {SALES.map((sale) => (
                <button
                  className="text-button"
                  type="button"
                  key={sale.label}
                  onClick={() => prefill(sale)}
                >
                  {sale.label}
                </button>
              ))}
            </div>

            <div className="form-grid">
              <label>
                Feature
                <select
                  value={feature}
                  onChange={(event) => setFeature(event.target.value)}
                >
                  <option value="">Choose a feature</option>
                  {features.map((row) => (
                    <option value={row.name} key={row.name}>{row.label}</option>
                  ))}
                </select>
              </label>
              <label>
                Quantity
                <input
                  value={quantity}
                  onChange={(event) => setQuantity(event.target.value)}
                  inputMode="numeric"
                  placeholder="-1 unlimited, 0 denied"
                />
              </label>
            </div>
            <div className="form-grid">
              <label>
                Period
                <select
                  value={period}
                  onChange={(event) => setPeriod(event.target.value)}
                >
                  {PERIODS.map((value) => (
                    <option value={value} key={value}>{value}</option>
                  ))}
                </select>
              </label>
              <label>
                Note
                <input
                  value={note}
                  onChange={(event) => setNote(event.target.value)}
                  placeholder="Invoice number, who agreed it"
                />
              </label>
            </div>

            {feature && byName.get(feature) ? (
              <p className="muted">{byName.get(feature)!.meaning}</p>
            ) : null}

            {change ? (
              <p className={change.reduces ? "grant-warning" : "muted"}>
                {change.reduces ? "This takes it away: " : "After this: "}
                <strong>{byName.get(feature)?.label ?? feature}</strong>{" "}
                {change.before} ({change.source}) → {change.after}
                {change.reduces
                  ? ". A grant replaces the plan's allowance rather than adding"
                    + " to it, so a smaller number here is a smaller number for"
                    + " the client."
                  : "."}
              </p>
            ) : null}

            <button
              className="primary-button"
              type="submit"
              disabled={!feature || Number.isNaN(asked)}
            >
              Record it
            </button>
            {status ? <p className="muted">{status}</p> : null}
          </form>

          <p className="eyebrow">On the record</p>
          <div className="source-list">
            {(held.data?.grants ?? []).map((row) => (
              <article className="source-card" key={row.id}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill>{row.period}</Pill>
                      <Pill tone={row.quantity === 0 ? "coral" : "green"}>
                        {row.quantity === UNLIMITED ? "unlimited" : row.quantity}
                      </Pill>
                    </div>
                    <strong>{byName.get(row.feature)?.label ?? row.feature}</strong>
                    <p>
                      {new Date(row.created_at).toLocaleDateString()}
                      {row.granted_by ? ` · ${row.granted_by}` : ""}
                      {row.note ? ` · ${row.note}` : ""}
                    </p>
                  </div>
                </div>
              </article>
            ))}
          </div>
          {(held.data?.grants ?? []).length === 0 ? (
            <p className="muted">Nothing bought yet; the plan is all of it.</p>
          ) : null}
        </>
      )}
    </Panel>
  );
}
