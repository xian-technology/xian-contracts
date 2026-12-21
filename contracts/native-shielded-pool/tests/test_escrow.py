"""Exercise native currency and V2 rollback with deterministic verifier results."""

import hashlib
import json
from pathlib import Path

import pytest
from contracting.local import ContractingClient

from conftest import catalog_source

POOL = "con_native_shielded_pool"
SOURCE = catalog_source("native-shielded-pool", f"{POOL}.py")
CURRENCY = Path(__file__).resolve().parents[4] / "xian-configs/contracts/currency.s.py"
ALICE = "a1" * 32
BOB = "b2" * 32


@pytest.fixture
def record(chain):
    client, _, _ = chain

    def stage(action, outputs, serials=(), amount=0, recipient=None):
        data = {
            "action": action,
            "outputs": [
                {"note": f"note-{i}", "delivery": f"packet-{i}", "key_id": f"{i:064x}"}
                for i in outputs
            ],
            "serials": [f"{s:064x}" for s in serials],
            "amount_atoms": amount,
            "withdraw_to": recipient,
        }
        key = hashlib.sha256(json.dumps(data).encode()).hexdigest()
        client.raw_driver.set(f"con_verified_test_record.results:{key}", data)
        return key

    return stage


@pytest.fixture
def chain():
    # Only the verifier is doubled. The pool's ledger and the canonical currency
    # execute and roll back with the real V2 ContractingClient transaction.
    with ContractingClient() as client:
        client.flush()
        client.submit(
            CURRENCY.read_text(),
            name="currency",
            constructor_args={"initial_balances": {ALICE: 10}},
        )
        client.submit(
            """results = Hash()
@export
def verify(action: str, record: str):
    verified = results[record]
    assert action == verified['action'], 'Unexpected action.'
    return verified
""",
            name="con_verified_test_record",
        )
        source = SOURCE.read_text().replace("matrict.verify(", "con_verified_test_record.verify(")
        client.submit("import con_verified_test_record\n" + source, name=POOL)
        yield client, client.get_contract_proxy(POOL), client.get_contract_proxy("currency")


def test_deposit_payment_and_partial_withdrawal(chain, record):
    node, pool, currency = chain
    currency.approve(amount=1, to=POOL, signer=ALICE)
    pool.deposit(record=record("deposit", [1, 2], amount=100_000_000), signer=ALICE)
    for index, key in enumerate((1, 2)):
        assert node.raw_driver.get(f"{POOL}.used_keys:{key:064x}") is True
        assert node.raw_driver.get(f"{POOL}.deliveries:{index}") == {
            "output_index": index,
            "packet": f"packet-{key}",
        }
    assert currency.balance_of(address=ALICE) == 9
    assert currency.balance_of(address=POOL) == 1
    pool.pay(record=record("pay", [3, 4], [11, 12]), signer=BOB)
    assert node.raw_driver.get(f"{POOL}.note_count") == 4
    for index in (2, 3):
        assert node.raw_driver.get(f"{POOL}.deliveries:{index}")["output_index"] == index - 2
    assert node.raw_driver.get(f"{POOL}.serials:{11:064x}") is True
    assert currency.balance_of(address=POOL) == 1
    pool.withdraw(record=record("withdraw", [5], [13, 14], 25_000_000, BOB), signer=ALICE)
    assert str(currency.balance_of(address=BOB)) == "0.25"
    assert str(currency.balance_of(address=POOL)) == "0.75"
    assert node.raw_driver.get(f"{POOL}.note_count") == 5
    assert node.raw_driver.get(f"{POOL}.notes:4") == "note-5"
    assert node.raw_driver.get(f"{POOL}.deliveries:4") == {"output_index": 1, "packet": "packet-5"}
    assert node.raw_driver.get(f"{POOL}.notes:5") is None


