"""Estimate export row builder (CSV-ready dicts)."""
import csv
import io
from dataclasses import dataclass, field

@dataclass
class LineItem:
    description: str
    quantity: float
    unit_price: float

    def __post_init__(self):
        if self.quantity < 0:
            raise ValueError("quantity must be non-negative")
        if self.unit_price < 0:
            raise ValueError("unit_price must be non-negative")

    @property
    def total(self):
        return round(self.quantity * self.unit_price, 2)

@dataclass
class Estimate:
    estimate_id: str
    client: str
    items: list = field(default_factory=list)
    tax_rate: float = 0.0

    def __post_init__(self):
        if self.tax_rate < 0:
            raise ValueError("tax_rate must be non-negative")

EXPORT_FIELDS = ["estimate_id", "client", "description", "quantity",
                 "unit_price", "line_total", "subtotal", "tax", "grand_total"]

def build_rows(estimate):
    subtotal = round(sum(i.total for i in estimate.items), 2)
    tax = round(subtotal * estimate.tax_rate, 2)
    grand = round(subtotal + tax, 2)
    rows = []
    for item in estimate.items:
        rows.append({"estimate_id": estimate.estimate_id, "client": estimate.client,
                     "description": item.description, "quantity": item.quantity,
                     "unit_price": item.unit_price, "line_total": item.total,
                     "subtotal": subtotal, "tax": tax, "grand_total": grand})
    return rows

def to_csv(estimate):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=EXPORT_FIELDS)
    writer.writeheader()
    writer.writerows(build_rows(estimate))
    return buf.getvalue()
