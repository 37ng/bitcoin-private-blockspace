import pytest

import config
import packages
from cpfp import effective_rates
from tests.conftest import FIXTURE_TXS


def tx(tx_hash, fee, vsize, parents=()):
    return {"tx_hash": tx_hash, "fee": fee, "virtual_size": vsize,
            "parent_hashes": list(parents)}


def rates(rows):
    return {r["tx_hash"]: r["effective_fee_rate"] for r in effective_rates(rows)}


def ancestors(rows):
    return {r["tx_hash"]: (r["ancestor_count"], r["ancestor_vsize"])
            for r in effective_rates(rows)}


def test_fixture_rates():
    rows = [{"tx_hash": h, "block_number": b, "fee": f, "virtual_size": v,
             "parent_hashes": p} for h, b, f, v, p in FIXTURE_TXS]
    out = {r["tx_hash"]: r["effective_fee_rate"] for r in packages.package_rows(rows)}
    assert out == {
        "a": 4.0, "b": 4.0, "c": 4.0,
        "p": 2.5, "c1": 1.6, "c2": 2.1, "c3": 2.5,
        "s1": 5.0, "s2": 2.5,
        "d_a": 3.0, "d_b": 3.0, "d_x": 1.0, "d_y": 1.0,
        "m_p1": 3.0, "m_p2": 3.0, "m_c": 3.0,
        "o_child": 7.0,
    }


def test_a_child_pays_for_its_parent_not_its_siblings():
    out = rates([tx("p", 0, 100), tx("rich", 1000, 100, ["p"]),
                 tx("poor", 10, 100, ["p"])])
    assert out == {"p": 5.0, "rich": 5.0, "poor": 0.05}


def test_a_cheap_child_does_not_lower_its_parent():
    out = rates([tx("p", 1000, 100), tx("c", 0, 100, ["p"])])
    assert out == {"p": 10.0, "c": 5.0}


def test_row_order_does_not_matter():
    rows = [tx("a", 100, 100), tx("b", 500, 100, ["a"]), tx("c", 600, 100, ["b"])]
    assert effective_rates(rows) == effective_rates(list(reversed(rows)))


def test_zero_vsize_yields_no_rate():
    assert rates([tx("a", 100, 0)]) == {"a": None}


@pytest.mark.parametrize("parents", [None, [], ()])
def test_missing_parent_list_is_accepted(parents):
    assert rates([{"tx_hash": "a", "fee": 100, "virtual_size": 100,
                   "parent_hashes": parents}]) == {"a": 1.0}


def test_grouping_splits_on_block_boundaries():
    rows = [
        {"block_number": 1, "tx_hash": "a", "fee": 0, "virtual_size": 1,
         "parent_hashes": []},
        {"block_number": 2, "tx_hash": "c", "fee": 10, "virtual_size": 1,
         "parent_hashes": ["a"]},
    ]
    out = {r["tx_hash"]: r for r in packages.package_rows(rows)}
    assert out["a"]["effective_fee_rate"] == 0.0
    assert out["c"]["block_number"] == 2


def test_batches_split_and_keep_the_rest():
    assert list(packages.batches(range(5), size=2)) == [[0, 1], [2, 3], [4]]


def chain(length, vsize=100):
    return [tx(str(i), 10, vsize, [str(i - 1)] if i else [])
            for i in range(length)]


def test_a_transaction_counts_itself_as_an_ancestor():
    out = ancestors(chain(3))
    assert out["0"] == (1, 100)
    assert out["2"] == (3, 300)


def test_ancestor_count_crosses_the_limit():
    out = ancestors(chain(30))
    assert out["24"][0] == config.ANCESTOR_LIMIT
    assert out["25"][0] > config.ANCESTOR_LIMIT


def test_children_are_not_ancestors():
    rows = [tx("p", 1, 50)] + [tx(f"c{i}", 1, 10, ["p"]) for i in range(40)]
    out = ancestors(rows)
    assert out["p"] == (1, 50)
    assert out["c0"] == (2, 60)


def test_a_diamond_counts_each_ancestor_once():
    rows = [tx("a", 1, 10), tx("b", 1, 10, ["a"]), tx("c", 1, 10, ["a"]),
            tx("d", 1, 10, ["b", "c"])]
    assert ancestors(rows)["d"] == (4, 40)


def test_a_long_chain_runs():
    out = ancestors(chain(3000))
    assert out["2999"][0] == 3000


def test_merged_package_passes_best_rate_through_shared_ancestors():
    rows = [tx("root", 10, 10), tx("a", 10, 10, ["root"]),
            tx("b", 10, 10, ["root"]), tx("merge", 10, 10, ["a", "b"]),
            tx("tip", 460, 10, ["merge"]), tx("sibling", 0, 10, ["root"])]
    assert ancestors(rows)["tip"] == (5, 50)
    assert rates(rows) == {"root": 10, "a": 10, "b": 10, "merge": 10,
                           "tip": 10, "sibling": 0.5}


def test_duplicate_json_inputs_and_zero_size_parent():
    child = tx("child", 30, 10)
    child["parent_hashes"] = '["parent", "parent", "outside"]'
    rows = [child, tx("parent", 10, 0)]
    assert ancestors(rows)["child"] == (2, 10)
    assert rates(rows) == {"child": 4, "parent": 4}


def test_cyclic_inputs_fail_explicitly():
    with pytest.raises(ValueError, match="cycle"):
        effective_rates([tx("a", 1, 1, ["b"]), tx("b", 1, 1, ["a"])])
