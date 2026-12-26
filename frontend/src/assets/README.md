# Search artwork

Search needs no artwork to run. Leave `VITE_ARTWORK` unset to disable the
collection. Keep source files, catalogues and generated objects outside Git
and deployment inputs. Never use the statistics bucket or its credentials.

## Local operation

Use the locked dev environment (Pillow is a dev dependency). Keep a private
JSON array beside the approved PNG or WebP files. For example, an unapproved
candidate starts with all permissions off.

```json
[{"player":2544,"team":1610612747,"club":"LAL","season":"2025-26",
  "source":"portrait.png","rights":"pending","acquire":false,
  "display":false,"export":false,"approved":null}]
```

Omit player for a mark. Omit team and club only for a verified neutral
portrait. Use `*` only for explicitly timeless art. Separate every uniform,
club era and season that needs different treatment. A player ID or roster
doesn't establish which uniform is pictured. Use sRGB transparent rasters.
Rasterize approved vector marks offline. Never serve provider SVG or HTML.

Record the source and permission evidence in a private ledger referenced
by `rights`. Confirm permission for acquisition, storage, conversions,
delivery to the intended audience, required credit and separately for
downloaded graphics. Don't enable artwork requiring unsupported attribution.
No ScoutZero or NBA CDN rights are assumed. Only after approval, enable
`acquire` and `display`, and independently grant `export` if covered.
For a season-scoped player, `nba-latest` selects the fixed NBA PNG endpoint.
No other remote URL is supported. Verify identity, uniform and rights for the
exact bytes before pinning the reported SHA-256 in `approved`. A changed
digest produces a review report and leaves the old version intact. Explicit
`display:false` withdraws an installed entry and `export:false` disables
sharing even on a filtered run. Omission leaves the record alone.

From the repository root, using a private catalogue and a read-only
player_game_stats CSV from the selected generation, run

```sh
.venv/bin/python -m tools.artwork --inventory --games "$games"
.venv/bin/python -m tools.artwork "$catalog" --missing
.venv/bin/python -m tools.artwork "$catalog" --player 2544 --days 0 --apply
.venv/bin/python -m tools.artwork.serve
# In another terminal, open the app at http://localhost:5173
VITE_ARTWORK=http://127.0.0.1:5190 npm --prefix frontend run dev
```

Default storage is local `../.artwork/nbatools`. Use the same `--local PATH` on
both commands to move it. Dry runs fetch approved sources but never write.
Inventory only lists metadata and checks sizes. Repeat `--player` or `--team`
for selected updates. `--days 0` forces a check. Exit 1 includes failures
or changed candidates. A valid subset can succeed independently.

## Season resolution

Keep one entry for each verified source. The browser indexes actual source
seasons and resolves the requested sample at read time. Never duplicate a
file or fabricate a season entry to fill inventory gaps. The importer's
inventory measures source coverage. For display coverage, use
`resolveArt` on the teams in the requested season's verified game rows.

- Pass the player's NBA ID, one observed club (or its NBA team ID) and the
  season of the result. All supplied identifiers must agree. Evaluate
  comparisons and team stints independently. Do not infer a uniform from
  a player's name, opponent, current roster or only available photo.
- Prefer an exact-season portrait for that club, then an exact neutral
  portrait. Otherwise use the nearest eligible same-team season, preferring
  the earlier season on a tie. Explicit timeless and UI fallbacks come last.
  Only thumbnails may substitute a team mark for a missing player photo.
- `lib/artworkEras.ts` limits reuse by NBA ID, club code and season. Review
  its inclusive windows with the actual source art before extending them.
  A minor uniform or sponsor difference can be acceptable. Check primary
  logos separately from uniforms. A shared franchise ID never authorizes
  reuse across a relocation or rebrand. Unreviewed seasons stay exact-only.
- `data-art-season` identifies the source collection. `data-art-match` is
  `exact`, `representative` or `timeless`. Even an exact collection match
  makes no claim about the game or the day the photograph was taken.
  Reuse is display-only within the original authorized audience. Share
  requires a separate export grant and excludes representative artwork.

## After separate live authorization

Use a new private Standard bucket `nbatools-artwork`. Keep public URLs off.
Allow CORS GET only for exact app and approved preview origins. Set
`ARTWORK_ACCOUNT_ID` and bucket-scoped `ARTWORK_READ_ACCESS_KEY_ID` and
`ARTWORK_READ_SECRET_ACCESS_KEY` on the server. Use the corresponding
`ARTWORK_WRITE_*` pair only on the trusted operator machine. Never put
secrets in Vite. `--r2` switches CLI storage. Only `--r2 --apply` writes
there. Keep a single writer. Images use immutable SHA-256 keys and the
conditional v1 manifest replacement is last. One previous record is retained
per identity. To roll back, reapprove its original bytes. Inventory reports
unreferenced objects for manual review. No command deletes them.

The first enabled build uses `VITE_ARTWORK=1`. Vercel GET `/api/artwork`
uses the site's existing access protection and caches a signed index per
warm instance for five minutes. Browsers refresh every 15 minutes while
subscribed. Only card and thumbnail variants get one-hour signed R2 GETs.
These are transferable bearer URLs. Anyone with app access can save displayed
pixels. CORS and export controls aren't DRM. Withdrawals cannot recall
existing files or immediately expire links. Protected previews must stay
protected. On a public site require public display rights before enabling.
No image proxy, Worker, new domain or per-image Vercel request is required.

After scheduling is approved, run daily inventory and missing-only batches
separately from publication. Review new stints and failed entries. Rotate
through stale entries monthly, with targeted checks after trades, media day
and rebrands. Freeze historical sources with `acquire:false`. Review deferred
entries explicitly. Defaults are 40 entries and three workers, capped at
100 and four, with up to three source attempts. Stop at 128 MB added per
batch, 1 GB total or 12,000 objects. Check shared R2 usage before writes.
These application caps cannot prevent account-wide overages.

## Integration and proof

Keep `Art` and `HeroArt`, existing classes and adaptive styling. Pass
`rowArt(row, request)` for results or a verified single club and season.
Mixed-club samples never select a team uniform or mark. Use the
same ordered identities in `Grid.art` when preparing Share. Test with
`.venv/bin/python -m pytest tests/artwork` and `npm --prefix frontend test`.
With Playwright and Chromium available, run
`uv run --locked --extra dev --with playwright python -m tests.artwork.browser outputs/art-proof`.
The loopback test generates synthetic fixtures and checks actual PNG downloads.
