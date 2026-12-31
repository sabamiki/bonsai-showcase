"""Save orders, as the only module that writes them."""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field


@dataclass
class OrderStore:
    """Hold saved orders by id, standing in for the orders table."""

    items_by_order: dict[str, list[str]] = field(default_factory=dict)


def make_order_id() -> str:
    """Return a random order id, so nobody can guess the next one."""
    return secrets.token_hex(8)


def save_order(order_store: OrderStore, items: list[str]) -> str:
    """Save an order and return its id."""
    order_id = make_order_id()
    order_store.items_by_order[order_id] = list(items)
    return order_id
