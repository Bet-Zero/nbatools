import { useRef } from "react";
import { plural } from "../../lib/resultDisplay";
import useGameLogs, { type GameLogs } from "./useGameLogs";
import { logMetric, type SampleRow } from "./logs";
import { GameLog } from "./Games";
import { requestedColumns } from "./boardColumns";
import LogProgress from "./LogProgress";
import Icon from "./Icon";

type Props = { item: SampleRow; refresh: () => void };
export default function ExpandableLog({
  heading,
  backToChart,
  sourceLabel,
  item,
  source,
  refresh,
  trigger,
  hide,
}: Props & {
  heading?: string;
  backToChart?: () => void;
  sourceLabel?: string;
  source: GameLogs;
  hide?: () => void;
  trigger: () => HTMLButtonElement | null | undefined;
}) {
  const key = item.key ?? item.label;
  const log = source.logs[key];
  const games = log?.games ?? log?.partial;
  const progress = !log?.games &&
    (!games || log?.error || source.pending.includes(key)) && (
      <LogProgress source={source} item={item} refresh={refresh} />
    );
  return (
    <>
      {heading && (
        <div className="logOrigin">
          {heading}
          {backToChart && (
            <button onClick={backToChart}>
              <Icon name="back" size={14} /> Back to chart
            </button>
          )}
        </div>
      )}
      {games && (
        <GameLog
          sourceLabel={sourceLabel ?? heading ?? item.label}
          progress={progress}
          columns={source.columns}
          view={log?.view}
          onView={(v) => source.view(key, v)}
          games={games}
          continuation={source.continuation(item)}
          metric={logMetric(item.result)}
          result={item.result}
          hide={() => {
            source.expand(item, false);
            if (hide) hide();
            else trigger()?.focus({ preventScroll: true });
          }}
        />
      )}
      {!games && progress}
    </>
  );
}

export function ContextLog({ item, refresh }: Props) {
  const { result, row, label } = item;
  const button = useRef<HTMLButtonElement>(null);
  const source = useGameLogs(result);
  const open = !!source.logs[label]?.open;
  const [column] = requestedColumns(result);
  const record = result.request.calculation === "record";
  return (
    <div className="contextLog">
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        onClick={() => source.expand(item, !open)}
      >
        <span>
          <small>Comparison</small>
          {label}
        </span>
        <span>
          <b>
            {record
              ? row.sample.wins + "–" + row.sample.losses
              : column.show(row) + " " + column.title}
          </b>
          <small>{plural(row.sample.performances, "game")}</small>
        </span>
        <Icon name={open ? "up" : "down"} size={16} />
      </button>
      {source.logs[label] && (
        <div hidden={!open}>
          <ExpandableLog
            heading={label}
            item={item}
            source={source}
            refresh={refresh}
            trigger={() => button.current}
          />
        </div>
      )}
    </div>
  );
}
