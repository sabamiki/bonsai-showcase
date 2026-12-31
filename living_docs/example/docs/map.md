# The orders system map

This page is written by hand and says what exists, what state it's in and who calls whom. The code, file by file, is in [codemap.md](codemap.md).

```mermaid
flowchart LR
    shop[Shop page] -->|places an order| orders[Orders service]
    orders -->|writes| table[(Orders table)]
    orders -->|sends the order id| shipping[Shipping service]
```

| Piece | State | What it does |
|---|---|---|
| Orders service | running | Saves orders and tells shipping about them. |
| Shipping service | running | Books a courier when an order id comes in. |
| Refunds | planned | Nothing is built yet. |
