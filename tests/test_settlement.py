import os

import pytest
from fastapi.testclient import TestClient

from app.currency_utils import format_paise, parse_paise
from app.main import create_app
from app.notifications import format_summary
from app.settlement_engine import settle, split_shares


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "test.db"))
    return TestClient(create_app())


def make_group(client, people):
    return client.post("/groups", json={"name": "Trip", "participants": people}).json()["id"]


def add(client, group_id, **body):
    return client.post(f"/groups/{group_id}/expenses", json=body)


def settlement(client, group_id):
    return client.get(f"/groups/{group_id}/settlement").json()["transfers"]


def test_leftover_rupee_goes_to_earlier_names(client):
    gid = make_group(client, ["Dev", "Rhea", "Asha"])
    add(client, gid, payer="Asha", amount="100.00", description="d",
        participants=["Dev", "Rhea", "Asha"])
    assert settlement(client, gid) == [
        {"from": "Dev", "to": "Asha", "amount": "34.00"},
        {"from": "Rhea", "to": "Asha", "amount": "33.00"},
    ]


def test_omitted_participants_means_whole_group_in_order(client):
    gid = make_group(client, ["Dev", "Rhea", "Asha"])
    add(client, gid, payer="Asha", amount="100.00", description="d")
    assert settlement(client, gid)[0] == {"from": "Dev", "to": "Asha", "amount": "34.00"}


def test_paying_only_for_yourself_makes_no_transfer(client):
    gid = make_group(client, ["Dev", "Asha"])
    add(client, gid, payer="Asha", amount="40.00", description="d", participants=["Asha"])
    assert settlement(client, gid) == []


def test_payer_outside_group_rejected(client):
    gid = make_group(client, ["Dev", "Asha"])
    assert add(client, gid, payer="Zed", amount="10.00", description="d").status_code in (400, 422)


def test_participant_outside_group_rejected(client):
    gid = make_group(client, ["Dev", "Asha"])
    response = add(client, gid, payer="Dev", amount="10.00", description="d", participants=["Zed"])
    assert response.status_code in (400, 422)


@pytest.mark.parametrize("amount", ["abc", "-5.00", "0.00", "nan", "inf", None, ""])
def test_bad_amount_rejected(client, amount):
    gid = make_group(client, ["Dev", "Asha"])
    assert add(client, gid, payer="Dev", amount=amount, description="d").status_code in (400, 422)


def test_missing_group_is_404(client):
    assert client.get("/groups/999/settlement").status_code == 404
    assert client.get("/groups/999").status_code == 404
    assert add(client, 999, payer="A", amount="1.00", description="d").status_code == 404
    assert client.get("/groups/999/summary").status_code == 404


@pytest.mark.parametrize("body", [
    {"name": "", "participants": ["A"]},
    {"name": "  ", "participants": ["A"]},
    {"name": "G", "participants": ["A", " "]},
    {"name": "G", "participants": []},
    {"name": "G", "participants": ["A", "A"]},
    {"name": "G"},
])
def test_bad_group_rejected(client, body):
    assert client.post("/groups", json=body).status_code in (400, 422)


def test_apostrophe_names_are_stored(client):
    gid = make_group(client, ["O'Brien", "Asha"])
    assert client.get(f"/groups/{gid}").json()["participants"] == ["O'Brien", "Asha"]
    add(client, gid, payer="O'Brien", amount="10.00", description="it's")
    assert settlement(client, gid) == [{"from": "Asha", "to": "O'Brien", "amount": "5.00"}]


def test_summary(client):
    gid = make_group(client, ["Dev", "Asha"])
    assert "settled" in client.get(f"/groups/{gid}/summary").json()["summary"]
    add(client, gid, payer="Asha", amount="10.00", description="d")
    assert "Dev pays Asha" in client.get(f"/groups/{gid}/summary").json()["summary"]
    assert format_summary("G", []) == "G is settled"


