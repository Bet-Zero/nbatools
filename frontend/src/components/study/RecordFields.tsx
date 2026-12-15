import { useState } from "react";
import { periods, type Identities } from "../../api/search";
import type { GameStage, Period, ShotScope } from "../../api/study";
import {
  changeRecord,
  isAction,
  isCollection,
  isLinked,
  recordTypes,
  shotZones,
} from "../../lib/records";
import { identify } from "../builder/inputs";
import IdentityInput from "../builder/IdentityInput";
import { Check, PickOne } from "./Editors";
import styles from "./Study.module.css";

function ShotFields({ s, names, change }: Props) {
  const [passers, setPassers] = useState<string>();
  const shots = s.shots;
  const patch = (values: ShotScope) =>
    change({ shots: { ...shots, ...values } });
  return (
    <>
      <div className={styles.fields}>
        <PickOne<NonNullable<ShotScope["zone"]>>
          label="Shot selection"
          value={shots?.zone ?? "all"}
          items={shotZones}
          change={(zone) => patch({ zone })}
        />
        <PickOne<Period | "">
          label="Shot period"
          value={shots?.period}
          items={periods}
          empty="All periods, including OT"
          change={(period) => patch({ period: period || undefined })}
        />
        <IdentityInput
          label="Credited passer"
          names={names?.players}
          text={passers ?? shots?.assisted_by?.join(", ") ?? ""}
          setText={(text) => {
            setPassers(text);
            patch({ assisted_by: identify(text, names?.players) ?? undefined });
          }}
        />
      </div>
      <Check
        text="Clutch shots only"
        on={shots?.clutch}
        change={(clutch) => patch({ clutch })}
      />
      <p>
        {isLinked(s)
          ? "Only made shots have a credited passer. Attempts and shooting percentages are unavailable for this split."
          : "Points come from field goals only. Select a passer or group by credited passer to see assisted makes."}
      </p>
    </>
  );
}
type Props = {
  s: GameStage;
  names?: Identities | null;
  change: (patch: Partial<GameStage>) => void;
};

export default function RecordFields(props: Props) {
  const { s, change } = props;
  return (
    <div className={styles.stack}>
      <div className={styles.fields}>
        <PickOne<keyof typeof recordTypes>
          label="Record type"
          value={s.period ?? s.basis ?? "game"}
          items={recordTypes}
          change={(type) => change(changeRecord(s, type))}
        />
      </div>
      {s.period && (
        <>
          <p>
            Count games with participation in the selected period. Outcome and
            role describe the full game. Use period margin or period result for
            the selected score. Halves exclude overtime. All overtime periods in
            one game count together.
          </p>
          {isCollection(s.period) && (
            <p>
              Keep period in each group and minimum. Rank within period for a
              separate leaderboard in each.
            </p>
          )}
          <p>
            Checked boxes cover the 2024–25 and 2025–26 regular seasons and the
            2025–26 playoffs. The 2024–25 playoff files repeat full-game values.
          </p>
        </>
      )}
      {s.basis === "shots" && <ShotFields {...props} />}
      {(s.basis === "clutch" || s.shots?.clutch) && (
        <p>
          Last five minutes of the fourth quarter or overtime, within five
          points immediately before the action.
        </p>
      )}
      {isAction(s) && (
        <p>
          Only games with matching actions count. Enter game IDs below. The
          rebuilt sample covers three 2025–26 regular-season games, 0022500003,
          0022500622 and 0022500726.
        </p>
      )}
    </div>
  );
}
