import { historicalTeam } from "../../lib/studyTeams";
import { excludedNote } from "../../api/notes";
import { dateSpan, shortDate } from "../../lib/displayDates";
import { plural } from "../../lib/resultDisplay";
import type { Facts } from "./answer";
import { displayNote } from "./answerNotes";
import { scopeParts } from "./answerScope";
import { clubName } from "./gameScope";
import { boxCount } from "./linePhrase";
import { performanceLabel } from "./performance";
import { gameEnding } from "./rankEvent";
import type { SingleFinding } from "./SingleAnswer";

// A high or low is one performance selected from N games, not a
// season line. The value can survive a missing example. A date or tied
// count must come from the verified mark, never the first page of games.
export function personalMark(a: Facts) {
  const {
    source: r,
    subject,
    rows: [x],
    measures: [c],
  } = a;
  if (
    "view" in r ||
    a.purpose !== "game" ||
    r.drill != null ||
    !a.whole ||
    !a.uniqueDrills ||
    !a.generation ||
    a.rows.length !== 1 ||
    !x.id ||
    a.ids.length !== 1 ||
    a.ids[0] !== x.id ||
    a.by.join() !== subject ||
    x.groups[subject] !== x.id ||
    !x.certain ||
    !x.games ||
    !("sample" in x.row) ||
    x.row.sample.games !== x.games ||
    !c?.extreme ||
    a.measures.length !== 1 ||
    a.period === "quarters" ||
    a.period === "halves"
  )
    return;
  const mark = x.performance,
    val = x.values[c.key];
  if (val?.raw == null || val.uncertain || val.missing) return;
  const n = a.coverage.excluded;
  const heading = "Single-game " + c.extreme;
  const span =
    subject === "team" &&
    mark?.matches === 1 &&
    historicalTeam(x.id, r.request, r.sample_clubs);
  const basis = [
    plural(x.games, a.complete ? "game" : "verified game"),
    span && span !== x.name && span,
  ]
    .filter(Boolean)
    .join(" · ");
  const explanation = performanceLabel(x);
  const scope = scopeParts(a).join(" · ");
  const partial = !a.complete
    ? n
      ? plural(n, "unresolved record") + " excluded."
      : "Coverage is incomplete."
    : undefined;
  const notices = a.notices
    .filter((t) => !partial || !n || !excludedNote(r, t, n))
    .map((t) => displayNote(t, r));
  const box = boxCount(c.metric, val.raw),
    one = mark?.matches === 1;
  const who =
    subject === "team" ? clubName(x.name).replace(/^the /, "The ") : x.name;
  const line: SingleFinding = {
    x,
    heading,
    readings: [{ value: val.text, unit: c.label }],
    basis,
    lead: one && box ? who + box.verb : "The " + c.extreme + " was ",
    figure: box?.figure ?? val.text + " " + c.label,
    end: one
      ? gameEnding(
          shortDate(mark.game_date),
          mark.opponent_team_abbr,
          mark.wl,
          a.period,
        ) + "."
      : " across " + basis + ".",
    basisInSentence: !one,
    context: one ? (explanation ?? "") : "",
    dates: x.dates && dateSpan(...x.dates),
    conditions: [!one && mark && explanation, scope]
      .filter(Boolean)
      .join(" · "),
    partial,
    notices,
  };
  const caption = [x.name, heading + " · " + c.label, scope]
    .filter(Boolean)
    .join(" · ");
  const standalone = [
    x.name,
    heading,
    val.text + " " + c.label,
    basis,
    explanation,
    scope,
    partial,
    ...notices,
  ]
    .filter(Boolean)
    .join(" · ");
  return { line, caption, standalone, story: undefined };
}
