"""A name can be bought for a period or forever."""

import pytest
from contracting.local import ContractingClient
from test_nameservice import TOKEN_CODE
from xian_runtime_types.time import Datetime

from conftest import catalog_source, checkpoint_time, deploy_time_checkpoints

START = Datetime(2026, 1, 1)
SOON = Datetime(2026, 6, 1)
CENTURIES_LATER = Datetime(2826, 1, 1)
YEAR, FOREVER = 3, 60


@pytest.fixture
def registry(tmp_path):
    client = ContractingClient(storage_home=tmp_path)
    deploy_time_checkpoints(client)
    client.submit(TOKEN_CODE, name="currency")
    client.submit(
        catalog_source("nameservice", "con_nameservice.py").read_text(),
        name="con_nameservice",
        constructor_args={"price": YEAR, "price_forever": FOREVER, "registration_open": True},
    )
    names = client.get_contract_proxy("con_nameservice")
    names.money = client.get_contract_proxy("currency")
    names.reach = lambda height, now: checkpoint_time(client, height=height, now=now)
    for actor in ("alice", "bob"):
        names.money.transfer(amount=100, to=actor, signer="sys")
    yield names
    client.close()


def at(now, height=100):
    return {"now": now, "block_num": height}


def balance(registry, account):
    return registry.money.balance_of(address=account)


def owner(registry, now=CENTURIES_LATER):
    return registry.owner_of(name="alice123", environment=at(now))


def test_a_name_bought_forever_never_ends_and_costs_its_price_once(registry):
    registry.mint_name(name="Alice123", forever=True, signer="alice", environment=at(START))
    assert balance(registry, "alice") == 100 - FOREVER
    assert registry.quick_read("permanent", "alice123") is True
    assert registry.expiry_of(name="alice123", environment=at(START)) is None
    assert owner(registry) == "alice"
    with pytest.raises(AssertionError, match="not expired"):
        registry.mint_name(name="alice123", signer="bob", environment=at(CENTURIES_LATER))
    for forever in (False, True):
        with pytest.raises(AssertionError, match="yours forever"):
            registry.renew_name(
                name="alice123", forever=forever, signer="alice", environment=at(SOON)
            )
    assert balance(registry, "alice") == 100 - FOREVER


def test_without_a_choice_a_name_is_bought_for_a_period(registry):
    registry.mint_name(name="alice123", signer="alice", environment=at(START))
    registry.reach(101, START)
    registry.renew_name(name="alice123", signer="alice", environment=at(START, 102))
    registry.reach(103, START)
    assert balance(registry, "alice") == 100 - 2 * YEAR
    assert not registry.quick_read("permanent", "alice123")
    assert registry.expiry_of(name="alice123", environment=at(SOON)) == Datetime(2028, 1, 1)
    assert owner(registry) is None


@pytest.mark.parametrize("started", [True, False], ids=["running", "about-to-start"])
def test_a_yearly_name_can_become_one_forever(registry, started):
    registry.mint_name(name="alice123", signer="alice", environment=at(START))
    if started:
        registry.reach(101, START)
    registry.set_records(
        name="alice123", records={"url": "x"}, signer="alice", environment=at(SOON)
    )
    with pytest.raises(AssertionError, match="do not own"):
        registry.renew_name(name="alice123", forever=True, signer="bob", environment=at(SOON))
    registry.renew_name(name="alice123", forever=True, signer="alice", environment=at(SOON))
    assert balance(registry, "alice") == 100 - YEAR - FOREVER
    assert registry.expiry_of(name="alice123", environment=at(SOON)) is None
    assert owner(registry) == "alice"
    assert registry.get_records(name="alice123", environment=at(CENTURIES_LATER)) == {"url": "x"}


def test_a_name_that_ended_can_be_bought_forever_by_somebody_else(registry):
    registry.mint_name(name="alice123", signer="alice", environment=at(START))
    registry.reach(101, START)
    late = Datetime(2027, 6, 1)
    with pytest.raises(AssertionError, match="do not own"):
        registry.renew_name(name="alice123", forever=True, signer="alice", environment=at(late))
    registry.mint_name(name="alice123", forever=True, signer="bob", environment=at(late))
    assert owner(registry) == "bob"


def test_a_name_stays_forever_with_its_new_owner(registry):
    registry.mint_name(name="alice123", forever=True, signer="alice", environment=at(START))
    registry.transfer(name="alice123", to="bob", signer="alice", environment=at(SOON))
    assert owner(registry) == "bob"
    with pytest.raises(AssertionError, match="yours forever"):
        registry.renew_name(name="alice123", signer="bob", environment=at(CENTURIES_LATER))


def test_a_name_forever_needs_the_money_for_it(registry):
    registry.set_forever_price(price=101, signer="sys")
    with pytest.raises(AssertionError, match="Insufficient balance"):
        registry.mint_name(name="alice123", forever=True, signer="alice", environment=at(START))
    assert owner(registry) is None
    assert balance(registry, "alice") == 100


def test_only_the_manager_sets_the_price_of_forever(registry):
    with pytest.raises(AssertionError, match="not the manager"):
        registry.set_forever_price(price=1, signer="alice")
    for price in (0, -1, 10**61):
        with pytest.raises(AssertionError, match="price must be positive"):
            registry.set_forever_price(price=price, signer="sys")
    registry.set_forever_price(price=7, signer="sys")
    registry.mint_name(name="alice123", forever=True, signer="alice", environment=at(START))
    assert balance(registry, "alice") == 93


@pytest.mark.parametrize("choice", ["false", 1, None])
def test_forever_is_a_yes_or_a_no(registry, choice):
    """A text such as "false" must not buy the expensive choice."""
    with pytest.raises((AssertionError, TypeError)):
        registry.mint_name(name="alice123", forever=choice, signer="alice", environment=at(START))
    registry.mint_name(name="alice123", signer="alice", environment=at(START))
    with pytest.raises((AssertionError, TypeError)):
        registry.renew_name(name="alice123", forever=choice, signer="alice", environment=at(START))
    assert balance(registry, "alice") == 100 - YEAR
