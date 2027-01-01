# Stream Payments

Use a lowercase 64-hex receiver key without surrounding whitespace or an exact contract name.
An empty or whitespace-only receiver is rejected before the contract takes a deposit.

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
- supports `create_stream_from_permit(...)` relays for XSC-002 tokens

Before a stream begins, the sender can call `close_balance_finalize` to
cancel it and recover the full deposit. The close time then equals the start
time. If a receiver's `forfeit_stream` call arrives after the scheduled end,
the original end still applies and the receiver gets the unpaid remainder
without extending the stream.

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
It verifies that the sender pays and escrow receives exactly the stream budget.
For a relay, this check includes redeeming the permit. If the token charges
either side a fee, the stream and any permit redemption roll back together.
Claims and refunds verify the exact debit from escrow and the exact
credit to the recipient. The contract records a claim before calling the token.
If settlement fails, the claim and token transfer roll back together.
The stream escrow contract cannot be its own receiver. Receivers that are
64-character hexadecimal account keys must use
lowercase; named destinations retain their exact spelling. Permit parameters
are validated without silently changing their signed values.

## Creating a stream

For `create_stream`, approve the escrow contract on the token first.
For a relay, choose a trusted token that supports
[XSC-002](https://github.com/xian-technology/xian-xips/tree/main/XSC002_account_permits).
The sender signs a permit for the full deposit with the deployed stream
contract as spender and this exact context, with placeholders replaced.

```text
xian-stream-v1|{receiver}|{rate}|{begins}|{closes}
```

Use the canonical decimal rate and UTC times in `YYYY-MM-DD HH:MM:SS`.
The relayer supplies the stream terms, sender, permit deadline, token nonce
and signature to `create_stream_from_permit`. The token checks the proof
and replaces the allowance. The stream contract spends it immediately.
A failed deposit rolls back the allowance and nonce. The stream ID uses
a separate sender nonce.

## Caveats

- `change_close_time(...)` only supports shortening or immediate close. It does
  not support extending a stream in place.
- `close_balance_finalize(...)` settles an already-ended stream through its
  existing close time.

## Validation

This package is covered by:

- `uv run python scripts/validate_contracts.py`
- `uv run pytest -q`

The test suite covers escrow funding, accrual, shortening/refunds, forfeit,
multi-day elapsed-time calculation, duplicate schedules via sender nonce, and
account-based relays against the sibling `xian-configs` currency contract.
The tests sign with the sibling `xian-py` SDK and check replay, altered
terms, failed funding and tokens without permits.
