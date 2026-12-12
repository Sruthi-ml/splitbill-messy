from app.currency_utils import PAISE, format_paise, parse_paise
from app.models import transfer_payload


def split_shares(total, participants, counts):
    """Split paise into whole-rupee shares.

    Leftover rupees go one each to the people with the fewest leftovers received so far,
    ties to the earlier name. Anything under one rupee stays with the first name and is
    not counted.
    """
    rupees, fraction = divmod(total, PAISE)
    base, extra = divmod(rupees, len(participants))
    shares = [base * PAISE] * len(participants)
    order = sorted(range(len(participants)), key=lambda i: (counts.get(participants[i], 0), i))
    for index in order[:extra]:
        shares[index] += PAISE
        counts[participants[index]] = counts.get(participants[index], 0) + 1
    shares[0] += fraction
    return shares


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    counts = {}
    for expense in expenses:
        amount = parse_paise(expense["amount"])
        participants = expense["participants"] or list(members)
        balances[expense["payer"]] += amount
        shares = split_shares(amount, participants, counts)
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
