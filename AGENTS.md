# Repository Guidelines

## Scope

- `xian-contracts` is the reusable contract library for Xian.
- Keep reusable contracts, contract systems, and contract standards documented
  and easy to evaluate.
- Distinguish clearly between `curated`, `candidate`, and `experimental`
  packages.
- Do not move platform/runtime semantics here when they belong in
  `xian-contracting`.

## Shared Convention

- Follow the shared repo convention in `xian-meta/docs/REPO_CONVENTIONS.md`.
- Keep this repo aligned with that standard for root docs, internal notes, and
  folder-level entrypoints.
- Follow the shared change workflow in `xian-meta/docs/CHANGE_WORKFLOW.md`.
- Before push, update package READMEs and run the local validation path from
  this file.

## Project Layout

- `contracts/`: one package per contract or closely related contract system
- `contracts/*/src/`: contract source files, usually `con_*.py`
- `contracts/*/tests/`: package-local tests or explicit testing notes
- `docs/`: architecture notes and backlog
- `scripts/`: repo-local validation helpers

## Workflow

- `main` is the primary working branch for this repo. Stay on `main` unless
  explicitly told otherwise.
- Prefer package-level changes over loose root-level additions.
- If a contract package has no automated tests yet, document that honestly in
  its package `README.md` and `tests/README.md`.
- If a contract behavior change affects author-facing platform docs, review the
  relevant section in `xian-docs-web` before push.

## Validation

- Preferred setup: `uv sync --group dev`
- Contract structure and lint/compile checks:
  `uv run python scripts/validate_contracts.py`
- Package tests: `uv run pytest`

## Notes

- Package READMEs should describe current behavior and risks, not change
  history.
- Keep product-owned sources and tests in the product repo. Link to their
  bundle rather than copying the sources here.
- Status labels matter. `curated` should mean documented and validated, not just
  present in the repo.

## Shared Agent Practices
- Keep changes clean, modular, and professional. Prefer small, cohesive modules, clear naming, explicit boundaries, and tests over quick patches.
- When code behavior, public APIs, user workflows, operator workflows, or configuration semantics change, check whether `../xian-docs-web` needs corresponding documentation updates. If this repo is `xian-docs-web`, update the relevant published docs in place. Write durable user/developer documentation, not a changelog entry.
- Follow `../xian-meta/docs/CODE_GRAPH_WORKFLOW.md` for graph freshness and source verification. Before relying on graph results, run `python3 ../xian-meta/scripts/graphify_workspace.py status --repo xian-contracts` and refresh that repo if stale.
- For codebase questions, use the local graph first when `graphify-out/graph.json` exists: run `graphify query "<question>"`; use `graphify affected "<symbol>" --depth 1` for direct dependents, larger depths for transitive impact, and `graphify path "<A>" "<B>" --directed` for call paths and `graphify explain "<concept>"` for focused concepts.
- Dirty `graphify-out/` files are expected after hooks or incremental updates and are not a reason to skip graphify. Only skip graphify if the task is about stale or incorrect graph output, or the user explicitly says not to use it.
- Use `graphify-out/wiki/index.md` for broad navigation when it exists. Read `graphify-out/GRAPH_REPORT.md` only for broad architecture review or when query/path/explain do not surface enough context.
- For any non-trivial code change, update the local graph before final verification when `graphify-out/graph.json` exists. Run `python3 ../xian-meta/scripts/graphify_workspace.py refresh --repo xian-contracts` from the repo root; use `--force` only for inspected, intentional shrinkage.
- After updating the graph, check cross-repo impact before finishing: use `graphify affected`, inspect returned source locations, and search affected sibling repos. A missing edge or truncated result does not prove there are no other consumers.
- If graphify or dependency analysis shows affected sibling repos, update those repos in the same change when the impact is real and the fix is in scope.
- Treat `graphify-out/` as a generated local artifact. Do not commit it.
