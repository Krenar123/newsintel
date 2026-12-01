/** The pages the dashboard can show.
 *
 *  Its own module because both App and the operations hook need it, and a
 *  type shared between them cannot live in either without a cycle.
 */
export type View =
  | "overview"
  | "demo"
  | "admin"
  | "clients"
  | "articles"
  | "entities"
  | "sources"
  | "stories"
  | "trends"
  | "alerts"
  /** The client's own cases and briefs. They used to be two tabs
   *  inside a persona workspace; the workspaces went and the work
   *  they held needed somewhere to be. */
  | "cases"
  /** Who at this company opened the client's file. Section C of the
   *  direction document promises the client can read this without
   *  asking a person; the route existed and no page called it, which
   *  made the promise one the product could not keep. */
  | "access"
  /** The client's own watchlist, after onboarding. The two routes
   *  were opened to a client's token on 29 November so they could
   *  pick during sign-up; the only form that called them stayed in
   *  the staff console, so from the second day on they had to ask
   *  an operator. */
  | "watch";
