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
  | "alerts";
