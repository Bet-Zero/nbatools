# Optional Search imagery

Search works with no images installed. It keeps team colors, text and
player names. It does not contact a photo service or read illustration files
from the design handoff. The CDN helpers for earlier screens identify URLs
only. They do not grant the right to redistribute a photograph or team mark.

Only place approved local artwork here. The permission must cover shipping
with the app, in-app display and users sharing downloaded answer graphics.
Check credit requirements before inclusion. Keep records of the source and
terms. There are no player or club images in this change.

| File under this directory | Used for |
| --- | --- |
| `players/<player ID>-<team abbreviation>.webp` | Transparent cutout for a single club in the selected sample |
| `players/<player ID>.webp` | Neutral portrait suitable for all clubs and seasons |
| `players/thumbs/<same name>.webp` | Small optional leaderboard thumbnail |
| `teams/<team abbreviation>.webp` | Mark and faded background using the abbreviation in the actual sample |

Use numeric player IDs and uppercase abbreviations. PNG also works. Crop
portraits to the shoulders, centered along the bottom, and use a square
transparent canvas for team marks. Avoid using a current uniform for a
historical stint. Omit files with uncertain coverage.

Rebuild after adding files. Vite emits separate cacheable assets and a
lazy URL index. Only requested images load. Test a single-club and a
multi-club sample, leaderboard **Team logos** and **Headshots**, and
**Share** in dark and light themes. Confirm missing or failed images leave
the identity legible. Answer exports embed only decoded, local, indexed
images without requesting them a second time.
