# Query feedback

The public site has no feedback button, and storing feedback is switched off in
every deployed environment. The code stays in place, tested and closed by
default, in case the owner turns it on later. Turning it on is an owner decision.

If it is turned on, these rules apply:

- Only feedback a person deliberately submits is stored. Questions are never
  logged automatically; the public endpoint rejects automatic diagnostics.
- Before submitting, the dialog tells the person what is kept, that it is
  redacted, and that it is deleted after at most 90 days.
- A record keeps the redacted question, the chosen category, an optional
  redacted note, and a compact summary of the result. It never keeps full
  result rows, account data, IP addresses, device fingerprints or session
  replays.
- Email addresses, phone numbers, IP addresses, long numbers, credentials and
  sensitive URL parameters are redacted on the server before anything is
  stored.

`make query-feedback-export` exports stored records for review. The older
review and privacy runbooks are in Git history.
