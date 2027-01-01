import type { ComponentProps } from "react";
import type { SearchResult } from "../../api/study";
import { besideCutoff } from "../../lib/studyGames";
import { FooterSeason } from "./cardText";

export default function AnswerCard({
  result,
  ...props
}: ComponentProps<"article"> & { result: SearchResult }) {
  return (
    <FooterSeason value={besideCutoff(result)}>
      <article {...props} />
    </FooterSeason>
  );
}
