"""Standalone catalog tokens enforce the node's canonical public-key spelling."""

import os
from pathlib import Path

import pytest
from contracting.local import ContractingClient

ROOT = (
    Path(os.environ.get("XIAN_RECIPIENT_SOURCE_ROOT", Path(__file__).resolve().parents[1]))
    / "contracts"
)
BAD_RECIPIENT = "aB" * 32


@pytest.fixture
def token():
    client = ContractingClient()
    client.flush()
    source = ROOT / "reflection-token/src/con_reflection_token.py"
    client.submit(source.read_text(), name="con_token")
    proxy = client.get_contract_proxy("con_token")
    yield proxy
    client.flush()


@pytest.mark.parametrize("recipient", [BAD_RECIPIENT, " " + "ab" * 32])
def test_transfer_rejects_noncanonical_key_without_losing_tokens(token, recipient):
    before = token.balance_of(address="sys")
    with pytest.raises(AssertionError, match="canonical lowercase"):
        token.transfer(amount=10, to=recipient, signer="sys")
    assert token.balance_of(address="sys") == before
    assert token.balance_of(address=recipient) == 0


def test_delegated_transfer_preserves_approval_on_bad_recipient(token):
    token.approve(amount=10, to="con_spender", signer="sys")
    with pytest.raises(AssertionError, match="canonical lowercase"):
        token.transfer_from(amount=10, to=BAD_RECIPIENT, main_account="sys", signer="con_spender")
    assert token.approvals["sys", "con_spender"] == 10
    assert token.balance_of(address=BAD_RECIPIENT) == 0


@pytest.mark.parametrize("recipient", ["ab" * 32, "con_vault", "con_" + "A" * 60])
def test_transfer_keeps_canonical_keys_and_contract_names_usable(token, recipient):
    token.transfer(amount=10, to=recipient, signer="sys")
    assert token.balance_of(address=recipient) == 10
