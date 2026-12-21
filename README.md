# xian-contracts

`xian-contracts` is the reusable contract library for Xian. It collects reusable
contracts, reference contract systems, and contract standards in one place
with consistent structure, package-level documentation, and a lightweight
validation surface.

This repo curates contract *packages*. Platform-level execution semantics
(metering, storage encoding, runtime helpers) live in
[`xian-contracting`](../xian-contracting). Network-level packaging, system
contract bundles, and templates live in
[`xian-configs`](../xian-configs). Product and example contract sources live in
their owning repos: the canonical DEX contracts live in
[`xian-dex`](../xian-dex), and only DEX-adjacent adapters and examples are
curated here.

## Curation Shape

```mermaid
flowchart LR
  Package["Contract package"] --> Source["src contract source"]
  Package --> Tests["Package-local tests"]
  Package --> Readme["Package README"]
  Package --> Status["Maturity status"]
  Runtime["xian-contracting"] --> Package
  NetworkPackaging["xian-configs system bundles"] -. consumes canonical assets .-> Package
  ProductRepos["product and SDK example repos"] -. reuse packages .-> Package
  DEX["xian-dex"] -. owns canonical DEX .-> ProductRepos
```

## Quick Start

```bash
uv sync --group dev
uv run python scripts/validate_contracts.py
uv run pytest
```

The package validator compiles the authored sources for `xian_vm_v2` and validates their artifacts. Package tests execute that profile with the native VM.
The stream relay tests sign with the sibling `xian-py` SDK and exercise the
`currency` contract from `xian-configs` under strict account policy.
The staking and nameservice tests also load the canonical successor checkpoint
service from the sibling `xian-configs` checkout and explicitly exercise its
reserved node keeper. Their bundles declare that platform dependency.

The repository's `conftest.py` directs default contract clients to disposable
test storage before collection; tests do not use the host node's state directory.

## Principles

- **Discoverability with structure.** Every contract package has its own
  folder, its own `README.md`, a package-local `contract-bundle.json`, and a
  clear maturity marker.
- **Maturity matters.** Curated, candidate, and experimental contracts are
  labeled honestly — experimental contracts are not presented as
  production-ready.
- **Curation, not platform.** Platform / runtime semantics belong in
  `xian-contracting`. This repo curates contract packages on top of that
  surface.
- **Network packaging is elsewhere.** When a contract becomes part of a
  canonical network, the manifest or source snapshot belongs in `xian-configs`.
  Product and example workflows belong in their owning repos.

## Package Status

| Package                              | Status       | Purpose                                                                                              |
| ------------------------------------ | ------------ | ---------------------------------------------------------------------------------------------------- |
| `contracts/nameservice`              | curated      | Manager-governed name registry with renewal and primary-name mapping                                 |
| `contracts/staking`                  | curated      | Annualized multi-pool staking with funded rewards, custody liabilities, and excess-only recovery      |
| `contracts/xsc001`                   | curated      | Token interface checker contract                                                                     |
| `contracts/profile-registry`         | candidate    | Social profile and channel registry scaffold with username resolution                                |
| `contracts/scheduled-actions`        | candidate    | Allowlisted delayed-call scheduler with cancellation and execution controls                          |
| `contracts/stream-payments`          | candidate    | Standalone escrowed token-stream contract with upfront funding, claims, shortening, forfeit, and optional XSC-006 relays |
| `contracts/reflection-token`         | candidate    | Reflection token designed to integrate with the Xian DEX                                             |
| `contracts/native-shielded-pool` | experimental | Local MatRiCT+ private payments with native XIAN escrow |
| `contracts/lottery`                  | experimental | Creator-funded lottery with two-party commit and reveal                                              |
| `contracts/lottery-entropy`          | experimental | Shared two-party entropy commitments and draw verification                                          |
| `contracts/turn-based-games`         | experimental | Generic match registry for turn-based games with off-chain move / state refs                         |
| `contracts/weighted-lottery`         | experimental | Ticket-weighted lottery example with configurable token pricing                                      |

## Key Directories

- `contracts/` — curated contract packages, one package per folder. Each
  package owns its own `README.md`, `contract-bundle.json`, contract source(s),
  and tests.
- `scripts/` — validation and maintenance helpers (e.g.
  `validate_contracts.py`).
- `docs/` — repo-local architecture, backlog, and shielded-stack notes.

## Validation

```bash
uv sync --group dev
uv run python scripts/validate_contracts.py
uv run pytest
```

If you change a contract's runtime expectations or add a package, update
the package-level `README.md`, `contract-bundle.json`, and the table above in
the same change.

## Xian Hub Imports

`xian-contracts` is the source of truth for reusable standalone contract
packages. Xian Hub imports immutable snapshots from package-local
`contract-bundle.json` files instead of treating manual hub entries as
canonical source.

```bash
uv run python scripts/validate_contracts.py

uv run --project ../xian-hub-web \
  python -m contracting_hub.services.contract_imports \
  ../xian-contracts/contracts/nameservice/contract-bundle.json \
  --package-kind standalone
```

Each contract name has one owning package. Product-owned systems stay in
their product repos. The [XSC-0005 checker and reference collection](../xian-nft/contracts)
ship together in the [Xian NFT bundle](../xian-nft/contract-bundle.json). For example, DEX contracts
belong in `xian-dex`; only DEX-adjacent standalone adapters belong here.

## Related Docs

- [AGENTS.md](AGENTS.md) — repo-specific guidance for AI agents and contributors
- [CONTRIBUTING.md](CONTRIBUTING.md) — package contribution rules
- [contracts/README.md](contracts/README.md) — contract package index
- [docs/README.md](docs/README.md) — index of internal docs
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — major components and dependency direction
- [docs/BACKLOG.md](docs/BACKLOG.md) — open work and follow-ups
- [docs/MANIFESTS.md](docs/MANIFESTS.md) — package manifest standard for hub imports
- [docs/SHIELDED_STACK.md](docs/SHIELDED_STACK.md) — native pool and historical replay
