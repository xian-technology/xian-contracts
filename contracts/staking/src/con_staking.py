import time_checkpoints

# General Multi-Token Staking Contract
SECONDS_PER_YEAR = 31536000
MIN_LOCK_DURATION = 3600
MAX_LOCK_DURATION = 31536000
MAX_APY = 100.0
REWARD_MODEL = "annualized_v1"
TOKEN_INTERFACE = [
    importlib.Func("transfer", args=("amount", "to")),
    importlib.Func("transfer_from", args=("amount", "to", "main_account")),
    importlib.Func("balance_of", args=("address",)),
]

# State Variables
pools = Hash()
stakes = Hash()
pool_counter = Variable()
paused = Variable()
contract_owner = Variable()
pending_owner = Variable()
pool_stats = Hash()
principal_liabilities = Hash(default_value=0.0)
reward_liabilities = Hash(default_value=0.0)
creator_liabilities = Hash(default_value=0.0)

# Events
PoolCreatedEvent = LogEvent(
    "PoolCreated",
    {
        "pool_id": {"type": str, "idx": True},
        "creator": {"type": str, "idx": True},
        "stake_token": {"type": str, "idx": True},
        "reward_token": {"type": str},
        "apy": {"type": (int, decimal)},
        "lock_duration": {"type": int},
        "max_positions": {"type": int}
    }
)

StakeEvent = LogEvent(
    "Stake",
    {
        "pool_id": {"type": str, "idx": True},
        "staker": {"type": str, "idx": True},
        "amount": {"type": (int, decimal)},
        "entry_fee": {"type": (int, decimal)}
    }
)

UnstakeEvent = LogEvent(
    "Unstake",
    {
        "pool_id": {"type": str, "idx": True},
        "staker": {"type": str, "idx": True},
        "amount": {"type": (int, decimal)},
        "rewards": {"type": (int, decimal)},
        "penalty": {"type": (int, decimal)},
        "early": {"type": bool}
    }
)

@construct
def init():
    pool_counter.set(0)
    paused.set(False)
    contract_owner.set(ctx.caller)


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


def resolve_stake_time(stake_info):
    stake_info = stake_info.copy()
    if stake_info["start_time"] is None:
        stake_info["start_time"] = time_checkpoints.get_anchor(height=stake_info["created_block"])
    return stake_info


def elapsed_stake_seconds(stake_info):
    assert stake_info["start_time"] is not None, "Stake activation pending."
    return (now - stake_info["start_time"]).seconds


def annualized_reward(stake_amount, apy, lock_duration):
    return stake_amount * apy / 100.0 * lock_duration / SECONDS_PER_YEAR


def receive_tokens(token_contract: str, amount: decimal):
    assert importlib.enforce_interface(token_contract, TOKEN_INTERFACE), (
        "Funding token must export balance_of and satisfy the payout interface."
    )
    token = importlib.import_module(token_contract)
    balance_before = token.balance_of(address=ctx.this)
    sender_before = token.balance_of(address=ctx.caller)
    token.transfer_from(amount=amount, to=ctx.this, main_account=ctx.caller)
    assert (
        token.balance_of(address=ctx.this) == balance_before + amount
        and (token.balance_of(address=ctx.caller) or 0) == sender_before - amount
    ), "Staking requires an exact token transfer."


def pay_from_escrow(token_contract: str, amount: decimal, recipient: str):
    token = importlib.import_module(token_contract)
    escrow_before = token.balance_of(address=ctx.this) or 0
    recipient_before = token.balance_of(address=recipient) or 0
    token.transfer(amount=amount, to=recipient)
    assert (
        (token.balance_of(address=ctx.this) or 0) == escrow_before - amount
        and token.balance_of(address=recipient) == recipient_before + amount
    ), "Staking requires an exact escrow payout."


def max_reward_for_pool(pool):
    return annualized_reward(
        pool["stake_amount"],
        pool["apy"],
        pool["lock_duration"],
    )


def increase_principal_liability(token_contract, amount):
    if amount > 0.0:
        principal_liabilities[token_contract] = principal_liabilities[token_contract] + amount


