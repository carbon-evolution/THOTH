# Security policy

## Responsible use

THOTH reads public news, CERT advisories and company filings. It does not scan, probe or log in to anyone's systems.
Use it for defensive monitoring, research and education, respect each source's terms of use, and keep the polite
defaults (per-host delays, caching, back-off). THOTH stores only headlines, short snippets and links, never full
articles.

The dashboard has **no login of its own**. By default it listens on `127.0.0.1` only. If you run it on a server
(`make public`), put it behind authentication (a VPN, Caddy basic auth or an access proxy) first.

## Reporting a vulnerability

Please **do not** report security issues in public issues, discussions or pull requests.

Report them privately through GitHub: **[Report a vulnerability](https://github.com/carbon-evolution/THOTH/security/advisories/new)**
(Security → Advisories → *Report a vulnerability*). Include:

- a description of the issue and its impact,
- steps to reproduce (endpoint, request, configuration),
- the release or commit you tested.

What to expect:

- acknowledgement within **3 business days**,
- an initial assessment within **7 days**,
- a fix or mitigation plan, coordinated disclosure, and credit in the advisory if you want it.

Supported versions: the latest release and `main`.

## Threat model and assurance case

[docs/ASSURANCE.md](docs/ASSURANCE.md) lists the assets, actors, trust boundaries and entry points, the design
principles applied, how common weaknesses (OWASP Top 10 / CWE) are countered, with links to the code, and the known
gaps.

Conduct reports can use the same private channel (see [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)).

## Hardening already in place

- PostgreSQL and Redis sit on an internal Docker network with no host ports.
- The dashboard binds to `127.0.0.1`; nginx sends a strict Content-Security-Policy and the page loads nothing from
  third parties (no CDN, no analytics).
- API keys (`NVD_API_KEY`, `DART_API_KEY`) live only in `.env`, which git ignores, and are redacted from errors and logs.
- Containers run with memory limits; the API is read-only and cached.
- CI runs lint, unit tests and an end-to-end smoke test on every push.
