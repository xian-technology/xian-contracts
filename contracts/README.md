# Contracts

## Purpose

This folder contains the curated contract packages in `xian-contracts`.

## Layout

- one package per standalone contract or tightly coupled contract system
- `src/` for contract source files
- `tests/` for package-local tests or explicit testing notes
- `README.md` in every package as the package entrypoint
- `contract-bundle.json` in every package as the hub import manifest

```mermaid
flowchart LR
  Package["Contract package"] --> Source["src"]
  Package --> Tests["tests"]
  Package --> Readme["README.md"]
  Package --> Manifest["contract-bundle.json"]
  Package --> Status["curated, candidate, or experimental"]
  Source --> Validation["validate_contracts.py"]
  Manifest --> Validation
  Tests --> Pytest["pytest"]
```

## Package Status

- `curated`: documented and validated as a strong starting point
- `candidate`: useful and documented, with deeper hardening or broader tests
  required before curated status
- `experimental`: exploratory or intentionally limited

## Packages

- `lottery/`: simple lottery example
- `lottery-entropy/`: two-party commitment and reveal for lottery draws
- `nameservice/`: registry of names, bought for a period or forever, with XSC-006 lookups
- `profile-registry/`: social profile and channel registry scaffold
- `scheduled-actions/`: allowlisted delayed-call scheduler
- `reflection-token/`: fee-on-transfer reflection token
- `stream-payments/`: standalone escrowed token streaming contract
- `staking/`: annualized multi-pool staking with explicit custody liabilities
- `turn-based-games/`: generic turn-based match registry
- `weighted-lottery/`: ticket-weighted lottery example
- `xsc001/`: token interface checker

## Package Manifests

Every package manifest uses `xian.contract_bundle.v1`. The manifest lists the
package release version, owner repo, contract names, package-relative source
paths, source hashes, and deterministic deploy order. See
[`../docs/MANIFESTS.md`](../docs/MANIFESTS.md) for the full standard.

## Product ownership

- The XSC-0005 checker, reference collection, tests and PixelSnek marketplace
  live together in [xian-nft](https://github.com/xian-technology/xian-nft). Import its bundle directly.
- The canonical DEX (`con_pairs`, `con_dex`, `con_dex_helper`, the LP token
  contract, tests, and web frontend) lives in the sibling `xian-dex`
  repository. Cross-contract fixtures should consume the hash-pinned
  `contract-bundle.json` from `xian-dex` unless they are explicitly testing
  unreleased DEX source.