def test_get_group_and_non_dict_bodies(client):
    gid = make_group(client, ["Dev", "Asha"])
    assert client.get(f"/groups/{gid}").json()["name"] == "Trip"
    assert client.post(f"/groups/{gid}/expenses", json=[1]).status_code in (400, 422)
    bad = add(client, gid, payer="Dev", amount="5", description=3)
    assert bad.status_code in (400, 422)
    assert add(client, gid, payer="", amount="5", description="").status_code in (400, 422)
    empty = add(client, gid, payer="Dev", amount="5", description="", participants=[])
    assert empty.status_code in (400, 422)
    twice = add(client, gid, payer="Dev", amount="5", description="", participants=["Dev", "Dev"])
    assert twice.status_code in (400, 422)


def test_multiple_expenses_net_out():
    expenses = [
        {"payer": "A", "amount": "30.00", "participants": ["A", "B", "C"]},
        {"payer": "B", "amount": "30.00", "participants": ["A", "B", "C"]},
    ]
    expected = [
        {"from": "C", "to": "A", "amount": "10.00"},
        {"from": "C", "to": "B", "amount": "10.00"},
    ]
    assert settle(expenses, ["A", "B", "C"]) == expected


def test_money_helpers():
    assert parse_paise("Rs 100.50") == 10050
    assert format_paise(5) == "0.05"
    assert split_shares(10050, ["A", "B", "C"], {}) == [3450, 3300, 3300]
    with pytest.raises(ValueError):
        parse_paise(True)


def test_more_than_two_decimals_rejected(client):
    gid = make_group(client, ["Dev", "Asha"])
    assert add(client, gid, payer="Dev", amount="10.999", description="d").status_code == 400


def test_non_string_payer_rejected(client):
    gid = make_group(client, ["Dev", "Asha"])
    assert add(client, gid, payer=123, amount="5.00", description="d").status_code == 400


def test_unexpected_crash_is_500(client, monkeypatch):
    def boom(_group_id):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.routes_groups.get_group", boom)
    assert client.get("/groups/1").status_code == 500


def run(client, people, expenses):
    gid = make_group(client, people)
    for payer, amount, who in expenses:
        add(client, gid, payer=payer, amount=amount, description="bill", participants=who)
    return {(t["from"]): (t["to"], t["amount"]) for t in settlement(client, gid)}


TRIO = ["Dev", "Rhea", "Asha"]


def test_second_dinner_moves_the_leftover_rupee(client):
    result = run(client, TRIO, [("Asha", "100.00", TRIO)] * 2)
    assert result == {"Dev": ("Asha", "67.00"), "Rhea": ("Asha", "67.00")}


def test_paise_do_not_count_as_a_leftover_rupee(client):
    result = run(client, TRIO, [
        ("Asha", "100.00", TRIO),
        ("Rhea", "10.50", ["Rhea", "Dev"]),
        ("Asha", "100.00", TRIO),
    ])
    assert result == {"Dev": ("Asha", "72.00"), "Rhea": ("Asha", "62.00")}


def test_two_leftover_rupees_go_to_two_people(client):
    result = run(client, TRIO, [("Asha", "5.00", TRIO)] * 2)
    assert result == {"Dev": ("Asha", "4.00"), "Rhea": ("Asha", "3.00")}


def test_people_off_the_bill_are_skipped(client):
    result = run(client, TRIO, [
        ("Asha", "11.00", ["Dev", "Rhea"]),
        ("Asha", "10.00", ["Rhea", "Asha"]),
    ])
    assert result == {"Dev": ("Asha", "6.00"), "Rhea": ("Asha", "10.00")}


def test_settlement_walks_group_in_listed_order(client):
    people = ["Dev", "Rhea", "Asha", "Kabir"]
    gid = make_group(client, people)
    add(client, gid, payer="Kabir", amount="200.00", description="a", participants=["Dev", "Rhea"])
    add(client, gid, payer="Asha", amount="100.00", description="b", participants=["Dev", "Rhea"])
    assert settlement(client, gid) == [
        {"from": "Dev", "to": "Asha", "amount": "100.00"},
        {"from": "Dev", "to": "Kabir", "amount": "50.00"},
        {"from": "Rhea", "to": "Kabir", "amount": "150.00"},
    ]
