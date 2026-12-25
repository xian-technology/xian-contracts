"""Name lookups follow XSC-0006: what wallets, explorers and bots rely on."""

import os
from pathlib import Path

import pytest
from contracting.local import ContractingClient
from test_nameservice import TOKEN_CODE
from xian_runtime_types.time import Datetime

from conftest import catalog_source, checkpoint_time, deploy_time_checkpoints

START = {"now": Datetime(2026, 1, 1), "block_num": 100}
ACTIVE = {"now": Datetime(2026, 1, 2)}
EXPIRED = {"now": Datetime(2027, 1, 1), "block_num": 200}
AVATAR = "xsc005:con_pixels/Frame #7"
XIPS_ROOT = Path(
    os.environ.get("XIAN_XIPS_ROOT", Path(__file__).resolve().parents[4] / "xian-xips")
)


@pytest.fixture
def client(tmp_path):
    client = ContractingClient(storage_home=tmp_path)
    deploy_time_checkpoints(client)
    client.submit(TOKEN_CODE, name="currency")
    client.submit(
        catalog_source("nameservice", "con_nameservice.py").read_text(), name="con_nameservice"
    )
    money = client.get_contract_proxy("currency")
    for account in ("alice", "bob"):
        money.transfer(amount=100, to=account, signer="sys")
    yield client
    client.close()


@pytest.fixture
def ns(client):
    """Alice owns `alice` and `shop` until 2027-01-01."""
    ns = client.get_contract_proxy("con_nameservice")
    ns.set_enabled(state=True, signer="sys")
    for name in ("alice", "shop"):
        ns.mint_name(name=name, signer="alice", environment=START)
    checkpoint_time(client, height=101, now=START["now"])
    return ns


def events(call, **kwargs):
    result = call(return_full_output=True, **kwargs)
    assert result["status_code"] == 0, result["result"]
    return [
        (event["event"], event["data_indexed"] | event["data"])
        for event in result["events"]
        if event["contract"] == "con_nameservice"
    ]


def test_the_contract_passes_the_standard_checker(client, ns):
    source = XIPS_ROOT / "XSC006_name_resolution/XSC0006.py"
    client.submit(source.read_text(), name="con_xsc006")
    checker = client.get_contract_proxy("con_xsc006")
    assert checker.is_XSC006(contract="con_nameservice") is True
    assert checker.is_XSC006(contract="currency") is False


def test_every_owned_name_resolves_not_only_the_primary_one(ns):
    ns.set_primary_name(name="alice", signer="alice", environment=ACTIVE)
    for name in ("alice", "shop"):
        assert ns.resolve(name=name, environment=ACTIVE) == "alice"
        assert ns.owner_of(name=name, environment=ACTIVE) == "alice"
    assert ns.primary_name(address="alice", environment=ACTIVE) == "alice"

    ns.set_primary_name(name="shop", signer="alice", environment=ACTIVE)
    assert ns.primary_name(address="alice", environment=ACTIVE) == "shop"
    assert ns.resolve(name="alice", environment=ACTIVE) == "alice"


def test_every_function_accepts_a_name_in_any_letter_case(ns):
    ns.set_records(
        name="Alice", records={"url": "https://a.example"}, signer="alice", environment=ACTIVE
    )
    ns.set_primary_name(name="ALICE", signer="alice", environment=ACTIVE)
    assert ns.primary_name(address="alice", environment=ACTIVE) == "alice"
    assert ns.get_records(name="aLICE", environment=ACTIVE) == {"url": "https://a.example"}
    assert ns.expiry_of(name="ALICE", environment=ACTIVE) == Datetime(2027, 1, 1)
    ns.renew_name(name="ALICE", signer="alice", environment=ACTIVE | {"block_num": 102})
    ns.approve(name="ALICE", to="carol", signer="alice", environment=ACTIVE)
    ns.revoke_approval(name="Alice", to="carol", signer="alice", environment=ACTIVE)
    with pytest.raises(AssertionError, match="not approved"):
        ns.transfer_from(name="alice", to="carol", main_account="alice", environment=ACTIVE)
    ns.transfer(name="Alice", to="bob", signer="alice", environment=ACTIVE)
    assert ns.resolve(name="alice", environment=ACTIVE) == "bob"


