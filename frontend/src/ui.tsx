/** Shared building blocks: the two wrappers every panel is made of, the one
 *  date format, and the draft-language helpers.
 *
 *  These lived in App.tsx, which meant clientWorkspaces.tsx could only reach
 *  Panel and Pill by having them passed down as props. They are imports now.
 */
import type { ComponentType, ReactNode } from "react";

import type { ResponseDraft } from "./api";

export function dateLabel(value?: string | null) {
  if (!value) return "No date";
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

/** A labelled break in a long page.
 *
 *  The admin console was eighteen panels in one flat grid: a scroll
 *  with no map, where an operator could not tell whether the thing
 *  they wanted was above or below them. The headings group the page
 *  by what somebody is doing -- the work, then whether coverage is
 *  arriving, then whether it is any good, then the platform. */
export function sectionId(title: string): string {
  return `section-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
}

export function SectionHeading({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="section-heading span-2" id={sectionId(title)}>
      <h2>{title}</h2>
      {detail ? <p>{detail}</p> : null}
    </div>
  );
}

/** Jump between the sections of a very long page.
 *
 *  The admin console runs to some eighteen thousand pixels. Headings
 *  tell a reader where they are; they do not help them get anywhere,
 *  and scrolling twenty screens to reach the backups panel is not a
 *  thing anyone should have to do twice. */
export function SectionNav({ sections }: { sections: string[] }) {
  return (
    <nav className="section-nav span-2" aria-label="Sections on this page">
      {sections.map((title) => (
        <a href={`#${sectionId(title)}`} key={title}>{title}</a>
      ))}
    </nav>
  );
}

export function Pill({ children, tone = "default" }: { children: ReactNode; tone?: string }) {
  return <span className={`pill ${tone}`}>{children}</span>;
}

/** An API enum, written the way a sentence would write it.
 *
 *  Values like `needs_review` and `caution` arrive lowercase and
 *  snake_cased. The stylesheet used to fix that with
 *  `text-transform: capitalize` on the slot they land in -- but the
 *  same slot also carries generated sentences, so a strategy line came
 *  out as "Vardar Communications Should Frame The Update Around
 *  Hristijan Mickoski". Capitalising the first letter instead leaves
 *  anything longer than a token exactly as written. */
export function termLabel(value?: string | null): string {
  const text = (value ?? "").replace(/_/g, " ").trim();
  if (!text) return "";
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** What an operator should do about what they are looking at.
 *
 *  Every endpoint that judges something -- source health, search
 *  quality, legal freshness, the live pipeline -- returns the same
 *  `recommendations` field, and the interface rendered it two ways.
 *  Four panels made each sentence an amber pill, sitting in the same
 *  row as the buttons, so advice looked like something to click. Six
 *  rendered a run of grey paragraphs with nothing marking where one
 *  recommendation ended and the next began. Same data, two grammars,
 *  and a reader had to work out which one they were in. */
export function Recommendations({
  items,
  label = "What to do",
}: {
  items: string[];
  label?: string;
}) {
  if (!items.length) return null;
  return (
    <div className="advice">
      <p className="eyebrow">{label}</p>
      <ul>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

/** How much trouble an item is in, in one colour.
 *
 *  Critical gets the only filled pill in the product so it cannot be
 *  confused with anything else; high is tinted but still red; below
 *  that is amber, and a quiet item is green. Four call sites each
 *  spelled a version of this out, and they had drifted -- the same
 *  "critical" was filled on one card and tinted on another. */
export function severityTone(severity?: string | null): string {
  if (severity === "critical") return "danger";
  if (severity === "high") return "coral";
  if (severity === "medium" || severity === "low") return "gold";
  return "green";
}

/** How confirmed a claim is, in one colour.
 *
 *  Green means two outlets looked at this separately. A burst --
 *  several outlets publishing inside the independence gap -- is one
 *  story reaching several desks, so it reads as caution, not as
 *  support. Both places that draw this pill used to spell the rule
 *  out inline and neither knew about bursts. */
export function claimStatusTone(status: string): string {
  if (status === "source_supported") return "green";
  if (status === "single_source" || status === "same_moment") return "gold";
  return "coral";
}

export function Panel({
  eyebrow,
  title,
  children,
  action,
  className = "",
}: {
  eyebrow?: string;
  title: string;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-header">
        <div>
          {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
          <h3>{title}</h3>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Metric({
  label,
  value,
  caption,
  icon: Icon,
  accent = false,
  previous,
}: {
  label: string;
  value: number | string;
  caption: string;
  icon: ComponentType<{ size?: number }>;
  accent?: boolean;
  /** The same figure one window earlier. A count on its own leaves
   *  the reader to work out whether it is a lot; the comparison is
   *  the part that carries meaning. */
  previous?: number | null;
}) {
  const delta =
    typeof value === "number" && typeof previous === "number"
      ? value - previous
      : null;

  return (
    <article className={`metric ${accent ? "accent" : ""}`}>
      <div className="metric-top">
        <p>{label}</p>
        <Icon size={20} />
      </div>
      <strong>{value}</strong>
      {delta !== null ? (
        <span className="metric-delta">
          {/* Reported, not judged. More coverage is not good news or
              bad news -- that is what the severity signals are for,
              and colour in this product is spent on those. */}
          <em>{delta > 0 ? `+${delta}` : delta < 0 ? `${delta}` : "no change"}</em>
          {` vs ${previous} before`}
        </span>
      ) : (
        <span>{caption}</span>
      )}
    </article>
  );
}

export function readinessTone(status: "pass" | "warn" | "stop") {
  if (status === "pass") return "green";
  if (status === "warn") return "gold";
  return "coral";
}

export const DRAFT_LANGUAGES = [
  { code: "en", label: "English" },
  { code: "mk", label: "Macedonian" },
  { code: "sq", label: "Albanian" },
] as const;

export type DraftLanguage = (typeof DRAFT_LANGUAGES)[number]["code"];

export function draftLanguageLabel(code: string) {
  return DRAFT_LANGUAGES.find((item) => item.code === code)?.label || "English";
}

/** The language the draft is actually written in, which may not be the one asked for. */

export function draftShownLanguage(draft: ResponseDraft, language: DraftLanguage): string {
  if (language === "mk" && draft.mk_text?.trim()) return "mk";
  if (language === "sq" && draft.sq_text?.trim()) return "sq";
  return draft.language || "en";
}

export function draftBody(draft: ResponseDraft, language: DraftLanguage) {
  if (language === "mk" && draft.mk_text?.trim()) return draft.mk_text;
  if (language === "sq" && draft.sq_text?.trim()) return draft.sq_text;
  return draft.text || draft.mk_text || draft.sq_text || "";
}

export function draftTone(status?: string) {
  if (status === "approved" || status === "public_ready") return "green";
  if (status === "legal_review" || status === "hold") return "coral";
  return "gold";
}

export function contractTone(decision?: string) {
  if (decision === "ready") return "green";
  if (decision === "hold") return "coral";
  return "gold";
}
