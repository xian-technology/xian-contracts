# Nameservice

On-chain registry of names, bought for a period or forever. Wallets, explorers
and bots look up its names with the [XSC-006 name resolution](https://github.com/xian-technology/xian-xips/tree/main/XSC006_name_resolution)
functions and events.

## Status

`curated`

## Contracts

- `src/con_nameservice.py`: manager-controlled name registry that depends on
  the `currency` contract for mint and renewal payments

## Required Platform Service

The contract requires the canonical immutable `time_checkpoints` contract,
protocol version 1, and a compatible node keeper. Minting and renewal verify
that dependency and internally capture the current positive block height
before accepting payment. Source-only deployment does not install the keeper;
standalone tests must explicitly drive the canonical service.

## Deployment

| Constructor argument | Default | Meaning |
| --- | --- | --- |
| `manager_account` | the deployer | the account or contract that manages the registry and receives the payments |
| `price` | `1` | the whole-token price of a registration period |
| `price_forever` | `20` | the whole-token price of a name that never ends |
| `registration_open` | `False` | whether names can be registered right away |

A genesis block deploys contracts as `sys`, an account nobody can sign for, so
`manager_account` is required there.

## Functions

| Function | Who | Effect |
| --- | --- | --- |
| `resolve(name)`, `owner_of(name)` | everyone | the owner's account |
| `primary_name(address)` | everyone | the name an account chose to be shown with |
| `expiry_of(name)` | everyone | when the name expires |
| `get_records(name)` | everyone | the public records, such as `avatar` and `url` |
| `mint_name(name, forever=False)` | everyone | registers a free or expired name for a period, or forever |
| `renew_name(name, forever=False)` | owner | adds one registration period, or makes the name permanent |
| `transfer(name, to)` | owner | gives the name to another account |
| `approve(name, to)`, `revoke_approval(name, to)` | owner | allows or stops delivery to one account |
| `transfer_from(name, to, main_account)` | everyone | delivers an approved name |
| `set_primary_name(name)` | owner | shows the caller's account with this name |
| `set_records(name, records)` | owner | changes the given records and keeps the others |

An unknown, invalid or expired name finds nothing: the lookups return `None`.

To use an NFT as the avatar of a name, set
`{"avatar": "xsc005:<collection contract>/<token ID>"}`. The contract stores the
text as it is. Clients check that the account behind the name owns the token
whenever they show it, because it can be sold later.

## Notes

- Names have 3 to 32 letters (a-z) and digits. Every function accepts capital
  letters and stores the name in lowercase.
- The name of an existing contract, such as `currency` or `governance`, cannot
  be registered.
- A name resolves to its owner, whether or not it is the owner's primary name.
- Records, primary names and approvals end when the name gets a new owner, and
  do not come back with a later transfer. A renewal keeps them.
- A name holds up to 20 records. A key has up to 64 characters (a-z, 0-9, `.`,
  `_`, `-`), a value up to 256. Empty text removes a record.
- Minting captures the paid registration period and waits for the shared
  immutable successor checkpoint. `expiry_of` returns `None` while
  pending; the owner remains valid, and the name cannot expire or be
  reassigned during that wait. No separate activation payment or transaction
  is required.
- A renewal resolves to `max(existing expiry, successor checkpoint) + captured
  period`, so a stale first-after-idle renewal cannot backdate newly paid
  service. Ordinary future-expiry renewals retain their existing extension.
  Pending renewals combine unserved paid days and use the latest captured
  request height, with constant work and no history scan.
- `permanent[name]` is `True` for a name that was bought forever. It has no
  expiry: `expiry_of` returns `None`, and nobody can register it again. It stays
  permanent when it gets a new owner, and cannot be renewed. Making a leased name
  permanent costs the full price; paid time is not refunded.
- Transfers keep the lease clock and paid term. The registration of an expired
  name starts a new lease.
- Periods must be positive integers. Configuration, individual terms and
  accumulated pending terms are checked for representable calendar arithmetic
  before payment. The eventual checkpoint plus term must fit the VM datetime
  calendar (years 1–9999); these checks do not expand that calendar or turn an
  overflow into an available or silently nonexpiring name.
- The manager hands the role over in two steps. `set_manager(new_manager)` names
  the successor, who takes over with `accept_manager_role()`. Until then the
  current manager keeps the role and the payments, and can name someone else or
  stop with `cancel_manager_handover()`. `get_pending_manager()` returns the
  named successor. This is how the DEX and the foundation change owners too.
- The manager controls both prices, registration period, contract allowlist, and
  whether the registry is enabled. Mint and renewal pricing uses a positive
  whole-token amount within the VM's decimal range.
- Transfer recipients, approval destinations, and replacement managers must
  be nonempty. Hex public keys must use lowercase spelling without surrounding whitespace, and
  named contract accounts retain their exact spelling.
- Callers whose names start with `con_` need an explicit allowlist entry to
  register a name or deliver an approved transfer. The prefix applies to the
  start of the caller name. Existing ownership and approval checks still apply.

- An approval allows delivery to one recipient. Any permitted caller can perform
  that delivery, but not to another recipient.

## Validation

- repo-wide lint and compile checks
- package-local tests in `tests/`, including the XSC-006 interface checker from
  the sibling `xian-xips` checkout
