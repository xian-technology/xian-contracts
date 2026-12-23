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


def test_a_given_manager_controls_the_registry_and_the_deployer_does_not(deploy):
    registry = deploy(manager_account=MANAGER, price=25, registration_open=True)
    assert registry.enabled.get() is True
    assert registry.mint_price.get() == 25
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
        ({"registration_open": "yes"}, "True or False"),
    ],
)
def test_a_setup_the_registry_could_not_run_with_is_refused(deploy, constructor_args, message):
    with pytest.raises(AssertionError, match=message):
        deploy(**constructor_args)
