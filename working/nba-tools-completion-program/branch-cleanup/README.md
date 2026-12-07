# Branch cleanup (alignment pass step 6)

B approved on 2026-12-07. [branches-to-delete-20261207.tsv](branches-to-delete-20261207.tsv)
lists 595 branches with the SHA each pointed at:

- 307 whose pull requests are all merged or closed. GitHub keeps each pull
  request's commits.
- 288 `r2-validation/*` branches with no pull request whose last commit is
  before 2026-11-30.

These are kept: `main`, the working branch, branches of the open pull requests
#462 and #726, the 81 validation branches from the last week, and 51 branches
that never had a pull request (outside the approved rule).

Agent sessions can't delete branches, so B runs
[delete_branches.sh](delete_branches.sh) once with `gh` logged in. It deletes a
branch only if it still points at the listed SHA.
