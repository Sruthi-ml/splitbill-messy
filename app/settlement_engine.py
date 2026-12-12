from app.currency_utils import PAISE, format_paise, parse_paise
from app.models import transfer_payload


def split_shares(total, count):
    """Split paise into whole-rupee shares; each leftover rupee goes to earlier names."""
    rupees, fraction = divmod(total, PAISE)
    base, extra = divmod(rupees, count)
    shares = [(base + (1 if index < extra else 0)) * PAISE for index in range(count)]
    shares[0] += fraction
    return shares


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        amount = parse_paise(expense["amount"])
        participants = expense["participants"] or list(members)
        balances[expense["payer"]] += amount
        shares = split_shares(amount, len(participants))
        for person, share in zip(participants, shares, strict=True):
            balances[person] -= share
    return balances


def _side(balances, sign):
    return [[sign * amount, name] for name, amount in balances.items() if sign * amount > 0]


def settle(expenses, members):
    balances = balances_for(expenses, members)
    debtors = _side(balances, -1)
    creditors = _side(balances, 1)
    transfers = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        paid = min(debtors[i][0], creditors[j][0])
        transfers.append(transfer_payload(debtors[i][1], creditors[j][1], format_paise(paid)))
        debtors[i][0] -= paid
        creditors[j][0] -= paid
        i += debtors[i][0] == 0
        j += creditors[j][0] == 0
    return transfers
