# Reflection Token Tests

`test_reflection_token.py` tests the token on its own, and
`test_reflection_with_dex.py` tests it on the DEX.

They cover:

- exclusion preserving balances
- excluded DEX pool accounting under fee-bearing transfers
- include/exclude round-trips
- balance conservation for every holder across repeated reward-status changes
  and a seeded sequence of mixed transfers
- rejection and atomic rollback of reflection fees without a remaining eligible
  holder
- trading that continues, with solvent balances, when the only reward holder
  keeps nothing but dust
- reward shares by credited balance, and none for time spent excluded
- the `balances` hash holding tokens for reward holders and excluded addresses
- exact debits for the smallest transferable amount
- approval, revocation and `transfer_from` fee behavior
- XSC001 interface compatibility
- metadata getter, operator rotation, and total-supply metadata sync
- end-to-end DEX setup, liquidity add, buy flow, and sell flow
- remove-liquidity behavior against a fee-target pair
- helper-contract buy and sell flows

The DEX integration test reads the hash-pinned DEX bundle from
`xian-dex/contract-bundle.json` by default. Set
`XIAN_DEX_BUNDLE` for another bundle or `XIAN_DEX_SRC_DIR` only when testing
unreleased DEX source.