def decrease_principal_liability(token_contract, amount):
    if amount <= 0.0:
        return
    current = principal_liabilities[token_contract]
    assert current >= amount, "Liability accounting underflow"
    principal_liabilities[token_contract] = current - amount


def increase_reward_liability(token_contract, amount):
    if amount > 0.0:
        reward_liabilities[token_contract] = reward_liabilities[token_contract] + amount


def decrease_reward_liability(token_contract, amount):
    if amount <= 0.0:
        return
    current = reward_liabilities[token_contract]
    assert current >= amount, "Liability accounting underflow"
    reward_liabilities[token_contract] = current - amount


def increase_creator_liability(token_contract, amount):
    if amount > 0.0:
        creator_liabilities[token_contract] = creator_liabilities[token_contract] + amount


def decrease_creator_liability(token_contract, amount):
    if amount <= 0.0:
        return
    current = creator_liabilities[token_contract]
    assert current >= amount, "Liability accounting underflow"
    creator_liabilities[token_contract] = current - amount


def total_liability_for_token(token_contract):
    return (
        principal_liabilities[token_contract]
        + reward_liabilities[token_contract]
        + creator_liabilities[token_contract]
    )

def available_rewards(pool):
    return (
        pool["total_rewards_deposited"]
        - pool["total_rewards_reserved"]
        - pool["total_rewards_paid"]
    )

@export
def create_pool(
    stake_token: str,
    reward_token: str,
    apy: decimal,
    lock_duration: int,
    max_positions: int,
    stake_amount: decimal,
    start_date: datetime.datetime = None,
    early_withdrawal_enabled: bool = True,
    penalty_rate: decimal = None,
    entry_fee_amount: decimal = None,
    entry_fee_token: str = None
):

    # Handle default values explicitly
    if penalty_rate is None:
        penalty_rate = 0.1
    if entry_fee_amount is None:
        entry_fee_amount = 0.0

    assert not paused.get(), "Contract is paused"
    assert apy >= 0.0 and apy <= MAX_APY, "APY must be between 0 and 100"
    assert lock_duration >= MIN_LOCK_DURATION, "Lock duration must be at least 3600 seconds"
    assert lock_duration <= MAX_LOCK_DURATION, "Lock duration must not exceed 31536000 seconds"
    assert max_positions > 0, "Max positions must be positive"
    assert stake_amount > 0.0, "Stake amount must be positive"
    assert penalty_rate >= 0.0 and penalty_rate <= 1.0, "Penalty rate must be 0-100%"
    
    if start_date is None:
        start_date = now
    else:
        assert start_date >= now, "Start date cannot be in the past"
    
    if entry_fee_amount > 0.0:
        assert entry_fee_token is not None, "Entry fee token must be specified"
    
    pool_id = str(pool_counter.get())
    pool_counter.set(pool_counter.get() + 1)
    
    pools[pool_id] = {
        "creator": ctx.caller,
        "stake_token": stake_token,
        "reward_token": reward_token,
        "apy": apy,
        "reward_model": REWARD_MODEL,
        "lock_duration": lock_duration,
        "max_positions": max_positions,
        "stake_amount": stake_amount,
        "start_date": start_date,
        "early_withdrawal_enabled": early_withdrawal_enabled,
        "penalty_rate": penalty_rate,
        "entry_fee_amount": entry_fee_amount,
        "entry_fee_token": entry_fee_token,
        "total_rewards_deposited": 0.0,
        "total_rewards_reserved": 0.0,
        "total_rewards_paid": 0.0,
        "creator_fees_collected": 0.0,
        "creator_penalties_collected": 0.0
    }
    
    pool_stats[pool_id] = {
        "total_staked": 0.0,
        "current_positions": 0
    }
    
    PoolCreatedEvent({
        "pool_id": pool_id,
        "creator": ctx.caller,
        "stake_token": stake_token,
        "reward_token": reward_token,
        "apy": apy,
        "lock_duration": lock_duration,
        "max_positions": max_positions
    })
    
    return pool_id