def test_rollback_and_one_time_use(chain, record):
    node, pool, currency = chain
    deposit = record("deposit", [1, 2], amount=1)
    with pytest.raises(AssertionError):
        pool.deposit(record=deposit, signer=ALICE)
    assert node.raw_driver.get(f"{POOL}.note_count") == 0
    pool.deposit(record=record("deposit", [1, 2]), signer=ALICE)
    for payment in (record("pay", [3, 4], [11, 11]), record("pay", [3, 1], [11, 12])):
        with pytest.raises(AssertionError):
            pool.pay(record=payment, signer=BOB)
        assert node.raw_driver.get(f"{POOL}.serials:{11:064x}") is None
        assert node.raw_driver.get(f"{POOL}.used_keys:{3:064x}") is None
        assert node.raw_driver.get(f"{POOL}.note_count") == 2
    withdrawal = record("withdraw", [3], [11, 12], 100_000_000, BOB)
    with pytest.raises(AssertionError):
        pool.withdraw(record=withdrawal, signer=ALICE)
    assert node.raw_driver.get(f"{POOL}.serials:{11:064x}") is None
    assert node.raw_driver.get(f"{POOL}.note_count") == 2
    assert currency.balance_of(address=BOB) == 0
    payment = record("pay", [3, 4], [11, 12])
    pool.pay(record=payment, signer=BOB)
    with pytest.raises(AssertionError):
        pool.pay(record=record("pay", [5, 6], [11, 13]), signer=BOB)
    assert node.raw_driver.get(f"{POOL}.note_count") == 4
    assert node.raw_driver.get(f"{POOL}.serials:{13:064x}") is None


def test_exact_atom_and_escrow_boundaries(chain, record):
    node, pool, currency = chain
    currency.approve(amount=1, to=POOL, signer=ALICE)
    pool.deposit(record=record("deposit", [1, 2], amount=1), signer=ALICE)
    assert str(currency.balance_of(address=POOL)) == "0.00000001"
    assert node.raw_driver.get(f"{POOL}.escrow_atoms") == 1
    allowance = node.raw_driver.get(f"currency.approvals:{ALICE}:{POOL}")
    for amounts, outputs in ((1, [1, 3]), (2**63 - 1, [3, 4])):
        with pytest.raises(AssertionError):
            pool.deposit(record=record("deposit", outputs, amount=amounts), signer=ALICE)
        assert node.raw_driver.get(f"{POOL}.note_count") == 2
        assert node.raw_driver.get(f"{POOL}.escrow_atoms") == 1
        assert node.raw_driver.get(f"currency.approvals:{ALICE}:{POOL}") == allowance
        assert str(currency.balance_of(address=POOL)) == "0.00000001"
    currency.transfer(amount=1, to=POOL, signer=ALICE)
    with pytest.raises(AssertionError, match="Insufficient shielded backing"):
        pool.withdraw(record=record("withdraw", [3], [11, 12], 2, BOB), signer=BOB)
    pool.withdraw(record=record("withdraw", [3], [11, 12], 1, BOB), signer=BOB)
    assert str(currency.balance_of(address=BOB)) == "0.00000001"
    assert currency.balance_of(address=POOL) == 1
    assert node.raw_driver.get(f"{POOL}.escrow_atoms") == 0
    assert node.raw_driver.get(f"{POOL}.serial_count") == 2
    assert node.raw_driver.get(f"{POOL}.serial_index:0") == f"{11:064x}"
    assert node.raw_driver.get(f"{POOL}.serial_index:1") == f"{12:064x}"


def test_last_two_indices_and_last_escrow_atom_are_usable(chain, record):
    node, pool, currency = chain
    node.raw_driver.set(f"{POOL}.note_count", 2**32 - 2)
    node.raw_driver.set(f"{POOL}.escrow_atoms", 2**63 - 2)
    currency.approve(amount=1, to=POOL, signer=ALICE)
    pool.deposit(record=record("deposit", [1, 2], amount=1), signer=ALICE)
    assert node.raw_driver.get(f"{POOL}.notes:{2**32 - 1}") == "note-2"
    assert node.raw_driver.get(f"{POOL}.escrow_atoms") == 2**63 - 1
    with pytest.raises(AssertionError, match="Note index exhausted"):
        pool.deposit(record=record("deposit", [3, 4]), signer=ALICE)
    with pytest.raises(AssertionError, match="Insufficient shielded backing"):
        pool.withdraw(record=record("withdraw", [3], [11, 12], 0, BOB), signer=ALICE)
    assert node.raw_driver.get(f"{POOL}.serial_count") == 0


def test_disabled_chain_rejects_every_real_pool_entry_point():
    with ContractingClient() as client:
        client.flush()
        client.submit(
            CURRENCY.read_text(),
            name="currency",
            constructor_args={"initial_balances": {ALICE: 10}},
        )
        client.submit(SOURCE.read_text(), name=POOL)
        pool = client.get_contract_proxy(POOL)
        for action in (pool.deposit, pool.pay, pool.withdraw):
            with pytest.raises(RuntimeError, match="native XIAN pool is disabled"):
                action(record="AA==", signer=ALICE)
        assert client.raw_driver.get(f"{POOL}.note_count") == 0
        assert client.raw_driver.get(f"{POOL}.serial_count") == 0
        assert client.raw_driver.get(f"{POOL}.escrow_atoms") == 0
