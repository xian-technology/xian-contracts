import random
import unittest
from pathlib import Path

from contracting.local import ContractingClient
from xian_runtime_types.decimal import ContractingDecimal

from conftest import catalog_source

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = catalog_source("reflection-token", "con_reflection_token.py")
XSC001_PATH = ROOT.parent / "xsc001" / "src" / "con_xsc001.py"
INITIAL_SUPPLY = ContractingDecimal("100000000")
TOLERANCE = ContractingDecimal("0.00001")


class TestReflectionToken(unittest.TestCase):
    def setUp(self):
        self.client = ContractingClient()
        self.client.flush()

        with CONTRACT_PATH.open() as f:
            self.client.submit(f.read(), name="con_reflection_token")
        with XSC001_PATH.open() as f:
            self.client.submit(f.read(), name="con_xsc001")

        self.token = self.client.get_contract_proxy("con_reflection_token")
        self.standard = self.client.get_contract_proxy("con_xsc001")
        self.operator = "sys"
        self.alice = "a" * 64
        self.bob = "b" * 64
        self.dex = "con_pairs"
        self.burn = "0" * 64

    def tearDown(self):
        self.client.flush()

    def assertAmountEqual(self, actual, expected):
        actual_value = ContractingDecimal(str(actual))
        expected_value = ContractingDecimal(str(expected))
        difference = actual_value - expected_value
        if difference < 0:
            difference = -difference
        self.assertLessEqual(difference, TOLERANCE)

    def test_excluded_holder_can_always_send_its_full_balance(self):
        """An escrow that received X pays out X, whatever other holders did."""
        self.token.transfer(amount=ContractingDecimal("0.01"), to=self.alice, signer=self.operator)
        self.token.transfer(amount=ContractingDecimal("0.02"), to=self.bob, signer=self.operator)
        for address in ("con_escrow", "con_vault", self.dex):
            self.token.exclude_from_rewards(address=address, signer=self.operator)
        self.token.exclude_from_rewards(address=self.operator, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        self.token.transfer(amount=100, to=self.dex, signer=self.operator)

        amount = ContractingDecimal("1000000.123456789")
        for sender in (self.alice, self.bob) * 4:
            self.token.transfer(amount=amount, to="con_escrow", signer=self.operator)
            share = self.token.balance_of(address=sender) / 3
            self.token.transfer(amount=share, to="con_vault", signer=sender)
            self.token.transfer(amount=amount, to=self.operator, signer="con_escrow")
            self.assertEqual(self.token.balance_of(address="con_escrow"), 0)

    def test_no_holder_can_send_more_than_its_balance(self):
        one = ContractingDecimal("0.000001")
        for holder in (self.alice, "con_escrow"):
            self.token.transfer(amount=1000, to=holder, signer=self.operator)
        self.token.exclude_from_rewards(address="con_escrow", signer=self.operator)
        for holder in (self.alice, "con_escrow"):
            with self.assertRaisesRegex(AssertionError, "Not enough coins to send"):
                self.token.transfer(amount=1000 + one, to=self.bob, signer=holder)
            self.token.approve(amount=2000, to=self.bob, signer=holder)
            with self.assertRaisesRegex(AssertionError, "Not enough coins to send"):
                self.token.transfer_from(
                    amount=1000 + one, to=self.bob, main_account=holder, signer=self.bob
                )
            for amount in (0, -1):
                with self.assertRaisesRegex(AssertionError, "negative balances"):
                    self.token.transfer(amount=amount, to=self.bob, signer=holder)
            self.assertEqual(self.token.balance_of(address=holder), 1000)
        self.assertEqual(self.token.balance_of(address=self.bob), 0)

    def raw_balance(self, address):
        return self.client.get_var("con_reflection_token", "balances", arguments=[address])

    def launch_with_team_and_pool_excluded(self):
        self.token.transfer(amount=50000000, to=self.dex, signer=self.operator)
        for address in (self.dex, self.operator):
            self.token.exclude_from_rewards(address=address, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)

    def test_a_holder_of_dust_cannot_halt_trading(self):
        """The only reward holder sells down to dust; everyone else still trades."""
        for bought in (1000, 1000000):
            for dust in ("0.000000000000000000000000000001", "0.0000000000000000000000000304"):
                with self.subTest(bought=bought, dust=dust):
                    self.client.flush()
                    self.setUp()
                    self.launch_with_team_and_pool_excluded()
                    self.token.transfer(amount=bought, to=self.alice, signer=self.dex)
                    held = self.token.balance_of(address=self.alice)
                    self.token.transfer(
                        amount=held - ContractingDecimal(dust), to=self.dex, signer=self.alice
                    )

                    for amount in (1, 100, 10000, 1000000):
                        before = self.token.balance_of(address=self.bob)
                        self.token.transfer(amount=amount, to=self.bob, signer=self.dex)
                        received = self.token.balance_of(address=self.bob) - before
                        self.assertGreaterEqual(received, amount * ContractingDecimal("0.95"))
                        self.token.transfer(amount=amount, to=self.dex, signer=self.operator)

                    holders = (self.operator, self.alice, self.bob, self.dex)
                    held = sum(self.token.balance_of(address=holder) for holder in holders)
                    supply = self.token.get_total_supply()
                    self.assertLessEqual(held, supply)
                    self.assertAmountEqual(held, supply)

    def test_balances_hash_holds_tokens(self):
        """Wallets and the indexer read the hash without calling balance_of."""
        self.launch_with_team_and_pool_excluded()
        for _ in range(3):
            self.token.transfer(amount=100000, to=self.alice, signer=self.dex)
            self.token.transfer(amount=90000, to=self.dex, signer=self.alice)
        self.token.transfer(amount=1000, to=self.bob, signer=self.alice)

        for address in (self.alice, self.bob, self.dex, self.operator):
            with self.subTest(address=address):
                self.assertEqual(self.raw_balance(address), self.token.balance_of(address=address))

    def test_rewards_follow_credited_balances(self):
        """Rewards are shared by balance, and earn rewards once they are credited."""
        self.launch_with_team_and_pool_excluded()
        self.token.transfer(amount=1000, to=self.alice, signer=self.operator)
        self.token.transfer(amount=3000, to=self.bob, signer=self.operator)

        self.token.transfer(amount=400000, to=self.dex, signer=self.operator)
        self.assertEqual(self.token.balance_of(address=self.alice), 4000)
        self.assertEqual(self.token.balance_of(address=self.bob), 12000)

        # A transfer to oneself credits the rewards of alice: 4000 against 3000.
        self.token.transfer(amount=1, to=self.alice, signer=self.alice)
        self.assertEqual(self.token.balance_of(address=self.alice), 4000)
        self.token.transfer(amount=700000, to=self.dex, signer=self.operator)
        self.assertAmountEqual(self.token.balance_of(address=self.alice), 16000)
        self.assertAmountEqual(self.token.balance_of(address=self.bob), 21000)

    def test_rewards_restart_after_the_last_holder_left(self):
        """Rounding dust left without a holder must not freeze later transfers."""
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        for fee_amount in ("0.1", "7", "1234.567", "33333333.3"):
            for leave in ("exclude", "send"):
                with self.subTest(fee_amount=fee_amount, leave=leave):
                    self.token.transfer(
                        amount=ContractingDecimal(fee_amount), to=self.dex, signer=self.operator
                    )
                    for holder in (self.dex, self.operator):
                        self.token.exclude_from_rewards(address=holder, signer=self.operator)
                    self.token.transfer(amount=900, to=self.alice, signer=self.operator)
                    if leave == "exclude":
                        self.token.exclude_from_rewards(address=self.alice, signer=self.operator)
                    else:
                        self.token.transfer(
                            amount=self.token.balance_of(address=self.alice),
                            to=self.operator,
                            signer=self.alice,
                        )
                    self.token.transfer(amount=50, to=self.bob, signer=self.operator)
                    self.assertAmountEqual(self.token.balance_of(address=self.bob), 50)
                    self.token.transfer(
                        amount=self.token.balance_of(address=self.bob),
                        to=self.operator,
                        signer=self.bob,
                    )
                    for holder in (self.dex, self.operator, self.alice):
                        if self.token.is_excluded_from_rewards(address=holder):
                            self.token.include_in_rewards(address=holder, signer=self.operator)
                    if self.token.balance_of(address=self.alice) > 0:
                        self.token.transfer(
                            amount=self.token.balance_of(address=self.alice),
                            to=self.operator,
                            signer=self.alice,
                        )

    def test_excluding_holder_preserves_balance(self):
        self.token.transfer(amount=1000, to=self.alice, signer=self.operator)
        before = self.token.balance_of(address=self.alice, signer=self.operator)

        result = self.token.exclude_from_rewards(
            address=self.alice,
            signer=self.operator,
            return_full_output=True,
        )

        after = self.token.balance_of(address=self.alice, signer=self.operator)
        self.assertAmountEqual(before, "1000")
        self.assertAmountEqual(after, "1000")
        self.assertTrue(
            self.token.is_excluded_from_rewards(
                address=self.alice,
                signer=self.operator,
            )
        )
        self.assertEqual(result["events"][0]["event"], "RewardStatusChanged")

    def test_fee_transfer_with_excluded_pool_preserves_total_balances(self):
        self.token.transfer(amount=1000, to=self.alice, signer=self.operator)
        self.token.transfer(amount=1000, to=self.dex, signer=self.operator)
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)

        self.token.transfer(amount=100, to=self.dex, signer=self.alice)

        owner_balance = self.token.balance_of(
            address=self.operator,
            signer=self.operator,
        )
        alice_balance = self.token.balance_of(address=self.alice, signer=self.operator)
        dex_balance = self.token.balance_of(address=self.dex, signer=self.operator)
        burn_balance = self.token.balance_of(address=self.burn, signer=self.operator)

        self.assertAmountEqual(dex_balance, "1095")
        self.assertAmountEqual(burn_balance, "2")
        self.assertAmountEqual(
            owner_balance + alice_balance + dex_balance + burn_balance,
            INITIAL_SUPPLY,
        )
        self.assertAmountEqual(self.token.get_total_supply(signer=self.operator), "99999998")

    def test_including_holder_preserves_displayed_balance(self):
        self.token.transfer(amount=1000, to=self.alice, signer=self.operator)
        self.token.transfer(amount=1000, to=self.dex, signer=self.operator)
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        self.token.transfer(amount=100, to=self.dex, signer=self.alice)

        before = self.token.balance_of(address=self.dex, signer=self.operator)
        self.token.include_in_rewards(address=self.dex, signer=self.operator)
        after = self.token.balance_of(address=self.dex, signer=self.operator)

        self.assertAmountEqual(before, "1095")
        self.assertAmountEqual(after, "1095")
        self.assertFalse(
            self.token.is_excluded_from_rewards(
                address=self.dex,
                signer=self.operator,
            )
        )

    def test_reward_round_trip_preserves_every_holder_and_supply(self):
        self.token.transfer(amount=50000000, to=self.dex, signer=self.operator)
        self.token.transfer(amount=10000000, to=self.alice, signer=self.operator)
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        self.token.transfer(amount=10000000, to=self.dex, signer=self.alice)

        holders = (self.operator, self.alice, self.dex)
        before = {address: self.token.balance_of(address=address) for address in holders}
        supply = self.token.get_total_supply()
        for _ in range(3):
            self.token.include_in_rewards(address=self.dex, signer=self.operator)
            for address in holders:
                self.assertAmountEqual(self.token.balance_of(address=address), before[address])
            self.assertAmountEqual(
                sum(self.token.balance_of(address=address) for address in holders), supply
            )
            self.token.exclude_from_rewards(address=self.dex, signer=self.operator)

    def test_fee_without_remaining_reward_holder_rolls_back(self):
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        self.token.approve(amount=INITIAL_SUPPLY, to=self.bob, signer=self.operator)

        for delegated in (False, True):
            with self.subTest(delegated=delegated):
                with self.assertRaisesRegex(AssertionError, "reward-eligible balance"):
                    if delegated:
                        self.token.transfer_from(
                            amount=INITIAL_SUPPLY,
                            to=self.dex,
                            main_account=self.operator,
                            signer=self.bob,
                        )
                    else:
                        self.token.transfer(amount=INITIAL_SUPPLY, to=self.dex)
                self.assertEqual(self.token.balance_of(address=self.operator), INITIAL_SUPPLY)
                self.assertEqual(self.token.balance_of(address=self.dex), 0)
                self.assertEqual(self.token.balance_of(address=self.burn), 0)
                self.assertEqual(self.token.get_total_supply(), INITIAL_SUPPLY)
                self.assertEqual(self.token.get_metadata()["total_supply"], INITIAL_SUPPLY)
                self.assertEqual(
                    self.token.allowance(owner=self.operator, spender=self.bob), INITIAL_SUPPLY
                )

    def test_fee_between_excluded_holders_requires_reward_holder(self):
        self.token.exclude_from_rewards(address=self.operator, signer=self.operator)
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)

        with self.assertRaisesRegex(AssertionError, "reward-eligible balance"):
            self.token.transfer(amount=10000000, to=self.dex)
        self.assertEqual(self.token.balance_of(address=self.operator), INITIAL_SUPPLY)
        self.assertEqual(self.token.balance_of(address=self.dex), 0)
        self.assertEqual(self.token.get_total_supply(), INITIAL_SUPPLY)

    def test_last_reward_holder_cannot_send_its_full_balance_with_a_fee(self):
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        self.token.transfer(amount=100, to=self.dex)
        before = self.token.balance_of(address=self.operator)
        pool_before = self.token.balance_of(address=self.dex)

        with self.assertRaisesRegex(AssertionError, "reward-eligible balance"):
            self.token.transfer(amount=before, to=self.dex)
        self.assertEqual(self.token.balance_of(address=self.operator), before)
        self.assertEqual(self.token.balance_of(address=self.dex), pool_before)

    def test_full_supply_can_transfer_to_reward_eligible_fee_target(self):
        self.token.set_fee_target(address=self.alice, enabled=True, signer=self.operator)
        self.token.transfer(amount=INITIAL_SUPPLY, to=self.alice)
        self.assertEqual(self.token.balance_of(address=self.operator), 0)
        self.assertAmountEqual(self.token.balance_of(address=self.alice), "98000000")
        self.assertEqual(self.token.get_total_supply(), ContractingDecimal("98000000"))

    def test_excluded_holders_can_transfer_when_another_holder_receives_rewards(self):
        self.token.transfer(amount=1000, to=self.alice)
        self.token.exclude_from_rewards(address=self.operator, signer=self.operator)
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        self.token.transfer(amount=100, to=self.dex)
        self.assertAmountEqual(self.token.balance_of(address=self.alice), "1003")
        self.assertEqual(self.token.balance_of(address=self.dex), ContractingDecimal("95"))

    def test_fee_free_transfer_between_excluded_holders_needs_no_reward_holder(self):
        self.token.exclude_from_rewards(address=self.operator, signer=self.operator)
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.transfer(amount=100, to=self.dex)
        self.assertEqual(self.token.balance_of(address=self.dex), 100)
        self.assertEqual(self.token.get_total_supply(), INITIAL_SUPPLY)

    def test_fee_target_transfer_with_zero_rounded_fee_needs_no_reward_holder(self):
        self.token.exclude_from_rewards(address=self.operator, signer=self.operator)
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        tiny = ContractingDecimal("0.000000000000000000000000000001")
        self.token.transfer(amount=tiny, to=self.dex)
        self.assertEqual(self.token.balance_of(address=self.dex), tiny)
        self.assertEqual(self.token.balance_of(address=self.operator), INITIAL_SUPPLY - tiny)
        self.assertEqual(self.token.get_total_supply(), INITIAL_SUPPLY)

    def test_smallest_amount_debits_what_it_credits(self):
        self.token.exclude_from_rewards(address=self.dex, signer=self.operator)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        self.token.transfer(amount=100, to=self.dex)
        tiny = ContractingDecimal("0.000000000000000000000000000001")
        pool = self.token.balance_of(address=self.dex)
        held = self.token.balance_of(address=self.operator)

        self.token.transfer(amount=tiny, to=self.dex)
        self.assertEqual(self.token.balance_of(address=self.dex), pool + tiny)
        self.assertEqual(self.token.balance_of(address=self.operator), held - tiny)

        self.token.approve(amount=tiny, to=self.bob, signer=self.alice)
        with self.assertRaisesRegex(AssertionError, "Not enough coins to send"):
            self.token.transfer_from(
                amount=tiny, to=self.dex, main_account=self.alice, signer=self.bob
            )
        self.assertEqual(self.token.allowance(owner=self.alice, spender=self.bob), tiny)

    def test_included_holder_gets_no_share_of_earlier_rewards(self):
        self.token.transfer(amount=1000, to=self.alice, signer=self.operator)
        self.token.transfer(amount=1000, to=self.bob, signer=self.operator)
        self.launch_with_team_and_pool_excluded()
        self.token.exclude_from_rewards(address=self.alice, signer=self.operator)
        self.token.transfer(amount=10000, to=self.dex, signer=self.operator)
        self.token.include_in_rewards(address=self.alice, signer=self.operator)
        self.assertEqual(self.token.balance_of(address=self.alice), 1000)
        self.assertEqual(self.token.balance_of(address=self.bob), 1300)

        self.token.transfer(amount=10000, to=self.dex, signer=self.operator)
        self.assertEqual(self.token.balance_of(address=self.alice), 1150)
        self.assertEqual(self.token.balance_of(address=self.bob), 1450)

    def test_token_and_burn_address_never_earn_rewards(self):
        for address in ("con_reflection_token", self.burn):
            self.assertTrue(self.token.is_excluded_from_rewards(address=address))
            with self.assertRaisesRegex(AssertionError, "must stay excluded"):
                self.token.include_in_rewards(address=address, signer=self.operator)

    def test_reward_status_events_name_the_new_status(self):
        for change, excluded in (("exclude_from_rewards", True), ("include_in_rewards", False)):
            result = getattr(self.token, change)(
                address=self.alice, signer=self.operator, return_full_output=True
            )
            self.assertEqual(result["events"][0]["data"]["excluded"], excluded)

    def test_blank_recipient_cannot_swallow_a_payment(self):
        before = self.token.balance_of(address=self.operator)
        for recipient in ("", " \t "):
            with (
                self.subTest(recipient=recipient),
                self.assertRaisesRegex(AssertionError, "non-empty"),
            ):
                self.token.transfer(amount=5, to=recipient, signer=self.operator)
        self.assertEqual(self.token.balance_of(address=self.operator), before)

    def test_approval_can_be_revoked(self):
        self.token.approve(amount=100, to=self.bob, signer=self.operator)
        self.token.approve(amount=0, to=self.bob, signer=self.operator)
        self.assertEqual(self.token.allowance(owner=self.operator, spender=self.bob), 0)

    def test_mixed_transfers_and_reward_changes_conserve_supply(self):
        holders = (self.operator, self.alice, self.bob, self.dex)
        for address in holders[1:]:
            self.token.transfer(amount=5000000, to=address)
        self.token.set_fee_target(address=self.dex, enabled=True, signer=self.operator)
        rng = random.Random(914)
        precision = ContractingDecimal("0.000000000000000001")

        for _ in range(40):
            address = rng.choice(holders[1:])
            before = {holder: self.token.balance_of(address=holder) for holder in holders}
            if self.token.is_excluded_from_rewards(address=address):
                self.token.include_in_rewards(address=address, signer=self.operator)
            else:
                self.token.exclude_from_rewards(address=address, signer=self.operator)
            for holder in holders:
                self.assertLessEqual(
                    abs(self.token.balance_of(address=holder) - before[holder]), precision
                )

            sender, recipient = rng.sample(holders, 2)
            self.token.transfer(
                amount=ContractingDecimal("123.456789"), to=recipient, signer=sender
            )
            live_balances = sum(self.token.balance_of(address=holder) for holder in holders)
            self.assertLessEqual(abs(live_balances - self.token.get_total_supply()), precision)
            self.assertLessEqual(
                abs(live_balances + self.token.balance_of(address=self.burn) - INITIAL_SUPPLY),
                precision,
            )

    def test_transfer_from_applies_fees_when_spender_is_fee_target(self):
        self.token.transfer(amount=1000, to=self.alice, signer=self.operator)
        self.token.set_fee_target(address=self.bob, enabled=True, signer=self.operator)
        self.token.approve(amount=100, to=self.bob, signer=self.alice)

        self.token.transfer_from(
            amount=100,
            to=self.bob,
            main_account=self.alice,
            signer=self.bob,
        )

        self.assertAmountEqual(
            self.token.allowance(
                owner=self.alice,
                spender=self.bob,
                signer=self.operator,
            ),
            "0",
        )
        bob_balance = self.token.balance_of(address=self.bob, signer=self.operator)
        self.assertGreater(bob_balance, ContractingDecimal("95"))
        self.assertLess(bob_balance, ContractingDecimal("95.00001"))
        self.assertAmountEqual(
            self.token.balance_of(address=self.burn, signer=self.operator),
            "2",
        )

    def test_token_passes_xsc001_checker(self):
        self.assertTrue(
            self.standard.is_XSC001(
                contract="con_reflection_token",
                signer=self.operator,
            )
        )

    def test_get_metadata_tracks_total_supply_after_fee_burn(self):
        metadata_before = self.token.get_metadata(signer=self.operator)
        self.assertEqual(metadata_before["token_name"], "REFLECT TOKEN")
        self.assertEqual(metadata_before["token_symbol"], "RFT")
        self.assertEqual(metadata_before["total_supply"], INITIAL_SUPPLY)

        self.token.transfer(amount=1000, to=self.alice, signer=self.operator)
        self.token.set_fee_target(address=self.bob, enabled=True, signer=self.operator)
        self.token.transfer(amount=100, to=self.bob, signer=self.alice)

        metadata_after = self.token.get_metadata(signer=self.operator)
        self.assertAmountEqual(metadata_after["total_supply"], "99999998")
        self.assertAmountEqual(
            metadata_after["total_supply"],
            self.token.get_total_supply(signer=self.operator),
        )

    def test_change_operator_rotates_metadata_authority(self):
        with self.assertRaises(AssertionError):
            self.token.change_metadata(
                key="token_website",
                value="https://alice.invalid",
                signer=self.alice,
            )

        self.token.change_operator(new_operator=self.alice, signer=self.operator)

        with self.assertRaises(AssertionError):
            self.token.change_metadata(
                key="token_website",
                value="https://sys.invalid",
                signer=self.operator,
            )

        self.token.change_metadata(
            key="token_website",
            value="https://alice.invalid",
            signer=self.alice,
        )
        metadata = self.token.get_metadata(signer=self.operator)
        self.assertEqual(metadata["operator"], self.alice)
        self.assertEqual(metadata["token_website"], "https://alice.invalid")


if __name__ == "__main__":
    unittest.main()