@export
def stake(pool_id: str):
    assert not paused.get(), "Contract is paused"
    
    pool = pools[pool_id]
    assert pool is not None, "Pool does not exist"
    
    stats = pool_stats[pool_id]
    
    assert now >= pool["start_date"], "Pool has not started yet"
    assert stats["current_positions"] < pool["max_positions"], "Pool is full"
    
    existing_stake = stakes[pool_id, ctx.caller]
    assert existing_stake is None, "Already staking in this pool"

    reserved_reward = max_reward_for_pool(pool)
    assert available_rewards(pool) >= reserved_reward, "Insufficient reward funding"
    
    anchor_height = request_time_anchor()

    # Reserve the position and its reward before token callbacks. A failed
    # transfer rolls these writes back with the rest of the transaction.
    entry_fee_paid = max(pool["entry_fee_amount"], 0.0)
    stakes[pool_id, ctx.caller] = {
        "amount": pool["stake_amount"],
        "created_block": anchor_height,
        "start_time": None,
        "reserved_reward": reserved_reward,
        "entry_fee_paid": entry_fee_paid
    }

    # Update stats
    stats["total_staked"] = stats["total_staked"] + pool["stake_amount"]
    stats["current_positions"] = stats["current_positions"] + 1
    pool_stats[pool_id] = stats

    pool["total_rewards_reserved"] = pool["total_rewards_reserved"] + reserved_reward
    pools[pool_id] = pool

    if entry_fee_paid > 0.0:
        fee_token = pool["entry_fee_token"]
        receive_tokens(fee_token, entry_fee_paid)
        increase_creator_liability(fee_token, entry_fee_paid)
        pool = pools[pool_id]
        pool["creator_fees_collected"] += entry_fee_paid
        pools[pool_id] = pool

    receive_tokens(pool["stake_token"], pool["stake_amount"])
    increase_principal_liability(pool["stake_token"], pool["stake_amount"])

    StakeEvent({
        "pool_id": pool_id,
        "staker": ctx.caller,
        "amount": pool["stake_amount"],
        "entry_fee": entry_fee_paid
    })

@export
def activate_stake(pool_id: str, staker: str):
    assert not paused.get(), "Contract is paused"
    stored = stakes[pool_id, staker]
    assert stored is not None, "Stake not found"
    if stored["start_time"] is not None:
        return stored
    assert block_num is not None and block_num > stored["created_block"], (
        "Stake activation requires a later block."
    )
    resolved = resolve_stake_time(stored)
    assert resolved["start_time"] is not None, "Stake activation pending."
    stakes[pool_id, staker] = resolved
    return resolved


@export
def unstake(pool_id: str):
    assert not paused.get(), "Contract is paused"
    
    pool = pools[pool_id]
    assert pool is not None, "Pool does not exist"
    
    stake_info = stakes[pool_id, ctx.caller]
    assert stake_info is not None, "Not staking in this pool"
    
    stats = pool_stats[pool_id]
    
    stake_info = resolve_stake_time(stake_info)
    time_staked = elapsed_stake_seconds(stake_info)
    
    # Calculate if early withdrawal
    is_early = time_staked < pool["lock_duration"]
    
    if is_early:
        assert pool["early_withdrawal_enabled"], "Early withdrawal not allowed"
    
    # On early withdrawal, truncate the prorated reward at the chain decimal scale.
    reserved_reward = stake_info["reserved_reward"]
    max_reward = reserved_reward
    
    if is_early:
        # Proportional rewards based on time staked
        reward_earned = max_reward * time_staked / pool["lock_duration"]
    else:
        reward_earned = max_reward

    assert reward_earned <= reserved_reward, "Reward exceeds reserved amount"
    
    # Calculate penalty
    penalty = 0.0
    if is_early and pool["penalty_rate"] > 0.0:
        time_remaining = pool["lock_duration"] - time_staked
        penalty_factor = time_remaining / pool["lock_duration"]
        penalty = stake_info["amount"] * pool["penalty_rate"] * penalty_factor
        
        # Track penalty for creator withdrawal
        pool["creator_penalties_collected"] = pool["creator_penalties_collected"] + penalty
    
    # Calculate final amounts
    stake_return = stake_info["amount"] - penalty
    
    # Complete settlement before calling a token that can call back into staking.
    decrease_principal_liability(pool["stake_token"], stake_info["amount"])
    increase_creator_liability(pool["stake_token"], penalty)
    if reward_earned > 0.0:
        decrease_reward_liability(pool["reward_token"], reward_earned)

    pool["total_rewards_reserved"] = pool["total_rewards_reserved"] - reserved_reward
    pool["total_rewards_paid"] = pool["total_rewards_paid"] + reward_earned
    pools[pool_id] = pool
    
    # Update stats
    stats["total_staked"] = stats["total_staked"] - stake_info["amount"]
    stats["current_positions"] = stats["current_positions"] - 1
    pool_stats[pool_id] = stats
    
    # Remove stake record
    stakes[pool_id, ctx.caller] = None

    # Transfer stake tokens back (minus penalty) and rewards.
    if stake_return > 0.0:
        pay_from_escrow(pool["stake_token"], stake_return, ctx.caller)
    if reward_earned > 0.0:
        pay_from_escrow(pool["reward_token"], reward_earned, ctx.caller)
    
    UnstakeEvent({
        "pool_id": pool_id,
        "staker": ctx.caller,
        "amount": stake_return,
        "rewards": reward_earned,
        "penalty": penalty,
        "early": is_early
    })

