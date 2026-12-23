import pytest
from contracting.local import ContractingClient
from xian_runtime_types.time import Datetime

from conftest import catalog_source, checkpoint_time, deploy_time_checkpoints

START = Datetime(2026, 1, 1)
MATURE = Datetime(2027, 1, 1)
TOKEN = """
balances = Hash(default_value=0)
approvals = Hash(default_value=0)
fail_payout = Variable()

@construct
def seed():
    balances["alice"] = 1000
    balances["bob"] = 1000
    balances["con_actor"] = 1000
    fail_payout.set(False)

@export
def balance_of(address: str):
    return balances[address]

@export
def approve(amount: decimal, to: str):
    approvals[ctx.caller, to] = amount

@export
def transfer_from(amount: decimal, to: str, main_account: str):
    assert approvals[main_account, ctx.caller] >= amount
    assert balances[main_account] >= amount
    approvals[main_account, ctx.caller] -= amount
    balances[main_account] -= amount
    balances[to] += amount
    if main_account == "con_actor":
        actor = importlib.import_module(main_account)
        actor.on_receive(token=ctx.this)

@export
def set_failure(enabled: bool):
    assert ctx.caller == "sys"
    fail_payout.set(enabled)

@export
def transfer(amount: decimal, to: str):
    assert not fail_payout.get(), "Configured payout failure"
    assert balances[ctx.caller] >= amount, "Insufficient token custody"
    balances[ctx.caller] -= amount
    balances[to] += amount
    if to == "con_actor":
        actor = importlib.import_module(to)
        actor.on_receive(token=ctx.this)
"""
ACTOR = """
import con_staking

callback_pool = Variable()
callback_token = Variable()
callback_action = Variable()
callback_armed = Variable()
callback_succeeded = Variable()

@construct
def seed():
    callback_armed.set(False)
    callback_succeeded.set(None)

@export
def create_pool(apy: int, entry_fee: int):
    return con_staking.create_pool(
        stake_token="con_principal", reward_token="con_reward", apy=apy,
        lock_duration=31536000, max_positions=10, stake_amount=100,
        entry_fee_amount=entry_fee, entry_fee_token="con_fee")

@export
def deposit_rewards(pool_id: str):
    token = importlib.import_module("con_reward")
    token.approve(amount=100, to="con_staking")
    con_staking.deposit_rewards(pool_id=pool_id, amount=100)

@export
def stake(pool_id: str):
    token = importlib.import_module("con_principal")
    token.approve(amount=100, to="con_staking")
    con_staking.stake(pool_id=pool_id)

def settle(pool_id: str, action: str):
    if action == "unstake":
        con_staking.unstake(pool_id=pool_id)
    elif action == "activate":
        con_staking.activate_stake(pool_id=pool_id, staker=ctx.this)
    elif action == "rewards":
        con_staking.withdraw_unreserved_rewards(pool_id=pool_id)
    else:
        con_staking.withdraw_creator_fees(pool_id=pool_id)

@export
def withdraw(pool_id: str, action: str, token: str):
    callback_pool.set(pool_id)
    callback_token.set(token)
    callback_action.set(action)
    callback_armed.set(True)
    callback_succeeded.set(None)
    settle(pool_id, action)
    return callback_succeeded.get()

@export
def withdraw_with_activation_callback(pool_id: str, token: str):
    callback_pool.set(pool_id)
    callback_token.set(token)
    callback_action.set("activate")
    callback_armed.set(True)
    con_staking.unstake(pool_id=pool_id)

@export
def deposit_with_withdrawal_callback(pool_id: str):
    callback_pool.set(pool_id)
    callback_token.set("con_reward")
    callback_action.set("rewards")
    callback_armed.set(True)
    deposit_rewards(pool_id)

@export
def fund_both(pool_id: str, rewards_first: bool):
    callback_pool.set(pool_id)
    callback_armed.set(True)
    if rewards_first:
        callback_token.set("con_reward")
        callback_action.set("stake")
        deposit_rewards(pool_id)
    else:
        callback_token.set("con_principal")
        callback_action.set("deposit")
        stake(pool_id)

@export
def on_receive(token: str):
    if callback_armed.get() and token == callback_token.get():
        callback_armed.set(False)
        callback_succeeded.set(True)
        if callback_action.get() == "deposit":
            deposit_rewards(callback_pool.get())
        elif callback_action.get() == "stake":
            stake(callback_pool.get())
        else:
            settle(callback_pool.get(), callback_action.get())
"""