# U+212A is the Kelvin sign, which lowercases to an ordinary "k".
@pytest.mark.parametrize(
    "name", ["", "ab", "a" * 33, "al ice", "al:ice", "al.ice", "al_ice", "аlice", "\u212aevin"]
)
def test_an_invalid_name_finds_nothing_and_cannot_be_registered(ns, name):
    ns.mint_name(name="kevin", signer="bob", environment=START | {"block_num": 102})
    for lookup in (ns.resolve, ns.owner_of, ns.expiry_of, ns.get_records):
        assert lookup(name=name, environment=ACTIVE) is None
    with pytest.raises(AssertionError, match="3 to 32"):
        ns.mint_name(name=name, signer="alice", environment=START | {"block_num": 102})


@pytest.mark.parametrize("name", ["abc", "a" * 32, "123"])
def test_names_at_the_length_limits_can_be_registered(ns, name):
    ns.mint_name(name=name, signer="bob", environment=START | {"block_num": 102})
    assert ns.resolve(name=name, environment=ACTIVE) == "bob"


def test_unknown_and_expired_names_find_nothing(ns):
    ns.set_primary_name(name="alice", signer="alice", environment=ACTIVE)
    ns.set_records(name="alice", records={"avatar": AVATAR}, signer="alice", environment=ACTIVE)
    for name, environment in (("nobody", ACTIVE), ("alice", EXPIRED)):
        for lookup in (ns.resolve, ns.owner_of, ns.expiry_of, ns.get_records):
            assert lookup(name=name, environment=environment) is None
    assert ns.primary_name(address="alice", environment=EXPIRED) is None
    assert ns.primary_name(address="nobody", environment=ACTIVE) is None


def test_the_owner_of_an_expired_name_can_no_longer_use_it(ns):
    for call, extra in (
        (ns.set_records, {"records": {"url": "https://a.example"}}),
        (ns.set_primary_name, {}),
        (ns.renew_name, {}),
        (ns.approve, {"to": "carol"}),
        (ns.revoke_approval, {"to": "carol"}),
        (ns.transfer, {"to": "carol"}),
    ):
        with pytest.raises(AssertionError, match="do not own"):
            call(name="alice", signer="alice", environment=EXPIRED, **extra)


def test_only_the_owner_changes_a_name(ns):
    for call, extra in (
        (ns.set_records, {"records": {"url": "https://b.example"}}),
        (ns.set_primary_name, {}),
        (ns.renew_name, {}),
        (ns.approve, {"to": "bob"}),
        (ns.revoke_approval, {"to": "bob"}),
        (ns.transfer, {"to": "bob"}),
    ):
        with pytest.raises(AssertionError, match="do not own"):
            call(name="alice", signer="bob", environment=ACTIVE, **extra)
    assert ns.resolve(name="alice", environment=ACTIVE) == "alice"


def test_records_change_one_by_one_and_empty_text_removes_one(ns):
    assert ns.get_records(name="alice", environment=ACTIVE) == {}
    ns.set_records(
        name="alice",
        records={"avatar": AVATAR, "url": "https://a.example"},
        signer="alice",
        environment=ACTIVE,
    )
    ns.set_records(
        name="alice",
        records={"avatar": "", "description": "Hi", "app.example": "1"},
        signer="alice",
        environment=ACTIVE,
    )
    assert ns.get_records(name="alice", environment=ACTIVE) == {
        "url": "https://a.example",
        "description": "Hi",
        "app.example": "1",
    }
    assert ns.get_records(name="shop", environment=ACTIVE) == {}


@pytest.mark.parametrize(
    "records",
    [
        {"": "x"},
        {"Avatar": "x"},
        {"a b": "x"},
        {"k" * 65: "x"},
        {"url": "x" * 257},
        {"url": 1},
        {"url": None},
    ],
)
def test_unusable_records_are_refused(ns, records):
    with pytest.raises(AssertionError, match="record"):
        ns.set_records(name="alice", records=records, signer="alice", environment=ACTIVE)
    assert ns.get_records(name="alice", environment=ACTIVE) == {}


def test_a_name_holds_at_most_twenty_records(ns):
    full = {f"key{index}": "x" for index in range(20)}
    ns.set_records(name="alice", records=full, signer="alice", environment=ACTIVE)
    with pytest.raises(AssertionError, match="at most 20 records"):
        ns.set_records(name="alice", records={"extra": "x"}, signer="alice", environment=ACTIVE)
    longest = {"key0": "", "k" * 64: "\U0001f600" * 256}
    ns.set_records(name="alice", records=longest, signer="alice", environment=ACTIVE)
    assert len(ns.get_records(name="alice", environment=ACTIVE)) == 20


