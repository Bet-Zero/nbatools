import { useCoverage } from "../../hooks/coverage";
import type { SearchResult } from "../../api/study";
import Icon from "./Icon";
export default function CoverageNote({ result }: { result: SearchResult }) {
  return <CoverageWarning note={useCoverage(result)} />;
}
export function CoverageWarning({ note }: { note?: string }) {
  return note ? (
    <p role="status" className="coverageNote">
      <Icon name="info" size={15} />
      {note}
    </p>
  ) : null;
}
