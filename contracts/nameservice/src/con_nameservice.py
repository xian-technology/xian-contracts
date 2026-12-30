import currency
import time_checkpoints

MIN_NAME_LENGTH = 3
# Shorter than an account key, so a name can never look like one.
MAX_NAME_LENGTH = 32
MAX_RECORDS = 20
MAX_RECORD_KEY_LENGTH = 64
MAX_RECORD_VALUE_LENGTH = 256
RECORD_KEY_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789._-"

manager = Variable()
pending_manager = Variable()
mint_price = Variable()
forever_price = Variable()
registration_period = Variable()
contracts_allowlist = Variable()
enabled = Variable()

owners = Hash(default_value=None)
lease_anchor_heights = Hash(default_value=None)
lease_base_expiries = Hash(default_value=None)
lease_period_days = Hash(default_value=0)
# Bought forever. Such a name never becomes free again, so this is never undone.
permanent = Hash(default_value=False)

# Counts how often a name got a new owner. Approvals, records and primary names
# belong to one generation, so none of them outlives the ownership it came from.
generations = Hash(default_value=0)
approvals = Hash(default_value=False)
name_records = Hash(default_value=None)
primary_names = Hash(default_value=None)

NameRegisteredEvent = LogEvent(
    "NameRegistered",
    {"name": indexed(str), "owner": indexed(str)},
)
NameRenewedEvent = LogEvent(
    "NameRenewed",
    {"name": indexed(str), "owner": indexed(str)},
)
NameTransferredEvent = LogEvent(
    "NameTransferred",
    {"name": indexed(str), "from": indexed(str), "to": indexed(str)},
)
PrimaryNameChangedEvent = LogEvent(
    "PrimaryNameChanged",
    {"address": indexed(str), "name": indexed(str)},
)
RecordChangedEvent = LogEvent(
    "RecordChanged",
    {"name": indexed(str), "key": indexed(str), "value": str},
)


@construct
def seed(
    manager_account: str = None,
    price: int = 1,
    price_forever: int = 20,
    registration_open: bool = False,
):
    # A genesis block deploys this as "sys", an account nobody can sign for.
    if manager_account is None:
        manager_account = ctx.caller
    require_account(manager_account)
    require_price(price)
    require_price(price_forever)
    assert isinstance(registration_open, bool), "registration_open must be True or False."
    manager.set(manager_account)
    enabled.set(registration_open)
    contracts_allowlist.set([])
    mint_price.set(price)
    forever_price.set(price_forever)
    registration_period.set(365)


# Helper functions

def request_time_anchor():
    version = time_checkpoints.get_protocol_version()
    assert isinstance(version, int) and not isinstance(version, bool) and version == 1, (
        "Unsupported time checkpoint service."
    )
    height = time_checkpoints.request_anchor()
    assert isinstance(height, int) and not isinstance(height, bool) and height == block_num, (
        "Invalid time checkpoint height."
    )
    return height


def validate_lease_days(days, base=None):
    assert isinstance(days, int) and not isinstance(days, bool) and days > 0, (
        "Registration period must be a positive integer."
    )
    observed_start = now
    if base is not None and base > observed_start:
        observed_start = base
    # Validate representable calendar arithmetic before accepting payment.
    observed_start + datetime.timedelta(days=days)
    return days


def effective_expiry(name: str):
    height = lease_anchor_heights[name]
    if height is None or permanent[name]:
        return None
    anchor = time_checkpoints.get_anchor(height=height)
    if anchor is None:
        return None
    base = lease_base_expiries[name]
    if base is not None and base > anchor:
        anchor = base
    return anchor + datetime.timedelta(days=lease_period_days[name])


def require_account(account: str):
    assert account != "", "Account must be non-empty."
    key = account.strip()
    if len(key) != 64 or account == key.lower():
        return
    for character in key:
        if character not in "0123456789abcdefABCDEF":
            return
    assert False, "Hex account must be a canonical lowercase 64-hex key."


def require_price(price: int):
    assert 0 < price < 10**61, "Mint price must be positive and within the decimal range."


# Text such as "false" must not buy the more expensive choice.
def require_choice(forever: bool):
    assert isinstance(forever, bool), "forever must be True or False."


def assert_is_manager():
    assert ctx.caller == manager.get(), "You are not the manager"


def assert_if_contract_is_approved(contract: str):
    if contract.startswith("con_"):
        assert contract in contracts_allowlist.get(), "This contract is not allowed to interact with this contract"


def is_expired(name: str):
    expiry = effective_expiry(name)
    return expiry is not None and now >= expiry


# The stored spelling of a name, or None for text that can never be a name.
def canonical_name(name: str):
    if not (MIN_NAME_LENGTH <= len(name) <= MAX_NAME_LENGTH):
        return None
    if not (name.isascii() and name.isalnum()):
        return None
    return name.lower()


# The stored spelling of a registered name that has not expired, or None.
def active_name(name: str):
    key = canonical_name(name)
    if key is None or owners[key] is None or is_expired(key):
        return None
    return key


def require_owned_name(name: str, account: str):
    key = active_name(name)
    assert key is not None and owners[key] == account, (
        "You do not own this name, or it has expired."
    )
    return key


def set_owner(key: str, owner: str):
    owners[key] = owner
    generations[key] += 1


def take_payment(price: int):
    currency.transfer_from(amount=price, to=manager.get(), main_account=ctx.caller)


def buy_forever(key: str):
    take_payment(forever_price.get())
    permanent[key] = True


