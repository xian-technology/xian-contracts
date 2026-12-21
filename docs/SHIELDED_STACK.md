# Private native XIAN

The experimental pool accepts native XIAN deposits, private payments and public withdrawals on an explicitly configured local network. It is a genesis contract of the opt-in `local-matrict` bundle, so its only source, tests and ledger semantics live in xian-configs. [Local private-payment bootstrap](https://github.com/xian-technology/xian-configs/blob/main/docs/PRIVACY_NETWORK_PACKAGING.md)

Historical Groth16/BN254 note tokens, shielded commands and DEX and scheduler adapters belong to their original networks. Replay those networks using the corresponding immutable software and configuration. Historical pool assets have no automatic claim against the new escrow. [Archived source and fixtures](https://github.com/xian-technology/xian-contracts/tree/86ce50c2449e88d7bd3d0e8538433e9fa324b913/contracts)
