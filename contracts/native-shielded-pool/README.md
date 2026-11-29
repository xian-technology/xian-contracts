# Native shielded pool

Experimental local MatRiCT+ payments with a single asset, native XIAN. The opt-in genesis commits the pool ID and deploys this code under `con_native_shielded_pool`. A network must qualify the verifier, wallets, cryptographic parameters and costs before funding it with real assets.

| Entry point | Settlement |
| --- | --- |
| `deposit(record)` | Checks the public openings for both outputs and debits their combined value from the caller's existing `currency` allowance. Two zero-value notes can be created in a fee-paying transaction. |
| `pay(record)` | Consumes two authorized serials and appends two new private outputs. |
| `withdraw(record)` | Consumes two authorized serials, pays the signed public beneficiary and appends only the change output. The opened payout output never enters the ledger. |

Each record is canonical padded standard base64. One atom equals 0.00000001 XIAN. A deposit requires `currency.approve(amount, to="con_native_shielded_pool")` from its funding account unless the total is zero. Escrow liability is bounded by 2^63 − 1 atoms. Direct transfers to the contract create no note or redeemable credit. The verifier reads 50 pairs of existing ledger indices for a spend. The VM commits serial reservations, appends and currency transfers atomically.

`note_count` and `serial_count` start at zero. `notes:<index>` contains the base64 encoding of the concatenated public key and coin commitment. `deliveries:<index>` holds `output_index` and the base64 `packet`. A withdrawal's change retains ordinal 1. `serial_index:<index>` stores each public serial in append order. Clients can scan this public sequence without revealing their own serials. `serials:<hex>` and `used_keys:<hex>` enforce one-time spending and output-key uniqueness. The latter hashes only the raw one-time public key with SHA3-256. `escrow_atoms` records the backed private liability.

The package tests use the V2 engine, canonical native currency and a verifier double to isolate escrow failure, replay and rollback. Use the stack scenario with signed wallet records to qualify the compiled verifier and validator replay.
