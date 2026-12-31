# Only the store writes orders

- **Decision:** `orders/store.py` is the one module that writes orders. Every other module and service calls it.
- **Who and when:** the orders team, 2026-01-12.
- **Why:** two services wrote the same row and the second one erased the first one's change. Row locks were the other option, and they'd have to be added in every service.
- **Paths:** `orders/`
- **Source:** a made-up example.
