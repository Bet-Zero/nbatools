import { useCoverage } from "../../hooks/coverage";
import type { SearchResult } from "../../api/study";
import Icon from "./Icon";
export default function CoverageNote({ result }: { result: SearchResult }) {
  const note = useCoverage(result);
  return note ? (
    <p role="status" className="coverageNote">
      <Icon name="info" size={15} />
      {note}
    </p>
  ) : null;
}
