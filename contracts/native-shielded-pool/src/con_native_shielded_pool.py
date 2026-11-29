import currency

notes = Hash()
deliveries = Hash()
used_keys = Hash()
note_count = Variable()
serials = Hash()
serial_index = Hash()
serial_count = Variable()
escrow_atoms = Variable()

XIAN_PER_ATOM = decimal("0.00000001")
MAX_ESCROW_ATOMS = 2**63 - 1
MAX_NOTES = 2**32


@construct
def seed():
    note_count.set(0)
    serial_count.set(0)
    escrow_atoms.set(0)


def append_outputs(outputs, first_slot):
    count = note_count.get()
    assert count + len(outputs) <= MAX_NOTES, "Note index exhausted."
    for slot in range(len(outputs)):
        output = outputs[slot]
        key_id = output["key_id"]
        assert used_keys[key_id] is None, "Output key already used."
        used_keys[key_id] = True
        notes[count] = output["note"]
        deliveries[count] = {"output_index": first_slot + slot, "packet": output["delivery"]}
        count += 1
    note_count.set(count)


def consume_serials(verified_serials):
    count = serial_count.get()
    for serial in verified_serials:
        assert serials[serial] is None, "Note already spent."
        serials[serial] = True
        serial_index[count] = serial
        count += 1
    serial_count.set(count)


@export
def deposit(record: str):
    verified = matrict.verify("deposit", record)
    amount = verified["amount_atoms"]
    backing = escrow_atoms.get() + amount
    assert backing <= MAX_ESCROW_ATOMS, "Escrow limit exceeded."
    if amount > 0:
        currency.transfer_from(amount=amount * XIAN_PER_ATOM, to=ctx.this, main_account=ctx.caller)
        escrow_atoms.set(backing)
    append_outputs(verified["outputs"], 0)


@export
def pay(record: str):
    verified = matrict.verify("pay", record)
    consume_serials(verified["serials"])
    append_outputs(verified["outputs"], 0)


@export
def withdraw(record: str):
    verified = matrict.verify("withdraw", record)
    amount = verified["amount_atoms"]
    backing = escrow_atoms.get()
    assert 0 < amount <= backing, "Insufficient shielded backing."
    consume_serials(verified["serials"])
    append_outputs(verified["outputs"], 1)
    escrow_atoms.set(backing - amount)
    currency.transfer(amount=amount * XIAN_PER_ATOM, to=verified["withdraw_to"])
