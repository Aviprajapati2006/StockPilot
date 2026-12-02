# StockPilot — Multi-Warehouse ERP Inventory & Supply-Chain Analytics API

Production-grade inventory management backend and supply-chain analytics engine built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.0**, **Pandas**, and **Plotly**.

## Key Engineering Features
- **Concurrency-Safe Stock Ledger:** Uses PostgreSQL row-level locking (`SELECT ... FOR UPDATE`) and database `CHECK (quantity >= 0)` constraints to prevent negative stock during concurrent dispatches and inter-warehouse transfers.
- **Immutable Audit Trail:** Every inbound purchase receipt, outbound dispatch, and warehouse transfer writes atomic entries to `stock_movements`.
- **Supply-Chain Analytics Engine (Pandas/NumPy):**
  - **ABC-XYZ SKU Classification:** Segments SKUs by Pareto revenue share (ABC) and monthly demand coefficient of variation (XYZ).
  - **Dynamic Safety-Stock Reorder Points:** Computes warehouse-specific reorder thresholds using daily demand volatility at a 95% service level ($Z = 1.65$).
  - **Vendor SLA Benchmarking:** Tracks median ($p50$) and tail ($p95$) supplier delivery lead times.
- **Executive Plotly Dashboard:** Live interactive KPIs and charts at `/dashboard`.

## Quick Start
```bash
pip install -r requirements.txt
python -m scripts.seed_data   # Loads 3 hubs, 40 SKUs, 2,500 POs, and 50,000+ movements
uvicorn app.main:app --reload