import random
from datetime import datetime, timedelta, timezone
from sqlalchemy import delete
from app.core.database import SessionLocal
from app.models.inventory import (
    MovementType,
    OrderStatus,
    Product,
    PurchaseOrder,
    SalesOrder,
    StockMovement,
    Warehouse,
    WarehouseStock,
)

CATEGORIES = {
    "Laptops": ("LPT", 55000, 145000),
    "Monitors": ("MON", 12000, 42000),
    "Networking": ("NET", 3500, 28000),
    "Storage": ("SSD", 4500, 22000),
    "Peripherals": ("PER", 1200, 9500),
}

SUPPLIERS = [
    "Redington India Ltd",
    "Ingram Micro Gujarat",
    "Savex Technologies",
    "Rashi Peripherals",
    "Supertron Electronics",
]


def seed_database(total_movements: int = 50000) -> None:
    db = SessionLocal()
    try:
        print("Clearing existing data...")
        for model in (StockMovement, PurchaseOrder, SalesOrder, WarehouseStock, Product, Warehouse):
            db.execute(delete(model))
        db.commit()

        # 1. Create 3 Regional Warehouses
        warehouses = [
            Warehouse(name="Vadodara Central Hub", city="Vadodara", capacity=50000),
            Warehouse(name="Ahmedabad North Hub", city="Ahmedabad", capacity=75000),
            Warehouse(name="Surat South Hub", city="Surat", capacity=60000),
        ]
        db.add_all(warehouses)
        db.flush()

        # 2. Create 40 Realistic SKUs
        products: list[Product] = []
        sku_counter = 100
        for category, (prefix, low_p, high_p) in CATEGORIES.items():
            for i in range(1, 9):
                sku_counter += 1
                products.append(
                    Product(
                        sku=f"{prefix}-{sku_counter}",
                        name=f"{category[:-1]} Pro Series {i}",
                        category=category,
                        unit_price=round(random.uniform(low_p, high_p), 2),
                        min_stock_level=random.choice([15, 25, 40, 60]),
                    )
                )
        db.add_all(products)
        db.flush()

        now = datetime.now(timezone.utc)
        wh_ids = [w.id for w in warehouses]
        prod_map = {p.id: p for p in products}
        prod_ids = list(prod_map.keys())

        # 3. Initialize Stock Balances
        stock_rows = [
            WarehouseStock(warehouse_id=w_id, product_id=p_id, quantity=random.randint(5, 350))
            for w_id in wh_ids
            for p_id in prod_ids
        ]
        db.add_all(stock_rows)

        # 4. Bulk-Generate 2,500 Purchase Orders
        po_rows = []
        for _ in range(2500):
            p_id = random.choice(prod_ids)
            ordered_at = now - timedelta(days=random.randint(1, 365))
            supplier = random.choice(SUPPLIERS)
            delay_days = random.randint(1, 4) if "Redington" in supplier else random.randint(3, 12)
            po_rows.append(
                PurchaseOrder(
                    supplier_name=supplier,
                    warehouse_id=random.choice(wh_ids),
                    product_id=p_id,
                    quantity=random.randint(20, 200),
                    unit_cost=round(float(prod_map[p_id].unit_price) * 0.78, 2),
                    status=OrderStatus.COMPLETED,
                    ordered_at=ordered_at,
                    received_at=ordered_at + timedelta(days=delay_days),
                )
            )
        db.bulk_save_objects(po_rows)

        # 5. Bulk-Generate 50,000 Historical Stock Movements
        print(f"Generating {total_movements:,} stock movement records...")
        movement_types = [
            MovementType.OUTBOUND,
            MovementType.OUTBOUND,
            MovementType.INBOUND,
            MovementType.TRANSFER_IN,
            MovementType.TRANSFER_OUT,
        ]
        movements = [
            StockMovement(
                warehouse_id=random.choice(wh_ids),
                product_id=random.choice(prod_ids),
                movement_type=random.choice(movement_types),
                quantity=random.randint(1, 45),
                reference_id=f"SEED-{idx:06d}",
                created_at=now - timedelta(minutes=random.randint(1, 525600)),
            )
            for idx in range(total_movements)
        ]
        db.bulk_save_objects(movements)
        db.commit()
        print("Done! Seeded 3 warehouses, 40 SKUs, 2,500 POs, and 50,000+ movements.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()