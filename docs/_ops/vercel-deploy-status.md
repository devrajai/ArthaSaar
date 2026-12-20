# Vercel deploy status and what now guards it

Last updated: 2026-12-20

## What happened

`vercel.json` was created in commit `965089a` on 19 December at 07:06 with:

```json
"buildCommand": null,
"installCommand": null
```

Those fields take a string, or the key must be absent. `null` is neither. Every deployment after that
commit exited before the build started, produced **no log line at all**, and left
`arthasaar.vercel.app` serving the previous morning's build. Vercel reported
`BUILD_CONTAINER_EXITED_WITH_ERROR` and nothing else.

The file did not exist before that commit. Vercel's zero-config had been doing the right thing on its
own for months.

It took four days and three wrong diagnoses - the free-tier quota, the repository size, then the Node
version - each of which cost a deployment to test.

## What now prevents a repeat

| Guard | File | What it catches |
|---|---|---|
| Config gate | `scripts/check_vercel_config.py` | `null` in any string field, unknown keys, a missing output directory |
| Build stamp | `scripts/stamp_build.py` | Writes `<!-- build: <commit> -->` into `index.html` so the live build can be named |
| Smoke test | `scripts/smoke_test_site.py` | Homepage, `sw.js`, a data file, and the build stamp |
| Deploy record | `scripts/record_deploy.py` | Writes `docs/_ops/last-good-deploy.json` when the site really changed |
| Daily alarm | `.github/workflows/site-freshness.yml` | Runs the smoke test against both URLs every morning |

The config gate runs in the pipeline, so a `vercel.json` that would break the deploy now breaks the
commit instead. Run against the file from `965089a` it reports both nulls.

## Still needed, and only you can do it

**The Vercel token in this repository sees zero projects.**

```
token belongs to: devrajresume-8214
projects visible to this token: 0
```

The project lives under the team **"Dev's websites"**, and the token is personal-scoped, so the API
cannot see it. That is why every check in the deploy workflow had to infer the result from the live
page rather than ask Vercel directly.

**Fix:** Vercel > Account Settings > Tokens > Create Token, with the team scope. Save it as the `vercel`
secret. Then `scripts/check_vercel_state.py` can report the project's paused state and the state of
each deployment, instead of guessing.

## Working URL meanwhile

`https://devrajai.github.io/ArthaSaar` serves the current commit. GitHub Pages has deployed every
commit successfully throughout, including the ones Vercel rejected.
