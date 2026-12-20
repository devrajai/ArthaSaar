# Vercel deploy status

Last updated: 2026-12-20

## What is true right now

- **Domain `arthasaar.vercel.app` IS attached to this project.** Confirmed from the project's
  Production Deployment panel, which shows the domain under Domains with Status: Ready.
- **The last successful production deploy is `a5a13b4`, 19 December 2026 06:24 UTC.** It is one day
  old and still serving.
- **Every commit after `a5a13b4` has failed to build.** Thirty failure emails on 20 December alone,
  no success.
- The failure is not a refused deploy and not the free-tier quota. Vercel accepts the job and the
  build fails.

## The build log, as far as it is visible

```
17:40:51  Running build in Washington, D.C.
17:40:51  Build machine configuration: 2 cores, 8GB Memory
17:40:51  Cloning github.com/devrajai/ArthaSaar (Branch: main)
17:40:51  Previous build caches not available
17:41:23  Cloning completed: 32.254s
          <-- the error is below this line, and has not been read yet
```

The Clone step is marked failed with a duration of 1m 8s, so it fails about 36 seconds AFTER the
clone completes. That rules out the repository size: 779 MB cloned in 32 seconds without trouble.

## Ruled out, with the reason

- **Node version.** The project was on 26.x, which Vercel does not build. Changed to 22.x and pinned
  in package.json. Builds still fail, so Node was not the cause - though 26.x was wrong and would
  have failed on its own.
- **Repository size.** Cloning completed in 32 seconds on a 2-core, 8 GB machine.
- **Free-tier deployment quota.** 27 commits in 24 hours, against a limit of 100. The quota message
  never appeared in any log.
- **Domain pointing elsewhere.** It does not; the domain is on this project.

## What is needed to go further

The Deploy Logs panel shows five lines and stops. The lines below `Cloning completed: 32.254s` carry
the actual error. Without them the remaining candidates are guesses:

1. The 86 MB `data/nse/delivery_adjusted.parquet`, which is the only file over 50 MB.
2. Something in the 300-file commit `965089a` (67 MB of shards removed, 303 JSON files gzipped).
3. A Vercel-side failure that has nothing to do with this repository.

Guessing between those three means changing the repository to test a theory, and this repository
runs a 229-step pipeline that must not be broken to test one.

## Working URL meanwhile

`https://devrajai.github.io/ArthaSaar` serves the current commit. GitHub Pages has deployed every
commit successfully throughout, including the ones Vercel rejected.
