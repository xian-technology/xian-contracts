"""A network can deploy the registry in its genesis block, where the system deploys it."""

import os
from pathlib import Path

import pytest
from contracting.local import ContractingClient

from conftest import deploy_time_checkpoints

ROOT = (
    Path(os.environ["XIAN_RECIPIENT_SOURCE_ROOT"]) / "contracts" / "nameservice"
    if "XIAN_RECIPIENT_SOURCE_ROOT" in os.environ
    else Path(__file__).absolute().parents[1]
)
SOURCE = (ROOT / "src" / "con_nameservice.py").read_text()
MANAGER = "a" * 64
DEPLOYER = "b" * 64
SUCCESSOR = "c" * 64
STRANGER = "d" * 64


@pytest.fixture
def deploy(tmp_path):
    client = ContractingClient(storage_home=tmp_path)
    client.flush()
    deploy_time_checkpoints(client)
    client.submit("@export\ndef balance_of(address: str):\n    return 0\n", name="currency")

    def run(**constructor_args):
        client.submit(
            SOURCE,
            name="con_nameservice",
            constructor_args=constructor_args,
            signer=DEPLOYER,
        )
        return client.get_contract_proxy("con_nameservice")

    yield run
    client.flush()


def test_the_deployer_manages_a_closed_registry_by_default(deploy):
    registry = deploy()
    assert registry.manager.get() == DEPLOYER
    assert registry.enabled.get() is False
    assert registry.mint_price.get() == 1
    assert registry.forever_price.get() == 20


def test_a_given_manager_controls_the_registry_and_the_deployer_does_not(deploy):
    registry = deploy(manager_account=MANAGER, price=25, price_forever=300, registration_open=True)
    assert registry.enabled.get() is True
    assert registry.mint_price.get() == 25
    assert registry.forever_price.get() == 300
    with pytest.raises(AssertionError, match="not the manager"):
        registry.set_enabled(state=False, signer=DEPLOYER)
    registry.set_enabled(state=False, signer=MANAGER)
    assert registry.enabled.get() is False


@pytest.mark.parametrize(
    ("constructor_args", "message"),
    [
        ({"manager_account": "A" * 64}, "canonical lowercase"),
        ({"manager_account": ""}, "non-empty"),
        ({"price": 0}, "price must be positive"),
        ({"price": 10**61}, "price must be positive"),
        ({"price_forever": 0}, "price must be positive"),
        ({"registration_open": "yes"}, "True or False"),
    ],
)
def test_a_setup_the_registry_could_not_run_with_is_refused(deploy, constructor_args, message):
    with pytest.raises(AssertionError, match=message):
        deploy(**constructor_args)


def manages(registry, account):
    """Whether this account can use a manager function."""
    try:
        registry.set_mint_price(price=7, signer=account)
    except AssertionError as error:
        assert "not the manager" in str(error)
        return False
    return True


def test_the_manager_hands_over_once_the_successor_accepts(deploy):
    registry = deploy(manager_account=MANAGER)
    assert registry.set_manager(new_manager=SUCCESSOR, signer=MANAGER) == SUCCESSOR
    assert registry.get_pending_manager() == SUCCESSOR
    assert registry.manager.get() == MANAGER
    assert manages(registry, MANAGER) and not manages(registry, SUCCESSOR)

    assert registry.accept_manager_role(signer=SUCCESSOR) == SUCCESSOR

    assert registry.get_pending_manager() is None
    assert registry.manager.get() == SUCCESSOR
    assert manages(registry, SUCCESSOR) and not manages(registry, MANAGER)
    with pytest.raises(AssertionError, match="No manager handover"):
        registry.accept_manager_role(signer=SUCCESSOR)


def test_only_the_manager_starts_or_cancels_and_only_the_successor_accepts(deploy):
    registry = deploy(manager_account=MANAGER)
    with pytest.raises(AssertionError, match="not the manager"):
        registry.set_manager(new_manager=STRANGER, signer=STRANGER)
    with pytest.raises(AssertionError, match="No manager handover"):
        registry.accept_manager_role(signer=STRANGER)
    registry.set_manager(new_manager=SUCCESSOR, signer=MANAGER)
    for account in (STRANGER, MANAGER):
        with pytest.raises(AssertionError, match="Only the pending manager"):
            registry.accept_manager_role(signer=account)
    for account in (STRANGER, SUCCESSOR):
        with pytest.raises(AssertionError, match="not the manager"):
            registry.cancel_manager_handover(signer=account)
    assert registry.get_pending_manager() == SUCCESSOR
    assert registry.manager.get() == MANAGER


def test_the_manager_can_cancel_or_replace_a_handover(deploy):
    registry = deploy(manager_account=MANAGER)
    registry.set_manager(new_manager=STRANGER, signer=MANAGER)
    registry.set_manager(new_manager=SUCCESSOR, signer=MANAGER)
    with pytest.raises(AssertionError, match="Only the pending manager"):
        registry.accept_manager_role(signer=STRANGER)
    registry.cancel_manager_handover(signer=MANAGER)
    assert registry.get_pending_manager() is None
    with pytest.raises(AssertionError, match="No manager handover"):
        registry.accept_manager_role(signer=SUCCESSOR)
    assert manages(registry, MANAGER)


@pytest.mark.parametrize("account", ["", "C" * 64, " " + "c" * 64, MANAGER])
def test_a_successor_that_could_not_take_over_is_refused(deploy, account):
    registry = deploy(manager_account=MANAGER)
    with pytest.raises(AssertionError):
        registry.set_manager(new_manager=account, signer=MANAGER)
    assert registry.get_pending_manager() is None
