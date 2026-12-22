import { lazy, Suspense } from "react";

const AdminFeedbackPage = lazy(() => import("./AdminFeedbackPage.tsx"));

function InternalRouteFallback() {
  return (
    <main aria-busy="true" aria-live="polite">
      Loading...
    </main>
  );
}

export function AdminFeedbackRoute() {
  return (
    <Suspense fallback={<InternalRouteFallback />}>
      <AdminFeedbackPage />
    </Suspense>
  );
}
