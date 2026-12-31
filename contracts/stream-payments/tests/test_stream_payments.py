import unittest
from pathlib import Path

from contracting.local import ContractingClient
from xian_py.account_master import account_backup_from_master, create_account_master
from xian_py.hybrid import HybridWallet
from xian_runtime_types.decimal import ContractingDecimal
from xian_runtime_types.time import Datetime

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "src" / "con_stream_payments.py"

TOKEN_CODE = """
balances = Hash(default_value=decimal("0"))


@construct
def seed():
    balances[ctx.caller] = decimal("1000000")


@export
def transfer(amount: decimal, to: str):
    assert amount > 0, "Amount must be positive"
    assert balances[ctx.caller] >= amount, "Insufficient balance"
    balances[ctx.caller] -= amount
    balances[to] += amount


@export
def approve(amount: decimal, to: str):
    assert amount >= 0, "Amount must be non-negative"
    balances[ctx.caller, to] = amount


@export
def transfer_from(amount: decimal, to: str, main_account: str):
    assert amount > 0, "Amount must be positive"
    assert balances[main_account, ctx.caller] >= amount, "Insufficient allowance"
    assert balances[main_account] >= amount, "Insufficient balance"
    balances[main_account, ctx.caller] -= amount
    balances[main_account] -= amount
    balances[to] += amount


@export
def balance_of(address: str):
    return balances[address]
"""


def ts(year, month, day, hour=0, minute=0, second=0):
    return str(Datetime(year, month, day, hour, minute, second))


def diff_seconds(start: str, end: str):
    delta = parse_dt(end) - parse_dt(start)
    return delta.seconds