@pytest.fixture
def system(tmp_path):
    client = ContractingClient(storage_home=tmp_path)
    deploy_time_checkpoints(client)
    client.submit(
        catalog_source("staking", "con_staking.py").read_text(),
        name="con_staking",
    )
    for name in ["con_principal", "con_reward", "con_fee"]:
        client.submit(TOKEN, name=name)
    client.submit(ACTOR, name="con_actor")
    return client


def contract(client, name):
    return client.get_contract_proxy(name)


def token_balance(client, token, account):
    return contract(client, token).balance_of(address=account)


def pool(client, pool_id):
    return contract(client, "con_staking").get_pool_info(pool_id=pool_id)


def create_pools(client, *, apy, entry_fee=0):
    actor = contract(client, "con_actor")
    return [
        actor.create_pool(apy=apy, entry_fee=entry_fee, environment={"now": START})
        for _ in range(2)
    ]


def external_stake(client, pool_id, signer, height=100):
    for token in ["con_principal", "con_fee"]:
        contract(client, token).approve(amount=100, to="con_staking", signer=signer)
    contract(client, "con_staking").stake(
        pool_id=pool_id, signer=signer, environment={"now": START, "block_num": height}
    )


def funded_positions(client):
    actor = contract(client, "con_actor")
    pools = create_pools(client, apy=100)
    for pool_id in pools:
        actor.deposit_rewards(pool_id=pool_id, environment={"now": START, "block_num": 2})
    actor.stake(pool_id=pools[0], environment={"now": START, "block_num": 100})
    external_stake(client, pools[1], "alice")
    checkpoint_time(client, height=101, now=START)
    return pools


@pytest.mark.parametrize("callback_token", ["con_principal", "con_reward"])
def test_position_settles_once_during_token_callback(system, callback_token):
    first, second = funded_positions(system)
    actor = contract(system, "con_actor")
    staking = contract(system, "con_staking")
    before = {
        token: token_balance(system, token, "con_actor")
        for token in ["con_principal", "con_reward"]
    }
    before_pool = pool(system, first)
    try:
        actor.withdraw(
            pool_id=first, action="unstake", token=callback_token, environment={"now": MATURE}
        )
    except AssertionError as error:
        assert "Not staking in this pool" in str(error)
        assert pool(system, first) == before_pool
        for token in before:
            assert token_balance(system, token, "con_actor") == before[token]
            assert token_balance(system, token, "con_staking") == 200
            assert staking.get_token_liability(token_contract=token)["total"] == 200
        assert staking.get_stake_info(pool_id=first, staker="con_actor")["amount"] == 100
        actor.withdraw(pool_id=first, action="unstake", token="none", environment={"now": MATURE})

    for token in before:
        assert token_balance(system, token, "con_actor") == before[token] + 100
        assert token_balance(system, token, "con_staking") == 100
        assert staking.get_token_liability(token_contract=token)["total"] == 100
    assert pool(system, first)["stats"]["current_positions"] == 0
    assert pool(system, first)["stats"]["total_staked"] == 0
    assert pool(system, first)["config"]["total_rewards_paid"] == 100
    assert pool(system, first)["config"]["total_rewards_reserved"] == 0
    assert pool(system, second)["stats"]["current_positions"] == 1
    assert pool(system, second)["stats"]["total_staked"] == 100
    staking.unstake(pool_id=second, signer="alice", environment={"now": MATURE})
    assert pool(system, second)["stats"]["total_staked"] == 0
    for token in before:
        assert staking.get_token_liability(token_contract=token)["total"] == 0
        assert token_balance(system, token, "con_staking") == 0


def creator_funds(client):
    first, second = create_pools(client, apy=0, entry_fee=10)
    for index, (pool_id, signer) in enumerate([(first, "alice"), (second, "bob")]):
        external_stake(client, pool_id, signer, height=100 + index * 2)
        checkpoint_time(client, height=101 + index * 2, now=START)
        contract(client, "con_staking").unstake(
            pool_id=pool_id, signer=signer, environment={"now": START, "block_num": 100}
        )
    return first, second


