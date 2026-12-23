"""Validate the data contract and calculate completed-order revenue."""
from datetime import date


def transform(columns, rows, expected_schema):
    missing = set(expected_schema) - set(columns)
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")

    result = []
    seen = set()
    for row in rows:
        order_id = int(row["order_id"])
        if order_id in seen:
            raise ValueError(f"Duplicate order_id: {order_id}")
        seen.add(order_id)
        try:
            quantity = int(row["quantity"])
            price = int(row["unit_price"])  # Demo prices use whole INR.
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid quantity or unit_price for order {order_id}") from exc
        if quantity <= 0 or price < 0:
            raise ValueError(f"Invalid quantity or price for order {order_id}")
        if row["status"] not in {"completed", "cancelled"}:
            raise ValueError(f"Invalid status for order {order_id}")
        date.fromisoformat(row["order_date"])
        revenue = quantity * price if row["status"] == "completed" else 0
        result.append((order_id, row["customer_id"], row["product"], quantity,
                       price, row["order_date"], row["status"], revenue))
    return result