class TestStreamPayments(unittest.TestCase):
    def setUp(self):
        self.client = ContractingClient()
        self.client.flush()

        self.alice = "a" * 64
        self.bob = "b" * 64
        self.relayer = "r" * 64

        self.client.submit(TOKEN_CODE, name="con_token")
        with CONTRACT_PATH.open() as f:
            self.client.submit(f.read(), name="con_stream_payments")

        self.token = self.client.get_contract_proxy("con_token")
        self.streams = self.client.get_contract_proxy("con_stream_payments")

        self.token.transfer(amount=500000, to=self.alice, signer="sys")

    def tearDown(self):
        self.client.flush()

    def create_stream(self, *, begins, closes, rate, signer=None, created_at=None):
        total_seconds = diff_seconds(begins, closes)
        total_amount = ContractingDecimal(rate) * total_seconds
        signer = signer or self.alice
        self.token.approve(
            amount=total_amount,
            to="con_stream_payments",
            signer=signer,
        )
        return self.streams.create_stream(
            token_contract="con_token",
            receiver=self.bob,
            rate=rate,
            begins=begins,
            closes=closes,
            signer=signer,
            environment={"now": created_at or parse_dt(begins)},
        )

    def test_create_stream_escrows_full_budget(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)

        stream_id = self.create_stream(begins=begins, closes=closes, rate=2)

        self.assertEqual(self.token.balance_of(address=self.alice), 499980)
        self.assertEqual(
            self.token.balance_of(address="con_stream_payments"),
            20,
        )

        info = self.streams.stream_info(stream_id=stream_id)
        self.assertEqual(info["token"], "con_token")
        self.assertEqual(info["sender"], self.alice)
        self.assertEqual(info["receiver"], self.bob)
        self.assertEqual(info["status"], "active")
        self.assertEqual(info["deposit"], 20)
        self.assertEqual(info["claimed"], 0)

    def test_balance_stream_claims_only_accrued_amount(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)
        stream_id = self.create_stream(begins=begins, closes=closes, rate=2)

        claimed = self.streams.balance_stream(
            stream_id=stream_id,
            signer=self.bob,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 3)},
        )

        self.assertEqual(claimed, 6)
        self.assertEqual(self.token.balance_of(address=self.bob), 6)
        self.assertEqual(
            self.token.balance_of(address="con_stream_payments"),
            14,
        )
        self.assertEqual(
            self.streams.claimable_amount(
                stream_id=stream_id,
                environment={"now": Datetime(2026, 1, 1, 0, 0, 3)},
            ),
            0,
        )

    def test_multiday_claimable_amount_uses_full_elapsed_time(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 3, 0, 0, 0)
        stream_id = self.create_stream(begins=begins, closes=closes, rate=1)

        claimable = self.streams.claimable_amount(
            stream_id=stream_id,
            environment={"now": Datetime(2026, 1, 2, 12, 0, 0)},
        )

        self.assertEqual(claimable, 129600)

    def test_change_close_time_shortens_stream_and_refunds_sender(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)
        stream_id = self.create_stream(begins=begins, closes=closes, rate=2)

        new_close = self.streams.change_close_time(
            stream_id=stream_id,
            new_close_time=ts(2026, 1, 1, 0, 0, 5),
            signer=self.alice,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 3)},
        )

        self.assertEqual(new_close, ts(2026, 1, 1, 0, 0, 5))
        self.assertEqual(self.token.balance_of(address=self.alice), 499990)
        self.assertEqual(
            self.token.balance_of(address="con_stream_payments"),
            10,
        )

        self.streams.balance_finalize(
            stream_id=stream_id,
            signer=self.bob,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 5)},
        )

        self.assertEqual(self.token.balance_of(address=self.bob), 10)
        self.assertEqual(
            self.streams.stream_info(stream_id=stream_id)["status"],
            "finalized",
        )

    def test_sender_can_cancel_a_future_stream_and_recover_all_funding(self):
        begins = ts(2026, 1, 2)
        stream_id = self.create_stream(
            begins=begins,
            closes=ts(2026, 1, 2, second=10),
            rate=2,
            created_at=Datetime(2026, 1, 1),
        )
        before_start = {"now": Datetime(2026, 1, 1, 12)}
        with self.assertRaisesRegex(AssertionError, "has not closed"):
            self.streams.finalize_stream(
                stream_id=stream_id, signer=self.bob, environment=before_start
            )
        self.streams.close_balance_finalize(
            stream_id=stream_id,
            signer=self.alice,
            environment=before_start,
        )
        info = self.streams.stream_info(stream_id=stream_id)
        self.assertEqual(
            (info["status"], info["closes"], info["deposit"]), ("finalized", begins, 0)
        )
        self.assertEqual(self.token.balance_of(address=self.alice), 500000)
        self.assertEqual(self.token.balance_of(address="con_stream_payments"), 0)
        self.assertEqual(self.token.balance_of(address=self.bob), 0)

    def test_close_balance_finalize_settles_already_ended_stream(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)
        stream_id = self.create_stream(begins=begins, closes=closes, rate=2)

        self.streams.close_balance_finalize(
            stream_id=stream_id,
            signer=self.alice,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 12)},
        )

        info = self.streams.stream_info(stream_id=stream_id)
        self.assertEqual(info["closes"], closes)
        self.assertEqual(info["status"], "finalized")
        self.assertEqual(self.token.balance_of(address=self.bob), 20)
        self.assertEqual(self.token.balance_of(address="con_stream_payments"), 0)

    def test_sender_closes_a_running_stream_between_two_seconds(self):
        stream_id = self.create_stream(
            begins=ts(2026, 1, 1, 0, 0, 0), closes=ts(2026, 1, 1, 0, 0, 10), rate=2
        )
        balance = self.token.balance_of(address=self.alice)

        # Blocks have times with microseconds.
        self.streams.close_balance_finalize(
            stream_id=stream_id,
            signer=self.alice,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 4, 250000)},
        )

        self.assertEqual(self.streams.stream_info(stream_id=stream_id)["status"], "finalized")
        self.assertEqual(self.token.balance_of(address=self.bob), 8)
        self.assertEqual(self.token.balance_of(address=self.alice), balance + 12)

    def test_receiver_can_settle_at_the_exact_end_but_not_one_second_before(self):
        stream_id = self.create_stream(
            begins=ts(2026, 1, 1),
            closes=ts(2026, 1, 1, second=10),
            rate=2,
        )
        with self.assertRaisesRegex(AssertionError, "has not closed"):
            self.streams.balance_finalize(
                stream_id=stream_id,
                signer=self.bob,
                environment={"now": Datetime(2026, 1, 1, 0, 0, 9)},
            )
        self.assertEqual(self.token.balance_of(address=self.bob), 0)
        self.streams.balance_finalize(
            stream_id=stream_id,
            signer=self.bob,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 10)},
        )
        self.assertEqual(self.token.balance_of(address=self.bob), 20)
        self.assertEqual(self.streams.stream_info(stream_id=stream_id)["status"], "finalized")

    def test_change_close_time_preserves_ended_stream_budget(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)
        stream_id = self.create_stream(begins=begins, closes=closes, rate=2)

        effective_close = self.streams.change_close_time(
            stream_id=stream_id,
            new_close_time=closes,
            signer=self.alice,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 12)},
        )

        self.assertEqual(effective_close, closes)
        self.assertEqual(self.streams.stream_info(stream_id=stream_id)["deposit"], 20)
        self.assertEqual(self.token.balance_of(address="con_stream_payments"), 20)

    def test_forfeit_processed_after_close_pays_the_unclaimed_remainder(self):
        closes = ts(2026, 1, 1, second=10)
        stream_id = self.create_stream(begins=ts(2026, 1, 1), closes=closes, rate=2)
        self.streams.balance_stream(
            stream_id=stream_id, signer=self.bob, environment={"now": Datetime(2026, 1, 1, 0, 0, 4)}
        )
        late = {"now": Datetime(2026, 1, 2)}
        self.streams.forfeit_stream(stream_id=stream_id, signer=self.bob, environment=late)
        info = self.streams.stream_info(stream_id=stream_id)
        self.assertEqual(
            (info["status"], info["closes"], info["claimed"]), ("forfeited", closes, 20)
        )
        self.assertEqual(self.token.balance_of(address=self.bob), 20)
        self.assertEqual(self.token.balance_of(address=self.alice), 499980)
        self.assertEqual(self.token.balance_of(address="con_stream_payments"), 0)
        with self.assertRaisesRegex(AssertionError, "not active"):
            self.streams.forfeit_stream(stream_id=stream_id, signer=self.bob, environment=late)

    def test_forfeit_stream_refunds_future_and_pays_accrued(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)
        stream_id = self.create_stream(begins=begins, closes=closes, rate=2)

        self.streams.forfeit_stream(
            stream_id=stream_id,
            signer=self.bob,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 4)},
        )

        self.assertEqual(self.token.balance_of(address=self.bob), 8)
        self.assertEqual(self.token.balance_of(address=self.alice), 499992)
        self.assertEqual(
            self.token.balance_of(address="con_stream_payments"),
            0,
        )
        self.assertEqual(
            self.streams.stream_info(stream_id=stream_id)["status"],
            "forfeited",
        )

    def signed_stream(self, balance=10, *, permit_fee=False):
        master = create_account_master("local", policy_version=2)
        wallet = HybridWallet(account_backup_from_master(master, "active"))
        owner = wallet.public_key
        currency = ROOT.parents[2] / "xian-configs/contracts/currency.s.py"
        source = currency.read_text()
        if permit_fee:
            # Keep the real signature check but charge the owner for redeeming the permit.
            source = source.replace(
                "permit_nonces[owner] = nonce + 1",
                "permit_nonces[owner] = nonce + 1\n    balances[owner] -= 1",
            )
        self.client.submit(
            source,
            name="currency",
            constructor_args={"initial_balances": {owner: balance}},
        )
        self.client.raw_driver.set("_accounts.policy", {"version": 2, "transition_chi": 4096})
        self.client.raw_driver.set("_accounts.records:" + owner, wallet.public_record)
        self.client.raw_driver.commit()

        begins = ts(2026, 1, 1)
        closes = ts(2026, 1, 1, 0, 0, 10)
        deadline = ts(2026, 1, 1, 1)
        proof = wallet.sign_permit(
            token_contract="currency",
            spender="con_stream_payments",
            amount="2.5",
            deadline=deadline,
            nonce=0,
            context=f"xian-stream-v1|{self.bob}|0.25|{begins}|{closes}",
        )
        return self.client.get_contract_proxy("currency"), dict(
            sender=owner,
            token_contract="currency",
            receiver=self.bob,
            rate=ContractingDecimal("0.250"),
            begins=begins,
            closes=closes,
            deadline=deadline,
            nonce=0,
            signature=proof,
            signer=self.relayer,
            environment={"now": Datetime(2026, 1, 1), "chain_id": "local"},
        )

    def test_account_permit_funds_escrow_once_without_prior_approval(self):
        token, args = self.signed_stream()
        owner = args["sender"]
        stream_id = self.streams.create_stream_from_permit(**args)
        self.assertEqual(self.streams.stream_info(stream_id=stream_id)["sender"], owner)
        self.assertEqual(token.balance_of(address="con_stream_payments"), ContractingDecimal("2.5"))
        self.assertEqual(token.approvals[owner, "con_stream_payments"], 0)
        self.assertEqual(token.permit_nonces[owner], 1)
        with self.assertRaisesRegex(AssertionError, "nonce"):
            self.streams.create_stream_from_permit(**args)

    def test_relay_cannot_charge_more_than_the_signed_budget(self):
        token, args = self.signed_stream(permit_fee=True)
        owner = args["sender"]
        with self.assertRaisesRegex(AssertionError, "exact escrow transfer"):
            self.streams.create_stream_from_permit(**args)
        self.assertEqual(token.balance_of(address=owner), 10)
        self.assertEqual(token.balance_of(address="con_stream_payments"), 0)
        self.assertIsNone(token.quick_read("permit_nonces", owner))
        self.assertIsNone(token.quick_read("approvals", owner, ["con_stream_payments"]))

    def test_relay_binds_receiver_and_schedule_even_for_the_same_budget(self):
        token, args = self.signed_stream()
        for change in (
            {"receiver": "other"},
            {"begins": ts(2026, 1, 2), "closes": ts(2026, 1, 2, 0, 0, 10)},
            {"rate": ContractingDecimal("0.5"), "closes": ts(2026, 1, 1, 0, 0, 5)},
            {"signature": "00" * 64},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(AssertionError, "Invalid account permit"),
            ):
                self.streams.create_stream_from_permit(**(args | change))
        self.assertIsNone(token.quick_read("permit_nonces", args["sender"]))
        self.assertEqual(token.balance_of(address="con_stream_payments"), 0)

    def test_failed_funding_rolls_back_permit(self):
        token, args = self.signed_stream(balance=1)
        with self.assertRaisesRegex(AssertionError, "Not enough coins"):
            self.streams.create_stream_from_permit(**args)
        self.assertIsNone(token.quick_read("permit_nonces", args["sender"]))
        self.assertIsNone(token.quick_read("approvals", args["sender"], ["con_stream_payments"]))
        token.quick_write("balances", args["sender"], 10)
        self.streams.create_stream_from_permit(**args)
        self.assertEqual(token.permit_nonces[args["sender"]], 1)

    def test_relay_requires_permit_support_even_with_existing_approval(self):
        self.token.approve(amount=10, to="con_stream_payments", signer=self.alice)
        with self.assertRaisesRegex(AssertionError, "XSC-002"):
            self.streams.create_stream_from_permit(
                sender=self.alice,
                token_contract="con_token",
                receiver=self.bob,
                rate=1,
                begins=ts(2026, 1, 1),
                closes=ts(2026, 1, 1, 0, 0, 10),
                deadline=ts(2026, 1, 1, 1),
                nonce=0,
                signature="",
                signer=self.relayer,
            )
        self.assertEqual(self.token.balance_of(address=self.alice), 500000)

    def test_duplicate_schedule_parameters_get_unique_stream_ids(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)

        self.token.approve(
            amount=40,
            to="con_stream_payments",
            signer=self.alice,
        )

        stream_one = self.streams.create_stream(
            token_contract="con_token",
            receiver=self.bob,
            rate=2,
            begins=begins,
            closes=closes,
            signer=self.alice,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 0)},
        )
        stream_two = self.streams.create_stream(
            token_contract="con_token",
            receiver=self.bob,
            rate=2,
            begins=begins,
            closes=closes,
            signer=self.alice,
            environment={"now": Datetime(2026, 1, 1, 0, 0, 0)},
        )

        self.assertNotEqual(stream_one, stream_two)
        self.assertEqual(
            self.streams.stream_info(stream_id=stream_two)["nonce"],
            1,
        )

    def test_change_close_time_rejects_extension(self):
        begins = ts(2026, 1, 1, 0, 0, 0)
        closes = ts(2026, 1, 1, 0, 0, 10)
        stream_id = self.create_stream(begins=begins, closes=closes, rate=2)

        with self.assertRaises(AssertionError):
            self.streams.change_close_time(
                stream_id=stream_id,
                new_close_time=ts(2026, 1, 1, 0, 0, 12),
                signer=self.alice,
                environment={"now": Datetime(2026, 1, 1, 0, 0, 3)},
            )


def parse_dt(value: str):
    year, month, day = value.split(" ")[0].split("-")
    hour, minute, second = value.split(" ")[1].split(":")
    return Datetime(
        int(year),
        int(month),
        int(day),
        int(hour),
        int(minute),
        int(second),
    )


if __name__ == "__main__":
    unittest.main()
