import type { Answer } from "./explore/answer";
import { useState, type ReactNode, type ComponentProps } from "react";
import type { Game } from "../api/search";
import type { SearchResult } from "../api/study";
import { countData, isComplete } from "../lib/collection";
import { useCollection } from "./explore/collection";
import { Button } from "../design-system";
import Share from "./explore/Share";
import type { planStudy } from "./explore/presentation";
import { evidence } from "./explore/evidence";
import PageActions from "./PageActions";

type Props = { result: SearchResult; graphic?: ReactNode; english?: string };

export function FullSelection({
  result: data,
  collection,
  originalPage,
  graphic,
  english,
  close,
  selfContainedCard,
  playerName,
  studyPlan,
  answer,
  rankedGames,
  logs,
}: Props & {
  close: () => void;
  collection: ReturnType<typeof useCollection>;
  originalPage: SearchResult;
  selfContainedCard?: boolean;
  playerName?: string;
  answer?: Answer;
  studyPlan?: ReturnType<typeof planStudy>;
  rankedGames?: Game[];
  logs?: ComponentProps<typeof Share>["logs"];
}) {
  const selection = evidence(data, playerName, studyPlan, rankedGames, answer);
  const share = (
    <Share
      {...selection}
      facts={answer ?? studyPlan?.answer}
      shooting={
        answer || studyPlan
          ? ((answer ?? studyPlan?.answer)?.shooting ?? null)
          : undefined
      }
      logs={logs}
      selfContainedCard={selfContainedCard}
      english={english}
      collection={isComplete(data) ? undefined : collection}
      result={originalPage}
      data={data}
      close={close}
    />
  );
  return graphic ? (
    <div className="explore">
      <article className="answerCard research">
        <div className="hero">
          <h4>{selection.label}</h4>
          <h2>{graphic}</h2>
        </div>
        {data.complete === false && (
          <p>Partial coverage. Check the ranges and exclusions.</p>
        )}
        {share}
      </article>
    </div>
  ) : (
    share
  );
}

function PageSelection({
  result,
  ...props
}: Props & {
  originalPage: SearchResult;
  close: () => void;
}) {
  const collection = useCollection(result, 0);
  return (
    <FullSelection
      {...props}
      collection={collection}
      result={collection.data}
    />
  );
}

export default function ResultActions({
  result,
  graphic,
  collected,
}: Props & { collected?: SearchResult }) {
  const [opened, open] = useState<SearchResult>();
  return (
    <>
      {countData(result).total > 0 && (
        <Button
          size="sm"
          onClick={() => open(result === opened ? undefined : result)}
          aria-expanded={opened === result}
        >
          Share answer
        </Button>
      )}
      {opened === result ? (
        <PageSelection
          result={collected ?? result}
          originalPage={result}
          graphic={graphic}
          close={() => open(undefined)}
        />
      ) : (
        <PageActions result={result} />
      )}
    </>
  );
}
