"""Tell the other services about an order once it's saved."""
from __future__ import annotations

from collections.abc import Callable

from orders.store import OrderStore, save_order


def place_order(order_store: OrderStore, items: list[str], send: Callable[[str], None]) -> str:
    """Save an order, then send its id, and return the id."""
    order_id = save_order(order_store, items)
    send(order_id)
    return order_id