def start_lease(key: str, base: Any, days: int):
    price = mint_price.get()
    anchor_height = request_time_anchor()
    take_payment(price)
    lease_anchor_heights[key] = anchor_height
    lease_base_expiries[key] = base
    lease_period_days[key] = days


def extend_lease(key: str):
    base = effective_expiry(key)
    days = validate_lease_days(registration_period.get())
    if base is None:
        base = lease_base_expiries[key]
        days = lease_period_days[key] + days
    start_lease(key, base, validate_lease_days(days, base))


def move_name(key: str, owner: str, to: str):
    require_account(to)
    assert to != owner, "This account already owns the name."
    set_owner(key, to)
    NameTransferredEvent({"name": key, "from": owner, "to": to})


# Lookups (XSC-0006)

@export
def resolve(name: str):
    return owner_of(name)


@export
def owner_of(name: str):
    key = active_name(name)
    return None if key is None else owners[key]


@export
def primary_name(address: str):
    primary = primary_names[address]
    if primary is None:
        return None
    name = primary["name"]
    if primary["generation"] != generations[name]:
        return None
    return active_name(name)


@export
def expiry_of(name: str):
    key = active_name(name)
    return None if key is None else effective_expiry(key)


@export
def get_records(name: str):
    key = active_name(name)
    if key is None:
        return None
    return name_records[key, generations[key]] or {}


# User functions

@export
def mint_name(name: str, forever: bool = False):
    require_choice(forever)
    assert enabled.get(), "Contract is not enabled"
    assert_if_contract_is_approved(ctx.caller)

    key = canonical_name(name)
    assert key is not None, "A name has 3 to 32 letters (a-z) and digits."
    assert not importlib.exists(key), "This is the name of a contract."
    assert active_name(key) is None, "Name already exists and has not expired yet."

    if forever:
        buy_forever(key)
    else:
        start_lease(key, None, validate_lease_days(registration_period.get()))
    set_owner(key, ctx.caller)
    NameRegisteredEvent({"name": key, "owner": ctx.caller})


@export
def renew_name(name: str, forever: bool = False):
    require_choice(forever)
    key = require_owned_name(name, ctx.caller)
    assert not permanent[key], "This name is yours forever."

    if forever:
        buy_forever(key)
    else:
        extend_lease(key)
    NameRenewedEvent({"name": key, "owner": ctx.caller})


@export
def transfer(name: str, to: str):
    move_name(require_owned_name(name, ctx.caller), ctx.caller, to)


@export
def approve(name: str, to: str):
    require_account(to)
    key = require_owned_name(name, ctx.caller)
    approvals[key, generations[key], to] = True


@export
def revoke_approval(name: str, to: str):
    key = require_owned_name(name, ctx.caller)
    approvals[key, generations[key], to] = None


@export
def transfer_from(name: str, to: str, main_account: str):
    require_account(to)
    assert_if_contract_is_approved(ctx.caller)
    key = require_owned_name(name, main_account)
    assert approvals[key, generations[key], to], "Name is not approved for transfer"
    move_name(key, main_account, to)


@export
def set_primary_name(name: str):
    key = require_owned_name(name, ctx.caller)
    primary_names[ctx.caller] = {"name": key, "generation": generations[key]}
    PrimaryNameChangedEvent({"address": ctx.caller, "name": key})


# Changes the given records and keeps all others. Empty text removes a record.
@export
def set_records(name: str, records: dict):
    key = require_owned_name(name, ctx.caller)
    current = get_records(key)
    for field, value in records.items():
        assert isinstance(field, str) and 0 < len(field) <= MAX_RECORD_KEY_LENGTH, (
            "A record key must be text of 1 to 64 characters."
        )
        assert field.strip(RECORD_KEY_CHARS) == "", (
            "A record key uses only a-z, 0-9, '.', '_' and '-'."
        )
        assert isinstance(value, str) and len(value) <= MAX_RECORD_VALUE_LENGTH, (
            "A record value must be text of at most 256 characters."
        )
        if value == "":
            current.pop(field, None)
        else:
            current[field] = value
        RecordChangedEvent({"name": key, "key": field, "value": value})
    assert len(current) <= MAX_RECORDS, "A name can hold at most 20 records."
    name_records[key, generations[key]] = current


# Manager functions

@export
def set_mint_price(price: int):
    assert_is_manager()
    require_price(price)
    mint_price.set(price)


@export
def set_forever_price(price: int):
    assert_is_manager()
    require_price(price)
    forever_price.set(price)


@export
def set_manager(new_manager: str):
    """Name a successor, who takes over with accept_manager_role."""
    assert_is_manager()
    require_account(new_manager)
    assert new_manager != ctx.caller, "This account is already the manager."
    pending_manager.set(new_manager)
    return new_manager


@export
def get_pending_manager():
    return pending_manager.get()


@export
def cancel_manager_handover():
    assert_is_manager()
    pending_manager.set(None)


# The successor has to accept, so a mistyped account cannot end up as the manager.
@export
def accept_manager_role():
    new_manager = pending_manager.get()
    assert new_manager is not None, "No manager handover is pending."
    assert ctx.caller == new_manager, "Only the pending manager can accept."
    manager.set(new_manager)
    pending_manager.set(None)
    return new_manager


@export
def set_contract_allowlist(contracts: list):
    assert_is_manager()
    contracts_allowlist.set(contracts)


@export
def set_registration_period(period: int):
    assert_is_manager()
    validate_lease_days(period)
    registration_period.set(period)


@export
def set_enabled(state: bool):
    assert_is_manager()
    enabled.set(state)
