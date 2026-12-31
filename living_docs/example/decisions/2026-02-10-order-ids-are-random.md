# Order ids are random

- **Decision:** an order's id is a random string from `secrets`, and nothing reads meaning into it.
- **Who and when:** the orders team, 2026-02-10.
- **Why:** ids that count up let a customer guess someone else's order page. Checking the owner on every page was kept as well, because one missed check shouldn't be enough.
- **Paths:** `orders/store.py`
- **Source:** a made-up example.
