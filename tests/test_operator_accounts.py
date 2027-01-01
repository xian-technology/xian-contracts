"""A mistyped operator key must be refused, because nobody could ever use it."""

from pathlib import Path

import pytest
from contracting.local import ContractingClient

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"
PACKAGES = ["profile-registry", "scheduled-actions", "turn-based-games", "weighted-lottery"]
WRONG_KEYS = ["AB" * 32, " " + "ab" * 32, "ab" * 32 + "\n", " \t"]


def submit(client, package, **constructor_args):
    name = "con_" + package.replace("-", "_")
    source = CONTRACTS / package / "src" / (name + ".py")
    client.submit(source.read_text(), name=name, constructor_args=constructor_args)
    return client.get_contract_proxy(name)


@pytest.mark.parametrize("operator", WRONG_KEYS)
@pytest.mark.parametrize("package", PACKAGES)
def test_operator_needs_a_canonical_key(tmp_path, package, operator):
    message = "canonical lowercase" if operator.strip() else "non-empty"
    entropy = CONTRACTS / "lottery-entropy" / "src" / "con_lottery_entropy.py"
    with ContractingClient(storage_home=tmp_path) as client:
        client.submit(entropy.read_text(), name="con_lottery_entropy")
        with pytest.raises(AssertionError, match=message):
            submit(client, package, operator=operator)
        contract = submit(client, package)
        with pytest.raises(AssertionError, match=message):
            contract.set_operator(operator=operator, signer="sys")

        contract.set_operator(operator="ab" * 32, signer="sys")
        contract.set_operator(operator="con_team", signer="ab" * 32)