@export
def deposit_rewards(pool_id: str, amount: decimal):
    pool = pools[pool_id]
    assert pool is not None, "Pool does not exist"
    
    assert ctx.caller == pool["creator"], "Only pool creator can deposit rewards"
    assert amount > 0.0, "Amount must be positive"
    
    # Check the required platform keeper before accepting any new custody.
    request_time_anchor()
    # Transfer reward tokens to contract
    receive_tokens(pool["reward_token"], amount)
    increase_reward_liability(pool["reward_token"], amount)
    
    # Funding callbacks may have reserved rewards on this pool.
    pool = pools[pool_id]
    pool["total_rewards_deposited"] = pool["total_rewards_deposited"] + amount
    pools[pool_id] = pool

@export
def withdraw_unreserved_rewards(pool_id: str):
    pool = pools[pool_id]
    assert pool is not None, "Pool does not exist"
    assert ctx.caller == pool["creator"], "Only pool creator can withdraw rewards"

    # Every open position reserved its maximum reward, so no staker has a claim to the rest.
    amount = available_rewards(pool)
    assert amount > 0.0, "No unreserved rewards"

    # Settle before the token can call back into staking.
    pool["total_rewards_deposited"] = pool["total_rewards_deposited"] - amount
    pools[pool_id] = pool
    decrease_reward_liability(pool["reward_token"], amount)
    pay_from_escrow(pool["reward_token"], amount, ctx.caller)
    return amount

@export
def withdraw_creator_fees(pool_id: str):
    pool = pools[pool_id]
    assert pool is not None, "Pool does not exist"
    
    assert ctx.caller == pool["creator"], "Only pool creator can withdraw fees"
    
    total_fees = pool["creator_fees_collected"]
    total_penalties = pool["creator_penalties_collected"]
    
    # Clear both claims before either token can call back into this withdrawal.
    if total_fees > 0.0 and pool["entry_fee_token"] is not None:
        decrease_creator_liability(pool["entry_fee_token"], total_fees)
        pool["creator_fees_collected"] = 0.0
    if total_penalties > 0.0:
        decrease_creator_liability(pool["stake_token"], total_penalties)
        pool["creator_penalties_collected"] = 0.0
    pools[pool_id] = pool

    # Withdraw entry fees and penalties (in stake token).
    if total_fees > 0.0 and pool["entry_fee_token"] is not None:
        pay_from_escrow(pool["entry_fee_token"], total_fees, ctx.caller)
    if total_penalties > 0.0:
        pay_from_escrow(pool["stake_token"], total_penalties, ctx.caller)

@export
def get_pool_info(pool_id: str):
    pool_info = pools[pool_id]
    assert pool_info is not None, "Pool does not exist"
    
    stats = pool_stats[pool_id]
    
    return {
        "config": pool_info,
        "stats": stats
    }

