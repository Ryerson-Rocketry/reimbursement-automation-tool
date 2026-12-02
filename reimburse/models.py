"""Data passed between the UI, the sheet client and the Jira client."""

from dataclasses import asdict, dataclass
from datetime import date


@dataclass
class Item:
    """One line on the Team Books page. Several items make one reimbursement."""
    purchase_date: date
    item: str
    requested_by: str     # who it was for
    buyer: str            # who paid
    category: str         # subteam charged (sheet dropdown)
    type: str             # PCard / Income / Reimbursement (sheet dropdown)
    before_tax: float     # entered by the user
    tax: float = 0.0      # entered by the user
    paid_in: str = "CAD"
    # Summary sheet only:
    vendor: str = ""
    invoice_no: str = ""
    account_code: str = ""
    activity_code: str = "SA52"   # MetRocketry (codes.ACTIVITY_CODE)

    @property
    def amount(self) -> float:
        """Total = before tax + tax (Team Books "Amount", summary "Total")."""
        return round(self.before_tax + self.tax, 2)

    def to_json(self) -> dict:
        d = asdict(self)
        d["purchase_date"] = self.purchase_date.isoformat()
        d["amount"] = self.amount
        return d


def total(items: list[Item]) -> float:
    return round(sum(i.amount for i in items), 2)


def summary_name(req_no: int, payee: str, items: list[Item], limit: int = 120) -> str:
    """'### - Name - Items', e.g. '014 - Jane - Bolts, Epoxy' (payee = preferred name)."""
    name = f"{req_no:03d} - {payee.strip()} - " + ", ".join(i.item.strip() for i in items)
    bad = '/\\:*?"<>|'
    name = "".join("_" if c in bad else c for c in name)
    return name if len(name) <= limit else name[: limit - 3].rstrip(" ,") + "..."


def describe(items: list[Item]) -> str:
    """Default text for the form's 'Description and justification' question."""
    return "\n".join(
        f"- {i.item} ({i.category}): ${i.amount:.2f} {i.paid_in}, "
        f"purchased {i.purchase_date.isoformat()}" for i in items)
