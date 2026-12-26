import { useEffect, useState } from "react";
import { Button } from "../design-system";

// Use the server deadline. Navigation and background tabs must not restart
// the delay. Reaching zero enables the button without replaying any work.
function DelayedRetry({
  until,
  label,
  onClick,
}: {
  until: number;
  label: string;
  onClick: () => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  const remaining = Math.max(0, Math.ceil((until - now) / 1000));
  useEffect(() => {
    if (!remaining) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [remaining]);
  return (
    <Button
      type="button"
      variant="primary"
      size="sm"
      disabled={remaining > 0}
      onClick={onClick}
    >
      {remaining ? label + " in " + remaining + "s" : label}
    </Button>
  );
}
export default function RetryButton({
  until = 0,
  label = "Retry",
  onClick,
}: {
  until?: number;
  label?: string;
  onClick: () => void;
}) {
  return (
    <DelayedRetry key={until} until={until} label={label} onClick={onClick} />
  );
}
