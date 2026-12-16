# ADR-0016: Docs site with MkDocs on GitHub Pages

- Status: Accepted
- Date: 2026-12-16

## Context

The `docs/` folder holds the ADRs, the specs and the work items — more
written design than most comparable projects have — but on GitHub it is a
file listing three clicks from the README. Every comparable project with an
audience (poliastro, nyx, Orekit, basilisk) has a browsable documentation
site with a quickstart on its front page.

The documentation is already Markdown. The repository already deploys
nothing and has no hosting account anywhere.

## Decision

Publish `docs/` as a static site built by MkDocs with the Material theme,
deployed to GitHub Pages by a GitHub Actions workflow on every push to
master. The Markdown files stay where they are and stay readable on GitHub;
the site is a view of them, not a second copy. A `docs` extra in
`pyproject.toml` pins the tooling. The site's front page is a quickstart,
not this ADR list.

## Consequences

- Docs URL becomes the repository's homepage field; deep links to ADRs and
  specs become possible in posts and issues.
- One more CI workflow and pinned toolchain to maintain.
- Internal relative links must work both on GitHub and on the site, which
  constrains link style (always relative, always with `.md`).

## Alternatives considered

- **Sphinx + Read the Docs** — the scientific-Python standard, but needs an
  external account, and reStructuredText or MyST migration for no gain
  while the API is still moving.
- **Keep GitHub rendering only** — free, but no front page, no navigation,
  no search, and no URL worth putting in a repository description.