@pytest.mark.parametrize("callback_token", ["con_fee", "con_principal"])
def test_creator_fees_and_penalties_settle_once_during_callback(system, callback_token):
    first, second = creator_funds(system)
    actor = contract(system, "con_actor")
    staking = contract(system, "con_staking")
    before = {
        token: token_balance(system, token, "con_actor") for token in ["con_fee", "con_principal"]
    }
    actor.withdraw(pool_id=first, action="fees", token=callback_token)

    for token in before:
        assert token_balance(system, token, "con_actor") == before[token] + 10
        assert token_balance(system, token, "con_staking") == 10
        assert staking.get_token_liability(token_contract=token)["creator"] == 10
    for field in ["creator_fees_collected", "creator_penalties_collected"]:
        assert pool(system, first)["config"][field] == 0
        assert pool(system, second)["config"][field] == 10
    actor.withdraw(pool_id=second, action="fees", token="none")
    for token in before:
        assert token_balance(system, token, "con_staking") == 0
        assert staking.get_token_liability(token_contract=token)["creator"] == 0


@pytest.mark.parametrize(
    ("action", "failing_token"),
    [
        ("unstake", "con_principal"),
        ("unstake", "con_reward"),
        ("fees", "con_fee"),
        ("fees", "con_principal"),
    ],
)
def test_failed_payout_restores_entire_settlement(system, action, failing_token):
    first, second = funded_positions(system) if action == "unstake" else creator_funds(system)
    actor = contract(system, "con_actor")
    staking = contract(system, "con_staking")
    before_pool = [pool(system, first), pool(system, second)]
    tokens = ["con_principal", "con_reward", "con_fee"]
    before_balances = {
        (token, account): token_balance(system, token, account)
        for token in tokens
        for account in ["con_actor", "con_staking"]
    }
    before_liabilities = {
        token: staking.get_token_liability(token_contract=token) for token in tokens
    }
    contract(system, failing_token).set_failure(enabled=True, signer="sys")
    with pytest.raises(AssertionError, match="Configured payout failure"):
        actor.withdraw(pool_id=first, action=action, token="none", environment={"now": MATURE})

    assert [pool(system, first), pool(system, second)] == before_pool
    for (token, account), value in before_balances.items():
        assert token_balance(system, token, account) == value
    for token, value in before_liabilities.items():
        assert staking.get_token_liability(token_contract=token) == value
    if action == "unstake":
        assert staking.get_stake_info(pool_id=first, staker="con_actor")["amount"] == 100
    contract(system, failing_token).set_failure(enabled=False, signer="sys")
    actor.withdraw(pool_id=first, action=action, token="none", environment={"now": MATURE})


def test_activation_callback_cannot_recreate_or_reage_a_settled_position(system):
    first, _ = funded_positions(system)
    actor = contract(system, "con_actor")
    staking = contract(system, "con_staking")
    before = pool(system, first)
    balances = {
        token: token_balance(system, token, "con_actor")
        for token in ["con_principal", "con_reward"]
    }
    with pytest.raises(AssertionError, match="Stake not found"):
        actor.withdraw_with_activation_callback(
            pool_id=first, token="con_principal", environment={"now": MATURE, "block_num": 102}
        )
    assert pool(system, first) == before
    assert staking.get_stake_info(pool_id=first, staker="con_actor")["amount"] == 100
    for token, value in balances.items():
        assert token_balance(system, token, "con_actor") == value
    actor.withdraw(pool_id=first, action="unstake", token="none", environment={"now": MATURE})
    with pytest.raises(AssertionError, match="Stake not found"):
        staking.activate_stake(
            pool_id=first,
            staker="con_actor",
            signer="alice",
            environment={"now": MATURE, "block_num": 103},
        )


@pytest.mark.parametrize("rewards_first", [False, True])
def test_pool_preserves_both_credits_when_funding_transfers_notify_sender(system, rewards_first):
    actor = contract(system, "con_actor")
    first, _ = create_pools(system, apy=100)
    actor.deposit_rewards(pool_id=first, environment={"now": START, "block_num": 2})
    actor.fund_both(
        pool_id=first, rewards_first=rewards_first, environment={"now": START, "block_num": 3}
    )
    funding = pool(system, first)
    assert token_balance(system, "con_reward", "con_staking") == 200
    assert token_balance(system, "con_principal", "con_staking") == 100
    assert funding["stats"]["current_positions"] == 1
    assert funding["config"]["total_rewards_deposited"] == 200
    assert funding["config"]["total_rewards_reserved"] == 100

    external_stake(system, first, "alice", height=4)
    checkpoint_time(system, height=5, now=START)
    actor.withdraw(pool_id=first, action="unstake", token="none", environment={"now": MATURE})
    staking = contract(system, "con_staking")
    staking.unstake(pool_id=first, signer="alice", environment={"now": MATURE})
    assert pool(system, first)["config"]["total_rewards_paid"] == 200
    assert pool(system, first)["config"]["total_rewards_reserved"] == 0
    assert staking.get_token_liability(token_contract="con_reward")["total"] == 0


