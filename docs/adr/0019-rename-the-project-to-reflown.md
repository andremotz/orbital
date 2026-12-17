# ADR-0019: Rename the project to reflown

- Status: Accepted (2026-12-17)
- Date: 2026-12-17

## Context

The project was called `orbital`. André decided on 2026-12-16 that it is
renamed to `reflown`: one name everywhere, from the GitHub repository to
`pip install reflown`, `import reflown` and `reflown verify chandrayaan2`
(see the decision recorded in `docs/work-items.md`, WI-026).

The rename has to land before v0.1.0 is tagged. There is no release, no tag
and no PyPI package yet, so nothing public depends on the old name. After a
launch the same change would break links, installs and citations.

Licence, PyPI publication, a domain and a Zenodo DOI are separate decisions
and are not settled here.

## Decision

The project, the Python package, the import name, the console script, the
Rust crate and the GitHub repository are called `reflown`.

- `orbital` → `reflown` as the distribution name, the import name
  (`src/reflown/`) and the single console script.
- `orbital_rust_kernel` → `reflown_rust_kernel`; the extension module stays
  `_kernel`, now built as `reflown._kernel`.
- The environment variables become `REFLOWN_REQUIRE_RUST` and
  `REFLOWN_LIVE_HORIZONS`, and the Horizons `User-Agent` becomes
  `reflown-horizons-fetch`.
- The repository moves to `github.com/andremotz/reflown` and the docs site
  and demo to `andremotz.github.io/reflown/`.

No compatibility shim is provided for the old import name, and no alias is
kept for the old console script. Earlier ADRs keep their text: they are
records of when a decision was taken, not current documentation. Where they
name a command or a path that would now be wrong, the command or path is
corrected; ADR-0013 keeps `orbital` as the historical name of the package it
introduced.

## Consequences

- One name everywhere: package, import, CLI, crate, repository, docs, demo
  and citation metadata agree.
- GitHub redirects the repository URL (web and git), but **not** Pages. Every
  link to `andremotz.github.io/orbital/` had to move in the same change; the
  old Pages URL returns 404.
- Anyone with a local clone needs to update `origin` once, and anyone with an
  editable install needs to reinstall it — the old package directory no longer
  exists.
- A large, mechanical diff across nearly every file, which makes `git blame`
  noisier. The rename is kept as its own set of commits for that reason.
- Published numbers are unaffected: the Horizons caches, the scenarios and
  the verification output are byte-identical across the rename.

## Alternatives considered

- **Keep `orbital`.** No work, but the decision above is against it.
- **Rename after v0.1.0.** Would break a released install name, a tag and a
  citation instead of an unreleased one.
- **Keep an `orbital` shim package.** Nothing depends on the old import name,
  so the shim would carry the old name forward for no one.
