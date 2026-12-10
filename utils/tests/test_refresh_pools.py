import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import refresh_pools as rp

# The list form, as served today.
LIST_PAYLOAD = [
    {"id": 111, "name": "Foundry USA", "addresses": ["bc1qfoundry"],
     "tags": ["/Foundry USA Pool"], "link": "https://foundrydigital.com"},
    {"id": 44, "name": "AntPool", "addresses": [], "tags": ["/AntPool/"]},
]

# The older object form, kept working on purpose.
DICT_PAYLOAD = {
    "Foundry USA": {"addresses": ["bc1qfoundry"], "tags": ["/Foundry USA Pool"]},
    "AntPool": {"addresses": [], "tags": ["/AntPool/"]},
}


# --- reading the upstream file ------------------------------------------

def test_the_list_form_is_read():
    out = rp.convert(LIST_PAYLOAD)
    assert set(out) == {"Foundry USA", "AntPool"}
    assert out["Foundry USA"]["tags"] == ["/Foundry USA Pool"]
    assert out["Foundry USA"]["addresses"] == ["bc1qfoundry"]


def test_the_old_object_form_still_works():
    assert rp.convert(DICT_PAYLOAD) == {
        "Foundry USA": {"tags": ["/Foundry USA Pool"],
                        "addresses": ["bc1qfoundry"]},
        "AntPool": {"tags": ["/AntPool/"], "addresses": []},
    }


def test_both_forms_agree_apart_from_the_id():
    from_list = {name: {"tags": e["tags"], "addresses": e["addresses"]}
                 for name, e in rp.convert(LIST_PAYLOAD).items()}
    assert from_list == rp.convert(DICT_PAYLOAD)


def test_a_pool_with_neither_tag_nor_address_is_dropped():
    payload = LIST_PAYLOAD + [{"id": 9, "name": "Ghost", "tags": [],
                               "addresses": []}]
    assert "Ghost" not in rp.convert(payload)


def test_junk_entries_are_skipped_not_fatal():
    payload = ["nonsense", None, {"id": 5}, {"name": ""}] + LIST_PAYLOAD
    assert set(rp.convert(payload)) == {"Foundry USA", "AntPool"}


def test_missing_lists_are_treated_as_empty():
    out = rp.convert([{"id": 7, "name": "Tagless", "addresses": ["bc1q7"]}])
    assert out["Tagless"] == {"tags": [], "addresses": ["bc1q7"], "id": 7}


def test_an_unexpected_shape_returns_nothing_so_main_refuses_to_write():
    assert rp.convert("not a pool list") == {}


# --- the pool id --------------------------------------------------------

def test_the_pool_unique_id_is_kept():
    out = rp.convert(LIST_PAYLOAD)
    assert out["Foundry USA"]["id"] == 111
    assert out["AntPool"]["id"] == 44


def test_an_entry_without_an_id_carries_none():
    out = rp.convert([{"name": "Nameless Id", "tags": ["/x/"]}])
    assert "id" not in out["Nameless Id"]
