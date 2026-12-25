# Security policy

ArthaSaar is a free, static, non-advisory Indian market education site. It has no login, no
database, no server-side user data, no analytics and no broker connection. That makes the attack
surface small, but the repo and the published site are still checked and hardened.

## Supported versions

Only the current `main` branch (and what is deployed from it to
<https://arthasaar.vercel.app/> and <https://devrajai.github.io/ArthaSaar/>) is supported.
There are no maintained release branches.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting:

**<https://github.com/devrajai/ArthaSaar/security/advisories/new>**

If that form is unavailable, open a short issue asking for a private channel and do **not**
include exploit details, personal data or a working proof-of-concept in the public issue.

Helpful reports include the affected URL or file, the steps to reproduce, what an attacker could
do, and any screenshot or log that does not contain personal data. This is a volunteer project
with no bug bounty; reports are handled on a best-effort basis, normally within a few days.

## Rules for good-faith research

- Test only against the published site and your own browser profile / local copy.
- Do not access, modify or delete other people's data, accounts or devices.
- No denial-of-service, spam, social engineering, phishing or automated high-volume scanning.
- Do not test GitHub, Vercel or any third-party host outside their own security policies.
- Give a reasonable time to fix the issue before publishing details.

Good-faith research that follows these rules will not be treated as hostile. If a report is out
of scope, say so politely and stop there.

## Out of scope

- Findings that need a compromised device, browser extension or account.
- Missing headers on GitHub Pages that GitHub does not allow projects to set (the site ships a
  CSP `<meta>` policy for that host and a CSP HTTP header on Vercel).
- Reports about third-party sites linked from ArthaSaar.
- Automated scanner output without a concrete impact (for example, a generic "best practice"
  header that has no effect here).

## What is already in place

- **No third-party scripts, fonts or page requests.** Everything is served from the same origin;
  the only external anchor links are to official sites and the repo.
- **Content Security Policy.** A strict `Content-Security-Policy` `<meta>` policy in
  `docs/index.html` and the same policy as an HTTP header in `vercel.json`, plus HSTS,
  `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options` and `Permissions-Policy`.
- **No hidden personal data.** Tools such as the trade journal and paper desk use browser
  `localStorage` only; nothing is uploaded and there are no cookies or analytics.
- **No secrets in the site.** `docs/` is public static output and can never be used for
  credentials; workflow secrets are stored only in GitHub Actions.
- **Repo hygiene.** GitHub Actions are pinned to full commit SHAs, workflow tokens are
  read-only unless a job really writes data, CodeQL analyses the JavaScript and Python, and
  Dependabot checks Actions and Python dependencies weekly.
- **Security gate.** `scripts/check_site_security.py` runs in `tests.yml` and fails the build if
  CSP parity, external-link hardening, action pinning, secret-like strings or the security files
  regress.
- **GitHub repo settings (free plan).** Secret scanning with push protection, Dependabot alerts
  and automated security updates, private vulnerability reporting, read-only default workflow
  tokens, and branch protection on `main` that blocks force pushes and branch deletion while
  still letting the scheduled data bots commit normally.

## Cyber fraud

ArthaSaar will never call, message or email you, never ask for an OTP, UPI PIN, password or
screen-sharing, and never place a broker order or accept money. If someone claims to represent
this site and asks for any of those, it is fraud. In India, report financial cyber fraud on the
**1930** helpline and at <https://cybercrime.gov.in/> as soon as possible; see the site's
**Fraud & safety** page (Help group in the menu) for the full checklist and official reporting
links.
