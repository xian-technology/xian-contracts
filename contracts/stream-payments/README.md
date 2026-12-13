# Stream Payments

Use a lowercase 64-hex receiver key without surrounding whitespace or an exact contract name.

Status: `candidate`

This package contains a standalone escrowed token-stream contract for compatible
token contracts. It funds each stream up front, tracks accrued value with
decimal arithmetic, and settles claims from contract escrow.

## Files

- `src/con_stream_payments.py`: standalone stream manager for compatible token
  contracts
- `tests/test_stream_payments.py`: package-local behavior tests

## What It Does

`con_stream_payments` creates time-based payment streams against an external
token contract. Each stream:

- escrows the full stream budget up front
- lets the sender or receiver claim accrued value over time
- allows the sender to shorten a stream and receive the unvested refund
- allows the receiver to forfeit the future part of a stream
- supports signer-authorized `create_stream_from_permit(...)` relays

## Implementation Model

- multiplying the fixed-point decimal rate by an integer count of elapsed seconds
- making elapsed-time handling explicit and covering it with package-local
  tests
- escrowing the full stream deposit into the contract at creation time
- using a sender nonce in the stream id

```mermaid
stateDiagram-v2
  [*] --> Created: create stream and escrow deposit
  Created --> Claimable: time accrues
  Claimable --> Claimable: sender or receiver claims accrued value
  Claimable --> Shortened: sender shortens close time
  Claimable --> Forfeited: receiver forfeits future value
  Shortened --> Closed: remaining value claimed or refunded
  Forfeited --> Closed: refund and final claim settle
  Claimable --> Closed: fully elapsed and claimed
```

## Dependencies

The streamed token contract must expose:

- `transfer(amount, to)`
- `transfer_from(amount, to, main_account)`
- `balance_of(address)`

The contract validates that interface before using the token.
It verifies the exact escrow balance increase before creating a stream, so
fee-on-transfer and no-op funding cannot leave promises backed by other streams'
assets. Claims and refunds verify the exact debit from escrow and the exact
credit to the recipient. The contract records a claim before calling the token.
If settlement fails, the claim and token transfer roll back together.
The stream escrow contract cannot be its own receiver. Receivers that are
64-character hexadecimal account keys must use
lowercase; named destinations retain their exact spelling. Permit parameters
are validated without silently changing their signed values.

## Caveats

- `change_close_time(...)` only supports shortening or immediate close. It does
  not support extending a stream in place.
- `close_balance_finalize(...)` settles an already-ended stream through its
  existing close time.
- `create_stream_from_permit(...)` authorizes the stream parameters, but the
  sender must approve `con_stream_payments` on the token
  contract for the escrow transfer to succeed.

## Validation

This package is covered by:

- `uv run python scripts/validate_contracts.py`
- `uv run pytest -q`

The test suite covers escrow funding, accrual, shortening/refunds, forfeit,
multi-day elapsed-time calculation, duplicate schedules via sender nonce, and
permit-based creation.

A legacy stream permit carries one Ed25519 signature. Native account enrollment
closes this authorization path for the signer; strict account policy version 2
closes it for every signer. A hybrid account can approve the escrow on the
token contract and submit `create_stream` as its own transaction. Existing
streams settle under their original rules.
