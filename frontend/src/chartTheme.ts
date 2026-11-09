/** The chart half of the palette.
 *
 *  Recharts writes its colours into SVG presentation attributes, and
 *  a presentation attribute does not resolve `var(--x)`. So the
 *  values live here as literals and the stylesheet keeps the same
 *  ones under `--series-N`; test_chart_palette.py fails if the two
 *  drift apart.
 *
 *  Charts had their own six colours before this, including a violet
 *  that appeared nowhere else in the product, and a cool blue-grey
 *  gridline on a warm paper canvas.
 */

/** Categorical, in fixed order. A series keeps its colour when the
 *  chart is filtered or re-sorted: colour follows the entity, never
 *  its rank. Past six, fold the rest into one "other" series rather
 *  than inventing a seventh hue. */
export const SERIES = [
  "#17714f",
  "#c2703a",
  "#2c5876",
  "#8c8f45",
  "#a34a52",
  "#4e7e8c",
] as const;

/** Magnitude is one hue, not a rainbow: a bar chart of "how many"
 *  uses this for every bar and lets length do the comparing. */
export const SERIES_PRIMARY = SERIES[0];

/** A value shown for context behind the one being read -- the
 *  previous period, a target, a baseline. */
export const SERIES_MUTED = "#b9c6bd";

/** Chart chrome. Warm, to match the canvas, and recessive: the
 *  gridlines should be the last thing the eye finds. */
export const GRID = "#e2e1d9";
export const AXIS_LINE = "#c3c7bc";
export const AXIS_TEXT = "#7d837b";
export const TOOLTIP_BG = "#ffffff";
export const TOOLTIP_BORDER = "#dcded6";

/** Shared axis/tooltip props, so every chart in the product has the
 *  same furniture rather than each one re-deciding. */
export const axisProps = {
  stroke: AXIS_LINE,
  tick: { fill: AXIS_TEXT, fontSize: 12 },
  tickLine: false,
} as const;

export const tooltipProps = {
  contentStyle: {
    background: TOOLTIP_BG,
    border: `1px solid ${TOOLTIP_BORDER}`,
    borderRadius: 8,
    fontSize: 13,
    boxShadow: "0 2px 4px rgba(28,31,27,.05), 0 6px 16px rgba(28,31,27,.06)",
  },
  cursor: { fill: "rgba(28,31,27,0.04)" },
} as const;
