import sys; sys.path.insert(0, "tools")
from estimate_export import LineItem, Estimate, build_rows, to_csv, EXPORT_FIELDS

EST = Estimate("E-1", "Acme", [LineItem("tile", 10, 25.0), LineItem("grout", 2, 12.5)], tax_rate=0.1)

def test_line_total():
    assert LineItem("tile", 10, 25.0).total == 250.0

def test_rows_totals():
    rows = build_rows(EST)
    assert len(rows) == 2
    assert rows[0]["subtotal"] == 275.0 and rows[0]["tax"] == 27.5
    assert rows[0]["grand_total"] == 302.5 and rows[1]["line_total"] == 25.0

def test_csv_shape():
    text = to_csv(EST)
    lines = text.strip().splitlines()
    assert lines[0] == ",".join(EXPORT_FIELDS)
    assert len(lines) == 3
    assert lines[1].startswith("E-1,Acme,tile")