def test_a_new_owner_starts_without_the_old_records(ns):
    ns.set_records(name="alice", records={"avatar": AVATAR}, signer="alice", environment=ACTIVE)
    ns.transfer(name="alice", to="bob", signer="alice", environment=ACTIVE)
    assert ns.get_records(name="alice", environment=ACTIVE) == {}
    ns.transfer(name="alice", to="alice", signer="bob", environment=ACTIVE)
    assert ns.get_records(name="alice", environment=ACTIVE) == {}


def test_a_new_registration_starts_without_the_old_records(ns):
    ns.set_records(name="alice", records={"avatar": AVATAR}, signer="alice", environment=ACTIVE)
    ns.mint_name(name="alice", signer="bob", environment=EXPIRED)
    assert ns.get_records(name="alice", environment=EXPIRED) == {}


def test_a_renewal_keeps_records_and_the_primary_name(client, ns):
    ns.set_records(name="alice", records={"avatar": AVATAR}, signer="alice", environment=ACTIVE)
    ns.set_primary_name(name="alice", signer="alice", environment=ACTIVE)
    ns.renew_name(name="alice", signer="alice", environment=ACTIVE | {"block_num": 102})
    checkpoint_time(client, height=103, now=ACTIVE["now"])
    assert ns.get_records(name="alice", environment=EXPIRED) == {"avatar": AVATAR}
    assert ns.primary_name(address="alice", environment=EXPIRED) == "alice"


def test_a_primary_name_does_not_come_back_with_the_name(ns):
    ns.set_primary_name(name="alice", signer="alice", environment=ACTIVE)
    ns.transfer(name="alice", to="bob", signer="alice", environment=ACTIVE)
    assert ns.primary_name(address="alice", environment=ACTIVE) is None
    assert ns.primary_name(address="bob", environment=ACTIVE) is None
    ns.transfer(name="alice", to="alice", signer="bob", environment=ACTIVE)
    assert ns.primary_name(address="alice", environment=ACTIVE) is None


def test_events_report_every_change_of_a_name(ns):
    later = ACTIVE | {"block_num": 102}
    assert events(ns.mint_name, name="Bobby", signer="bob", environment=later) == [
        ("NameRegistered", {"name": "bobby", "owner": "bob"})
    ]
    assert events(ns.renew_name, name="alice", signer="alice", environment=later) == [
        ("NameRenewed", {"name": "alice", "owner": "alice"})
    ]
    assert events(ns.set_primary_name, name="alice", signer="alice", environment=later) == [
        ("PrimaryNameChanged", {"address": "alice", "name": "alice"})
    ]
    assert events(
        ns.set_records,
        name="alice",
        records={"avatar": AVATAR, "url": ""},
        signer="alice",
        environment=later,
    ) == [
        ("RecordChanged", {"name": "alice", "key": "avatar", "value": AVATAR}),
        ("RecordChanged", {"name": "alice", "key": "url", "value": ""}),
    ]
    assert events(ns.transfer, name="alice", to="bob", signer="alice", environment=later) == [
        ("NameTransferred", {"name": "alice", "from": "alice", "to": "bob"})
    ]
    ns.approve(name="alice", to="carol", signer="bob", environment=later)
    assert events(
        ns.transfer_from,
        name="alice",
        to="carol",
        main_account="bob",
        signer="carol",
        environment=later,
    ) == [("NameTransferred", {"name": "alice", "from": "bob", "to": "carol"})]


def test_a_disabled_registry_sells_no_names(ns):
    ns.set_enabled(state=False, signer="sys")
    with pytest.raises(AssertionError, match="not enabled"):
        ns.mint_name(name="bobby", signer="bob", environment=START | {"block_num": 102})


def test_registration_and_renewal_pay_the_current_manager(client, ns):
    ns.set_mint_price(price=5, signer="sys")
    later = ACTIVE | {"block_num": 102}
    money = client.get_contract_proxy("currency")
    before = money.balance_of(address="sys")
    ns.set_manager(new_manager="treasury", signer="sys")
    ns.mint_name(name="bobby", signer="bob", environment=later)
    assert money.balance_of(address="sys") == before + 5
    ns.accept_manager_role(signer="treasury")
    ns.mint_name(name="bobby2", signer="bob", environment=later)
    ns.renew_name(name="alice", signer="alice", environment=later)
    assert money.balance_of(address="treasury") == 10


def test_a_name_cannot_be_transferred_to_its_owner(ns):
    ns.set_records(name="alice", records={"avatar": AVATAR}, signer="alice", environment=ACTIVE)
    with pytest.raises(AssertionError, match="already owns"):
        ns.transfer(name="alice", to="alice", signer="alice", environment=ACTIVE)
    assert ns.get_records(name="alice", environment=ACTIVE) == {"avatar": AVATAR}
