ZERO = decimal('0')
BURN_RATE = decimal('0.02')
REFLECTION_RATE = decimal('0.03')

BURN_ADDRESS = "0" * 64
MANAGED_METADATA_KEYS = ("operator", "total_supply")

balances = Hash(default_value=ZERO)  # Tokens, without rewards still to be credited
metadata = Hash()
excluded = Hash(default_value=False)
reward_supply = Variable(default_value=ZERO)  # Sum of the balances that earn rewards
reward_per_token = Variable(default_value=ZERO)  # All rewards so far, per earning token
credited_per_token = Hash(default_value=ZERO)  # reward_per_token at the last credit
approvals = Hash(default_value=ZERO)
operator = Variable()
fee_targets = Hash(default_value=False)


TransferEvent = LogEvent(
    'Transfer',
    {
        'from': {'type': str, 'idx': True},
        'to': {'type': str, 'idx': True},
        'amount': {'type': (int, decimal)},
        'transfer_amount': {'type': (int, decimal)},
        'burn_amount': {'type': (int, decimal)},
        'reflection_amount': {'type': (int, decimal)},
        'fee_applied': {'type': bool},
    },
)

ApproveEvent = LogEvent(
    'Approve',
    {
        'owner': {'type': str, 'idx': True},
        'spender': {'type': str, 'idx': True},
        'amount': {'type': (int, decimal)},
    },
)

RewardStatusChangedEvent = LogEvent(
    'RewardStatusChanged',
    {
        'address': {'type': str, 'idx': True},
        'excluded': {'type': bool},
        'balance': {'type': (int, decimal)},
    },
)

FeeTargetChangedEvent = LogEvent(
    'FeeTargetChanged',
    {
        'address': {'type': str, 'idx': True},
        'enabled': {'type': bool},
    },
)


def to_decimal(value):
    if value is None:
        return ZERO
    return decimal(value)


def require_address(name: str, address: str):
    assert isinstance(address, str) and address.strip() != "", name + " must be non-empty!"
    require_canonical_hex_account(address)


def current_operator():
    current = operator.get()
    if current is None or current == "":
        current = metadata["operator"]
    return current


def sync_allowance(owner: str, spender: str, amount):
    amount_value = to_decimal(amount)
    approvals[owner, spender] = amount_value


def get_allowance_value(owner: str, spender: str):
    return to_decimal(approvals[owner, spender])


def earned_rewards(address: str):
    """Rewards of an address that its balance does not contain yet."""
    if excluded[address]:
        return ZERO
    return balances[address] * (reward_per_token.get() - credited_per_token[address])


def change_balance(address: str, amount):
    """Credit the earned rewards of an address and add a signed token amount."""
    change = earned_rewards(address) + amount
    balance = balances[address] + change
    assert balance >= ZERO, 'Not enough coins to send!'
    balances[address] = balance
    if not excluded[address]:
        credited_per_token[address] = reward_per_token.get()
        reward_supply.set(reward_supply.get() + change)


def share_reward(amount):
    earning_supply = reward_supply.get()
    assert earning_supply > ZERO, 'Reflection fee requires a reward-eligible balance!'
    reward_per_token.set(reward_per_token.get() + amount / earning_supply)


def move_tokens(sender: str, recipient: str, amount, charge_fees: bool):
    amount_value = to_decimal(amount)
    assert amount_value > ZERO, 'Cannot send negative balances!'
    require_address("sender", sender)
    require_address("recipient", recipient)

    change_balance(sender, -amount_value)

    burn_amount = ZERO
    reflection_amount = ZERO
    transfer_amount = amount_value

    if charge_fees:
        burn_amount = amount_value * BURN_RATE
        reflection_amount = amount_value * REFLECTION_RATE
        transfer_amount = amount_value - burn_amount - reflection_amount

    change_balance(recipient, transfer_amount)

    if charge_fees:
        balances[BURN_ADDRESS] += burn_amount
        metadata["total_supply"] -= burn_amount
        if reflection_amount > ZERO:
            share_reward(reflection_amount)

    TransferEvent(
        {
            'from': sender,
            'to': recipient,
            'amount': amount_value,
            'transfer_amount': transfer_amount,
            'burn_amount': burn_amount,
            'reflection_amount': reflection_amount,
            'fee_applied': charge_fees,
        }
    )


def require_canonical_hex_account(account: str):
    key = account.strip()
    if len(key) != 64 or account == key.lower():
        return
    for character in key:
        if character not in "0123456789abcdefABCDEF":
            return
    assert False, "Hex account must be a canonical lowercase 64-hex key."


