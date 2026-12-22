# Working on NBA Tools

Start with the [release checkpoint](docs/development.md#release-decision)
for production work. The [engine review](docs/development.md#expansion-checkpoint)
records the accepted statistical foundation.

For work needing published records, follow [read-only access](docs/data.md#read-only-development)
after setup. Skip data downloads for code-only work.

Read the relevant guide linked from README.md. Keep the code that owns a behavior
and its focused tests together in the same change.

- Keep statistical requests
  structured and composable from the first implementation. Interpretation only
  translates intent. It must be testable without NBA data.
- Keep calculations independent of transport, language and display. Verify
  answers from original source rows or independently constructed examples.
  Preserve scope, missing values, uncertainty and data cutoffs.
- Keep data operations independent of search. Test in temporary roots. Never
  mark provisional or synthetic data as published, weaken validation, bypass
  a release check or silently drop a failed test.
- Use read-only credentials for runtime. Keep secrets and personal feedback
  out of source control and logs. Feedback storage stays off. Protect immutable
  generations, prior versions, retention limits and conditional writes.
- Keep ordinary development isolated. No production writes, pointer changes, deployment,
  merge to main, new costs, credentials, large backfills or changes to security
  settings without explicit owner authorization. Preserve other people’s work.
- Run the focused commands in docs/development.md and report any failures or
  unverified behavior. Update a guide when the corresponding behavior changes.