@export
def get_stake_info(pool_id: str, staker: str):
    stake_info = stakes[pool_id, staker]
    assert stake_info is not None, "Stake not found"
    return resolve_stake_time(stake_info)

@export
def calculate_rewards(pool_id: str, staker: str):
    pool = pools[pool_id]
    assert pool is not None, "Pool does not exist"
    
    stake_info = stakes[pool_id, staker]
    assert stake_info is not None, "Not staking in this pool"
    
    stake_info = resolve_stake_time(stake_info)
    activation_pending = stake_info["start_time"] is None
    time_staked = 0
    if not activation_pending:
        time_staked = elapsed_stake_seconds(stake_info)
    is_early = time_staked < pool["lock_duration"]
    
    # Calculate potential rewards
    max_reward = stake_info["reserved_reward"]
    
    if is_early:
        current_reward = max_reward * time_staked / pool["lock_duration"]
    else:
        current_reward = max_reward
    
    # Calculate potential penalty
    penalty = 0.0
    if is_early and pool["penalty_rate"] > 0.0:
        time_remaining = pool["lock_duration"] - time_staked
        penalty_factor = time_remaining / pool["lock_duration"]
        penalty = stake_info["amount"] * pool["penalty_rate"] * penalty_factor
    
    return {
        "activation_pending": activation_pending,
        "current_reward": current_reward,
        "max_reward": max_reward,
        "potential_penalty": penalty,
        "time_staked": time_staked,
        "time_remaining": max(0, pool["lock_duration"] - time_staked),
        "is_early": is_early
    }

# Emergency functions (contract owner only)
@export
def transfer_ownership(new_owner: str):
    assert ctx.caller == contract_owner.get(), "Only contract owner can nominate a successor."
    assert isinstance(new_owner, str) and new_owner.strip() != "", "New owner must be non-empty."
    assert new_owner != ctx.caller, "New owner must differ from the current owner."
    pending_owner.set(new_owner)
    return new_owner


@export
def cancel_ownership_transfer():
    assert ctx.caller == contract_owner.get(), "Only contract owner can cancel the handoff."
    pending_owner.set(None)


@export
def accept_ownership():
    nominee = pending_owner.get()
    assert nominee is not None, "No pending ownership transfer."
    assert ctx.caller == nominee, "Only the pending owner can accept."
    contract_owner.set(nominee)
    pending_owner.set(None)
    return nominee


@export
def emergency_pause():
    assert ctx.caller == contract_owner.get(), "Only contract owner can pause"
    paused.set(True)

@export
def emergency_unpause():
    assert ctx.caller == contract_owner.get(), "Only contract owner can unpause"
    paused.set(False)

@export
def emergency_withdraw_token(token_contract: str, amount: decimal):
    assert ctx.caller == contract_owner.get(), "Only contract owner can emergency withdraw"
    assert paused.get(), "Contract must be paused for emergency withdrawal"
    assert amount > 0.0, "Amount must be positive"

    token = importlib.import_module(token_contract)
    balance = token.balance_of(address=ctx.this)
    recoverable = balance - total_liability_for_token(token_contract)
    assert recoverable >= amount, "Amount exceeds recoverable excess"
    pay_from_escrow(token_contract, amount, ctx.caller)


@export
def get_token_liability(token_contract: str):
    principal = principal_liabilities[token_contract]
    rewards = reward_liabilities[token_contract]
    creator = creator_liabilities[token_contract]
    return {
        "principal": principal,
        "rewards": rewards,
        "creator": creator,
        "total": principal + rewards + creator,
    }


@export
def get_recoverable_excess(token_contract: str):
    token = importlib.import_module(token_contract)
    recoverable = token.balance_of(address=ctx.this) - total_liability_for_token(token_contract)
    if recoverable < 0.0:
        return 0.0
    return recoverable

@export
def get_contract_status():
    return {
        "paused": paused.get(),
        "owner": contract_owner.get(),
        "pending_owner": pending_owner.get(),
        "total_pools": pool_counter.get(),
        "reward_model": REWARD_MODEL,
        "min_lock_duration": MIN_LOCK_DURATION,
        "max_lock_duration": MAX_LOCK_DURATION,
        "max_apy": MAX_APY,
    }