@construct
def seed():
    initial_supply = decimal('100000000')
    change_balance(ctx.caller, initial_supply)
    operator.set(ctx.caller)

    excluded[ctx.this] = True
    excluded[BURN_ADDRESS] = True

    metadata['token_name'] = "REFLECT TOKEN"
    metadata['token_symbol'] = "RFT"
    metadata['token_logo_url'] = ""
    metadata['token_logo_svg'] = ""
    metadata['token_website'] = ""
    metadata['operator'] = ctx.caller
    metadata['total_supply'] = initial_supply

    assert BURN_RATE >= ZERO and REFLECTION_RATE >= ZERO, 'Invalid fee rates'
    assert (
        BURN_RATE + REFLECTION_RATE <= decimal('1')
    ), 'Combined fee rate must be <= 100%'


@export
def change_metadata(key: str, value: Any):
    assert ctx.caller == current_operator(), 'Only operator can change metadata!'
    assert isinstance(key, str) and key != "", 'Metadata key must be non-empty!'
    assert key not in MANAGED_METADATA_KEYS, 'Managed metadata key!'
    metadata[key] = value


@export
def change_operator(new_operator: str):
    assert ctx.caller == current_operator(), 'Only operator can change operator!'
    require_address("new_operator", new_operator)
    operator.set(new_operator)
    metadata["operator"] = new_operator


@export
def get_metadata():
    return {
        "token_name": metadata["token_name"],
        "token_symbol": metadata["token_symbol"],
        "token_logo_url": metadata["token_logo_url"],
        "token_logo_svg": metadata["token_logo_svg"],
        "token_website": metadata["token_website"],
        "operator": metadata["operator"],
        "total_supply": metadata["total_supply"],
    }


@export
def transfer(amount: decimal, to: str):
    require_address("to", to)
    charge_fees = fee_targets[ctx.caller] or fee_targets[to]
    move_tokens(ctx.caller, to, amount, charge_fees)
    return f"Transferred {to_decimal(amount)}"


@export
def approve(amount: decimal, to: str):
    amount_value = to_decimal(amount)
    assert amount_value >= ZERO, 'Cannot approve negative balances!'
    require_address("to", to)
    sync_allowance(ctx.caller, to, amount_value)
    ApproveEvent(
        {
            'owner': ctx.caller,
            'spender': to,
            'amount': amount_value,
        }
    )
    return f"Approved {amount_value} for {to}"


@export
def transfer_from(amount: decimal, to: str, main_account: str):
    amount_value = to_decimal(amount)
    require_address("to", to)
    require_address("main_account", main_account)
    spender_allowance = get_allowance_value(main_account, ctx.caller)
    assert spender_allowance >= amount_value, 'Not enough coins approved!'

    sync_allowance(main_account, ctx.caller, spender_allowance - amount_value)

    charge_fees = (
        fee_targets[ctx.caller]
        or fee_targets[to]
        or fee_targets[main_account]
    )
    move_tokens(main_account, to, amount_value, charge_fees)
    return f"Sent {amount_value} to {to} from {main_account}"


@export
def balance_of(address: str):
    return balances[address] + earned_rewards(address)


@export
def allowance(owner: str, spender: str):
    require_address("owner", owner)
    require_address("spender", spender)
    return get_allowance_value(owner, spender)


@export
def get_total_supply():
    return metadata["total_supply"]


@export
def is_excluded_from_rewards(address: str):
    return excluded[address]


@export
def is_fee_target(address: str):
    return fee_targets[address]


@export
def exclude_from_rewards(address: str):
    assert ctx.caller == current_operator(), 'Only operator can exclude!'
    require_address("address", address)
    assert not excluded[address], 'Address already excluded!'

    change_balance(address, ZERO)
    token_amount = balances[address]
    reward_supply.set(reward_supply.get() - token_amount)
    excluded[address] = True

    RewardStatusChangedEvent(
        {
            'address': address,
            'excluded': True,
            'balance': token_amount,
        }
    )


@export
def include_in_rewards(address: str):
    assert ctx.caller == current_operator(), 'Only operator can include!'
    require_address("address", address)
    assert excluded[address], 'Address not excluded!'
    assert address != ctx.this, 'Contract balance must stay excluded!'
    assert address != BURN_ADDRESS, 'Burn address must stay excluded!'

    token_amount = balances[address]
    credited_per_token[address] = reward_per_token.get()  # No share of earlier rewards
    reward_supply.set(reward_supply.get() + token_amount)
    excluded[address] = False

    RewardStatusChangedEvent(
        {
            'address': address,
            'excluded': False,
            'balance': token_amount,
        }
    )


@export
def set_fee_target(address: str, enabled: bool):
    assert ctx.caller == current_operator(), 'Only operator can change fee targets!'
    require_address("address", address)
    fee_targets[address] = enabled
    FeeTargetChangedEvent({'address': address, 'enabled': enabled})
