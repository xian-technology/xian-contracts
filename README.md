# xian-contracts

[![CI](https://github.com/xian-technology/xian-contracts/actions/workflows/validate.yml/badge.svg)](https://github.com/xian-technology/xian-contracts/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

`xian-contracts` is the library of reusable smart contracts for Xian: a name service,
staking, payment streams, lotteries, a token checker and more. Each contract comes with
its own documentation, tests and a manifest with pinned hashes.

Use it to deploy a proven contract, or as a starting point for your own. To learn how to
write one, read the [contract guide](https://docs.xian.technology/smart-contracts/). To
browse contracts in the browser, use
[Xian Hub](https://github.com/xian-technology/xian-hub-web), which imports the packages
from here.

## Packages

| Package | Status | Purpose |
| --- | --- | --- |
| [`nameservice`](contracts/nameservice/README.md) | curated | registry of names with renewal, public records and XSC-006 lookups |
| [`staking`](contracts/staking/README.md) | curated | staking pools with funded annual rewards; the contract tracks what it owes, and only the excess can be recovered |
| [`xsc001`](contracts/xsc001/README.md) | curated | checks whether a contract follows the token standard |
| [`profile-registry`](contracts/profile-registry/README.md) | candidate | social profiles and channels, found by username |
| [`scheduled-actions`](contracts/scheduled-actions/README.md) | candidate | runs calls to allowed contracts later, with cancellation |
| [`stream-payments`](contracts/stream-payments/README.md) | candidate | token streams paid in advance, with claims, shortening, forfeit and optional XSC-002 relays |
| [`reflection-token`](contracts/reflection-token/README.md) | candidate | token that pays its holders on every transfer, made to work with the Xian DEX |
| [`lottery`](contracts/lottery/README.md) | experimental | lottery funded by its creator, with commit and reveal by two parties |
| [`lottery-entropy`](contracts/lottery-entropy/README.md) | experimental | the shared randomness and draw check for lotteries |
| [`turn-based-games`](contracts/turn-based-games/README.md) | experimental | registry of matches whose moves are stored off chain |
| [`weighted-lottery`](contracts/weighted-lottery/README.md) | experimental | lottery with tickets and a configurable price |

- **curated**: documented and validated as a strong starting point
- **candidate**: useful and documented; needs deeper hardening or broader tests
- **experimental**: exploratory or limited on purpose. Do not use it in production.

## Overview

```mermaid
flowchart LR
  Package["Contract package"] --> Source["src contract source"]
  Package --> Tests["Package tests"]
  Package --> Readme["Package README"]
  Package --> Manifest["contract-bundle.json"]
  Runtime["xian-contracting"] --> Package
  Manifest --> Hub["Xian Hub"]
  Manifest --> Network["xian-configs genesis bundles"]
```

Contracts that belong to a product live in the product's repo:

| Looking for | Repo |
| --- | --- |
| the DEX | [`xian-dex`](https://github.com/xian-technology/xian-dex) |
| NFTs and XSC-0005 | [`xian-nft`](https://github.com/xian-technology/xian-nft/tree/main/contracts) |
| DAOs | [`xian-dao`](https://github.com/xian-technology/xian-dao) |
| the stable token | [`xian-stable-protocol`](https://github.com/xian-technology/xian-stable-protocol) |
| system contracts and genesis bundles | [`xian-configs`](https://github.com/xian-technology/xian-configs) |
| how contracts execute, metering and storage | [`xian-contracting`](https://github.com/xian-technology/xian-contracting) |

## Quick Start

You need Python 3.14, [`uv`](https://docs.astral.sh/uv/), and sibling checkouts of
[`xian-contracting`](https://github.com/xian-technology/xian-contracting),
[`xian-linter`](https://github.com/xian-technology/xian-linter),
[`xian-configs`](https://github.com/xian-technology/xian-configs),
[`xian-py`](https://github.com/xian-technology/xian-py) and
[`xian-xips`](https://github.com/xian-technology/xian-xips), which the tests use.

```bash
uv sync --group dev
uv run python scripts/validate_contracts.py
uv run pytest
```

The validator compiles every source for `xian_vm_v2` and checks the results. The tests run
the contracts in the native VM, with disposable storage that never touches a node's data
on your computer.

## Using a Package

Each `contract-bundle.json` lists the contract names, sources, hashes and deployment
order. Validate it, then submit the source with
[`xian-cli`](https://github.com/xian-technology/xian-cli) or an SDK:

```bash
uv run --project ../xian-cli xian contract bundle validate contracts/nameservice/contract-bundle.json
```

Xian Hub imports a package as an immutable snapshot, not by hand:

```bash
uv run --project ../xian-hub-web \
  python -m contracting_hub.services.contract_imports \
  ../xian-contracts/contracts/nameservice/contract-bundle.json \
  --package-kind standalone
```

## Principles

- **Every package has the same shape.** Its own folder, README, `contract-bundle.json`,
  tests and maturity level.
- **Maturity is stated honestly.** Experimental contracts are not presented as ready for
  production.
- **One owner per contract.** A contract that belongs to a product stays in the product's
  repo. DEX contracts belong in `xian-dex`; only standalone adapters for it belong here.
- **Contracts, not platform.** Execution rules belong in `xian-contracting`.
- **Network packaging is elsewhere.** When a contract becomes part of a network, its
  manifest or source snapshot belongs in `xian-configs`.

## Key Directories

- `contracts/` — one folder per package, with source, tests, README and manifest
- `scripts/` — `validate_contracts.py`
- `tests/` — checks across packages, such as ownership and storage isolation
- `docs/` — architecture, manifest standard, backlog and shielded-pool notes

## Validation

```bash
uv sync --group dev
uv run python scripts/validate_contracts.py
uv run pytest
```

What the tests take from other repos:

- the stream relay tests sign with `xian-py` and use the `currency` contract from
  `xian-configs` under the strict account policy
- the staking and nameservice tests load the `time_checkpoints` service from
  `xian-configs` and act as its reserved node keeper; their bundles declare that
  dependency
- the nameservice tests run the XSC-006 checker from `xian-xips`
- the DEX tests of the reflection token run on the contracts from `xian-dex`, and are
  skipped when that checkout is missing

When you add a package or change what a contract expects from the runtime, update its
README, its `contract-bundle.json` and the table above in the same change.

## Related Docs

- [AGENTS.md](AGENTS.md) — guidance for AI agents and contributors
- [CONTRIBUTING.md](CONTRIBUTING.md) — how to add a package
- [contracts/README.md](contracts/README.md) — package layout and ownership
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — components and dependency direction
- [docs/MANIFESTS.md](docs/MANIFESTS.md) — the package manifest standard
- [docs/BACKLOG.md](docs/BACKLOG.md) — open work and follow-ups
- [docs/SHIELDED_STACK.md](docs/SHIELDED_STACK.md) — native pool and historical replay

## License

MIT, see [LICENSE](LICENSE).
