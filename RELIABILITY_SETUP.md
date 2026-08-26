# Reliability setup

The Vercel dashboard and the local Bluesky scheduler must use the same Redis
database. This prevents a source selected in one runtime from being selected in
the other.

## Required environment variables

Configure these in Vercel and in the local `.env` file:

```text
KV_REST_API_URL=https://YOUR_DATABASE.upstash.io
KV_REST_API_TOKEN=YOUR_TOKEN
```

The scheduler now stops safely when these variables are missing. Copy the same
values already used by the Vercel project into the local `.env`; do not commit
the real values.

Also configure a strong dashboard token in Vercel:

```text
ADMIN_TOKEN=use-a-long-random-value
```

Visit the production dashboard and sign in with that token. Draft pages,
preview generation, and practitioner notes are protected by the same session.

## Scheduling

`bsky_scheduler.py` is the only automatic schedule. The GitHub Actions workflow
is manual-only to prevent two independent schedulers from publishing at once.
If the manual workflow is used, add the same KV variables as GitHub Actions
repository secrets first.

## Verification

Run the test suite after changing generation, state, or posting code:

```text
python -m unittest discover -s tests -v
```
