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
- The DEX owner has to register the token with
  `con_dex.set_fee_on_transfer_token(token, True)` before trading starts.
  Otherwise SnakX buyers cannot sell: the plain swap route fails with
  `SNAKX: K`.
- Excluding pool addresses from rewards is part of the normal setup. Exclude the
  team wallet too: rewards are shared by balance, so a wallet that holds most of
  the supply otherwise receives most of the rewards.
- Including an excluded holder preserves every balance. The holder gets no share
  of rewards that were distributed while it was excluded.
- A transfer with a nonzero reflection fee requires a remaining reward-eligible
  balance, however small. Otherwise the entire call fails, preserving balances,
  supply, allowances, and events. In particular, the sole reward holder cannot
  send its entire balance into an excluded fee-target pool; retain a
  reward-eligible balance when providing initial liquidity.
- The operator can exclude any holder from rewards and make any address a fee
  target. Holders have to trust that account.
- Fee burns lower the total supply. Tokens sent to the burn address do not.
- The package tests use `con_pairs` as the fee target and
  reward-excluded pool address. Under that model, transfers into the pair are
  taxed too, so adding liquidity with the reflection token side also deposits a
  post-fee amount into the pool. The router then takes only the matching amount
  of the other token, except in the first deposit.
- Removing liquidity from that same pair also transfers the reflection token out
  of a fee-target address, so the wallet receives the post-fee token amount.
- The DEX router returns actual credited and received amounts for these
  liquidity flows, which is the behavior the package tests validate.
- Swaps should use the DEX fee-on-transfer path,
  `swapExactTokenForTokenSupportingFeeOnTransferTokens(...)`, for both buys and
  sells.
- The helper contract path expects an explicit absolute deadline and uses
  wider slippage than a normal token because
  reflection fees affect the pair-facing leg. SnakX includes the fee in its
  quotes, so the normal slippage setting is enough there.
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

## Reward Accounting

`reward_per_token` adds up all rewards so far, per token that earns rewards. A
holder has earned `balance * (reward_per_token - credited_per_token[holder])`.

- `balance_of` includes earned rewards. Every transfer first credits them to the
  balances of its sender and recipient.
- `balances` holds tokens, without the rewards still to be credited. Clients that
  read it directly show a holder too little until its next transfer, never too
  much. Balances of excluded addresses are always complete.
- Rewards earn further rewards once they are credited. Any transfer credits them,
  including one to oneself.
- Amounts are `decimal` values with 30 fractional places. Rewards round down, so
  the balances never add up to more than the total supply.

## Account Identifiers

Public-key account identifiers use exactly 64 lowercase hexadecimal characters.
Transfers, approvals, minting, and authority changes reject mixed-case, uppercase
or whitespace-padded 64-hex keys where those operations are supported. Named contract identifiers
remain valid; contract calls do not silently change signed arguments.

## Validation

- repo-wide lint and compile checks
- package-local tests in `tests/test_reflection_token.py` and
  `tests/test_reflection_with_dex.py`
