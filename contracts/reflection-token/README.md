# Reflection Token

Fee-on-transfer reflection token designed to work with the Xian DEX.

## Status

`candidate`

## Contracts

- `src/con_reflection_token.py`: reflection token with reward exclusion and fee
  targets

## Notes

- The contract exposes the canonical XSC001 allowance hash as `approvals`.
- It passes the package XSC001 interface checker and exposes
  `get_metadata()` for app/tooling reads.
- Fees only apply when either party is marked as a fee target.
- DEX integration requires setting the relevant pair-facing address or addresses
  as fee targets before initial liquidity deposits.
- Excluding pool addresses from rewards is part of the normal setup.
- Excluded balances are tracked explicitly so excluded pools do not distort the
  reflection rate basis.
- Including an excluded holder preserves its balance and the participating
  holders' reflection rate, subject to decimal rounding.
- A transfer with a nonzero reflection fee requires a remaining reward-eligible
  balance and a representable positive reflection rate. Otherwise the entire
  call fails, preserving balances, supply, allowances, and events. In particular,
  the sole holder cannot deposit its entire balance into an excluded fee-target
  pool; retain a reward-eligible balance when providing initial liquidity.
- The package tests use `con_pairs` as the fee target and
  reward-excluded pool address. Under that model, transfers into the pair are
  taxed too, so adding liquidity with the reflection token side also deposits a
  post-fee amount into the pool.
- Removing liquidity from that same pair also transfers the reflection token out
  of a fee-target address, so the wallet receives the post-fee token amount.
- The DEX router returns actual credited and received amounts for these
  liquidity flows, which is the behavior the package tests validate.
- Swaps should use the DEX fee-on-transfer path,
  `swapExactTokenForTokenSupportingFeeOnTransferTokens(...)`, for both buys and
  sells.
- The helper contract path expects an explicit absolute deadline and uses
  wider slippage than a normal token because
  reflection fees affect the pair-facing leg.
- `operator` and `total_supply` are treated as managed metadata fields. Supply
  metadata stays in sync with fee burns, and metadata authority can be rotated
  with `change_operator(...)`.

```mermaid
flowchart LR
  Wallet["Wallet transfer"] --> FeeCheck["Fee-target check"]
  FeeCheck --> Reflection["Reflection fee accounting"]
  Reflection --> Recipient["Post-fee recipient amount"]
  Reflection --> Supply["Supply metadata"]
  Pairs["con_pairs fee target"] --> FeeCheck
  Router["con_dex supporting-fee path"] --> Pairs
  Helper["con_dex_helper"] --> Router
```

Transfers and allowances accept `decimal` amounts. Reflected arithmetic and
balance quotients truncate to 30 fractional places. Transfers whose reflected
debit rounds to zero fail instead of crediting tokens without a debit; the
minimum transferable amount therefore depends on the current reflection rate.


## Account Identifiers

Public-key account identifiers use exactly 64 lowercase hexadecimal characters.
Transfers, approvals, minting, and authority changes reject mixed-case, uppercase
or whitespace-padded 64-hex keys where those operations are supported. Named contract identifiers
remain valid; contract calls do not silently change signed arguments.

## Validation

- repo-wide lint and compile checks
- package-local tests in `tests/test_reflection_token.py` and
  `tests/test_reflection_with_dex.py`
