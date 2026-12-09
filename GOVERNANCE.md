# Governance

THOTH is a small open-source project with **one maintainer**. This page says plainly who decides what, how changes get
in, and what happens to the project if the maintainer is unavailable.

## People and roles

| Role | Who | Responsibilities |
|---|---|---|
| **Maintainer** | Arthur Lin ([`carbon-evolution`](https://github.com/carbon-evolution)) | Sets direction and the roadmap; triages issues; reviews and merges pull requests; cuts releases; handles private vulnerability and conduct reports ([SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)); manages repository settings, secrets and branch protection. |
| **Contributor** | Anyone who opens an issue or a pull request | Follows [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md); runs `make validate` and `make test` before opening a PR; explains what changed and why; responds to review. |

There are no other roles (no committers, no steering group) today.

## How decisions are made

- **Issues first.** A non-trivial change starts as an issue that says what's wrong, the evidence, and when it counts
  as done. Small fixes (typos, one source entry) can go straight to a pull request.
- **Pull requests into `main` only.** Nobody pushes to `main` directly, the maintainer included. The pull request
  links its issue (`Fixes #N`).
- **CI must pass.** Branch protection on `main` requires the `test` (lint + unit tests with coverage) and `e2e`
  (end-to-end smoke test) checks; the maintainer also waits for the `fuzz` job. CodeQL and OpenSSF Scorecard run
  on the repository too.
- **Signed commits.** Branch protection requires signed commits on `main`. Force pushes and branch deletion are
  blocked. Admin enforcement is off, so the maintainer could bypass these rules technically, but by policy doesn't.
- **The maintainer decides** when there is disagreement, and explains the decision in the issue or pull request.
  Contributors are welcome to argue the case there first.

## Becoming a maintainer

A regular contributor can be invited to become a maintainer once they have:

1. had several significant pull requests merged over at least three months,
2. reviewed other people's pull requests constructively,
3. shown they follow the project's rules (data etiquette, store headline + snippet + link only, no secrets in logs),
4. enabled two-factor authentication on GitHub and set up commit signing.

The maintainer makes the invitation in a public issue. A new maintainer gets write access to the repository and
access to private vulnerability reports.

## Access continuity

All control over the project sits in one place: the **`carbon-evolution` GitHub account**, which owns the repository,
its settings, its branch protection, the OpenSSF Best Practices entry and the private vulnerability reports. No other
account has admin access, and nobody else holds the keys used to sign commits.

**The bus factor is 1 today.** If the maintainer becomes unavailable, nobody else can merge pull requests, change
settings or answer private reports. The code itself stays safe: it is public, MIT-licensed, and anyone can fork it
and carry on from the last commit.

What would change this:

- a second maintainer, chosen as above, with admin access to the repository and two-factor authentication on;
- moving the repository into a GitHub organisation with at least two owners, so that losing one account doesn't lock
  the project;
- recording where the release and deployment instructions live (already in the [README](README.md) and
  [docs/REFERENCE.md](docs/REFERENCE.md)) so a successor needs no private knowledge.

Until then, OpenSSF Silver's "bus factor of 2" and "two or more maintainers" criteria remain unmet.

## Changing this document

Changes to this file go through a pull request like any other change.
