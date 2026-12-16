import reasons


def tx(block, fee, vsize, *flags):
    return {"block_number": block, "fee": fee, "virtual_size": vsize,
            **{f: True for f in flags}}


def test_reason_of_takes_the_first_group_failed():
    assert reasons.reason_of(tx(1, 0, 1, "nonrelay_sub_minrelay",
                                "nonrelay_op_return")) == "OP_RETURN"
    assert reasons.reason_of(tx(1, 0, 1, "nonrelay_truc")) == "version"
    assert reasons.reason_of(tx(1, 0, 1)) is None


def test_split_credits_the_rest_to_the_ancestor_limit():
    record = {"sum": 1000, "txs": 4}
    txs = [
        tx(1, 0, 100, "nonrelay_sub_minrelay"),       # 2 x 100 = 200
        tx(2, 50, 100, "nonrelay_dust"),              # 3 x 100 - 50 = 250
        tx(2, 900, 100, "nonrelay_dust"),             # paid more than the floor
    ]
    paid, count = reasons.split(record, txs, {1: 2.0, 2: 3.0})
    assert paid["fee rate"] == 200 and paid["dust"] == 250
    assert paid["ancestor limit"] == 550
    assert count == {"OP_RETURN": 0, "dust": 2, "script": 0, "size": 0,
                     "version": 0, "fee rate": 1, "ancestor limit": 1}


def test_split_never_goes_negative():
    paid, count = reasons.split({"sum": 10, "txs": 0},
                                [tx(1, 0, 100, "nonrelay_dust")], {1: 1.0})
    assert paid["ancestor limit"] == 0 and count["ancestor limit"] == 0


def test_todo_skips_bars_with_reasons():
    records = [{"first_block": 0}, {"first_block": 4375, "reasons": {}},
               {"first_block": 8750}]
    assert [r["first_block"] for r in reasons.todo(records)] == [8750, 0]
