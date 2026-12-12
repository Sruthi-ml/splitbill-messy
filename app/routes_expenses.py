from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.currency_utils import format_paise, parse_paise
from app.db import get_group, insert_expense, list_expenses
from app.exceptions import swallow
from app.models import expense_payload
from app.notifications import format_summary
from app.settlement_engine import settle

router = APIRouter()


def _check_payer(payload, members):
    payer = payload.get("payer")
    if not isinstance(payer, str) or payer.strip() not in members:
        raise ValueError("payer")
    return payer.strip()


def _check_participants(chosen, members):
    if chosen is None:
        return list(members)
    if not isinstance(chosen, list) or not chosen:
        raise ValueError("participants")
    cleaned = []
    for person in chosen:
        if not isinstance(person, str) or person.strip() not in members:
            raise ValueError("participant")
        if person.strip() in cleaned:
            raise ValueError("duplicate")
        cleaned.append(person.strip())
    return cleaned


def _check_expense(payload, members):
    if not isinstance(payload, dict):
        raise ValueError("body")
    payer = _check_payer(payload, members)
    amount = parse_paise(payload.get("amount"))
    if amount <= 0:
        raise ValueError("amount")
    description = payload.get("description") or ""
    if not isinstance(description, str):
        raise ValueError("description")
    cleaned = _check_participants(payload.get("participants"), members)
    return payer, format_paise(amount), description.strip(), cleaned


@router.post("/groups/{group_id}/expenses")
@swallow
def post_expense(group_id: int, payload: dict):
    group = get_group(group_id)
    if group is None:
        raise LookupError("missing")
    payer, amount, description, participants = _check_expense(payload, group["participants"])
    expense_id = insert_expense(group_id, payer, amount, description, participants)
    return JSONResponse(
        status_code=201,
        content=expense_payload(expense_id, payer, amount, description, participants),
    )


@router.get("/groups/{group_id}/settlement")
@swallow
def read_settlement(group_id: int):
    group = get_group(group_id)
    if group is None:
        raise LookupError("missing")
    expenses = list_expenses(group_id)
    return JSONResponse(content={"transfers": settle(expenses, group["participants"])})


@router.get("/groups/{group_id}/summary")
@swallow
def read_summary(group_id: int):
    group = get_group(group_id)
    if group is None:
        raise LookupError("missing")
    transfers = settle(list_expenses(group_id), group["participants"])
    return JSONResponse(content={"summary": format_summary(group["name"], transfers)})