def reward_custody(client, pool_ids):
    staking = contract(client, "con_staking")
    return (
        [pool(client, pool_id) for pool_id in pool_ids],
        token_balance(client, "con_reward", "con_staking"),
        token_balance(client, "con_reward", "con_actor"),
        staking.get_token_liability(token_contract="con_reward"),
    )


def test_creator_takes_back_only_rewards_that_no_position_reserved(system):
    first, second = funded_positions(system)
    actor = contract(system, "con_actor")
    staking = contract(system, "con_staking")
    for pool_id in (first, first, second):
        actor.deposit_rewards(pool_id=pool_id, environment={"now": START, "block_num": 102})
    before = token_balance(system, "con_reward", "con_actor")

    # Each position reserved 100. The first pool has 200 to spare, the second 100.
    actor.withdraw(pool_id=first, action="rewards", token="none")
    assert token_balance(system, "con_reward", "con_actor") == before + 200
    assert staking.get_token_liability(token_contract="con_reward")["rewards"] == 300
    with pytest.raises(AssertionError, match="No unreserved rewards"):
        actor.withdraw(pool_id=first, action="rewards", token="none")

    mature = {"now": MATURE, "block_num": 200}
    actor.withdraw(pool_id=first, action="unstake", token="none", environment=mature)
    alice = token_balance(system, "con_reward", "alice")
    staking.unstake(pool_id=second, signer="alice", environment=mature)
    assert token_balance(system, "con_reward", "alice") == alice + 100
    actor.withdraw(pool_id=second, action="rewards", token="none")
    assert token_balance(system, "con_reward", "con_staking") == 0
    assert staking.get_token_liability(token_contract="con_reward")["total"] == 0


def test_creator_takes_back_what_an_early_leaver_did_not_earn(system):
    first, second = funded_positions(system)
    actor = contract(system, "con_actor")
    before = token_balance(system, "con_reward", "con_actor")
    leave = {"now": START, "block_num": 102}

    actor.withdraw(pool_id=first, action="unstake", token="none", environment=leave)
    actor.withdraw(pool_id=first, action="rewards", token="none")

    assert token_balance(system, "con_reward", "con_actor") == before + 100
    assert token_balance(system, "con_reward", "con_staking") == 100
    with pytest.raises(AssertionError, match="Insufficient reward funding"):
        external_stake(system, first, "bob", height=103)
    actor.deposit_rewards(pool_id=first, environment={"now": START, "block_num": 103})
    external_stake(system, first, "bob", height=104)


def test_unreserved_rewards_belong_to_the_pool_creator(system):
    first, second = funded_positions(system)
    contract(system, "con_actor").deposit_rewards(
        pool_id=first, environment={"now": START, "block_num": 102}
    )
    staking = contract(system, "con_staking")
    for signer in ("alice", "sys"):
        with pytest.raises(AssertionError, match="Only pool creator"):
            staking.withdraw_unreserved_rewards(pool_id=first, signer=signer)
    with pytest.raises(AssertionError, match="Pool does not exist"):
        staking.withdraw_unreserved_rewards(pool_id="99", signer="alice")


def test_token_callbacks_cannot_withdraw_rewards_twice_or_during_funding(system):
    pool_ids = funded_positions(system)
    actor = contract(system, "con_actor")
    actor.deposit_rewards(pool_id=pool_ids[0], environment={"now": START, "block_num": 102})
    before = reward_custody(system, pool_ids)

    with pytest.raises(AssertionError, match="No unreserved rewards"):
        actor.withdraw(pool_id=pool_ids[0], action="rewards", token="con_reward")
    assert reward_custody(system, pool_ids) == before
    with pytest.raises(AssertionError, match="exact token transfer"):
        actor.deposit_with_withdrawal_callback(
            pool_id=pool_ids[0], environment={"now": START, "block_num": 102}
        )
    assert reward_custody(system, pool_ids) == before
    contract(system, "con_reward").set_failure(enabled=True, signer="sys")
    with pytest.raises(AssertionError, match="Configured payout failure"):
        actor.withdraw(pool_id=pool_ids[0], action="rewards", token="none")
    assert reward_custody(system, pool_ids) == before
