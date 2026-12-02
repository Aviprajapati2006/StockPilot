import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.inventory import (
    MovementType,
    OrderStatus,
    Product,
    PurchaseOrder,
    StockMovement,
    Warehouse,
    WarehouseStock,
)


def compute_abc_xyz_classification(db: Session) -> list[dict]:
    """Classify SKUs by revenue contribution (ABC) and demand volatility (XYZ)."""
    stmt = (
        select(
            StockMovement.product_id,
            StockMovement.quantity,
            StockMovement.created_at,
            Product.sku,
            Product.name,
            Product.category,
            Product.unit_price,
        )
        .join(Product, StockMovement.product_id == Product.id)
        .where(StockMovement.movement_type == MovementType.OUTBOUND)
    )
    rows = db.execute(stmt).all()
    if not rows:
        return []

    df = pd.DataFrame(
        rows,
        columns=["product_id", "quantity", "created_at", "sku", "name", "category", "unit_price"],
    )
    df["unit_price"] = df["unit_price"].astype(float)
    df["revenue"] = df["quantity"] * df["unit_price"]
    df["month"] = pd.to_datetime(df["created_at"]).dt.tz_localize(None).dt.to_period("M")

    # ABC: Cumulative Revenue Share
    sku_rev = (
        df.groupby(["product_id", "sku", "name", "category"], as_index=False)
        .agg(total_units_sold=("quantity", "sum"), total_revenue=("revenue", "sum"))
        .sort_values("total_revenue", ascending=False)
    )
    sku_rev["cum_share"] = sku_rev["total_revenue"].cumsum() / sku_rev["total_revenue"].sum()
    sku_rev["abc_class"] = np.select(
        [sku_rev["cum_share"] <= 0.70, sku_rev["cum_share"] <= 0.90],
        ["A", "B"],
        default="C",
    )

    # XYZ: Coefficient of Variation (CV = std / mean) across monthly demand
    monthly = df.groupby(["product_id", "month"], as_index=False)["quantity"].sum()
    volatility = monthly.groupby("product_id", as_index=False).agg(
        mean_monthly_qty=("quantity", "mean"),
        std_monthly_qty=("quantity", "std"),
    )
    volatility["std_monthly_qty"] = volatility["std_monthly_qty"].fillna(0.0)
    volatility["cv"] = np.where(
        volatility["mean_monthly_qty"] > 0,
        volatility["std_monthly_qty"] / volatility["mean_monthly_qty"],
        0.0,
    )
    volatility["xyz_class"] = np.select(
        [volatility["cv"] <= 0.5, volatility["cv"] <= 1.0],
        ["X", "Y"],
        default="Z",
    )

    merged = sku_rev.merge(volatility[["product_id", "cv", "xyz_class"]], on="product_id")
    merged["segment"] = merged["abc_class"] + merged["xyz_class"]
    merged["total_revenue"] = merged["total_revenue"].round(2)
    merged["cv"] = merged["cv"].round(3)

    return merged[
        ["sku", "name", "category", "total_units_sold", "total_revenue", "abc_class", "xyz_class", "segment", "cv"]
    ].to_dict(orient="records")


def compute_supplier_sla_metrics(db: Session) -> list[dict]:
    """Compute p50 and p95 vendor delivery lead times in days."""
    stmt = select(
        PurchaseOrder.supplier_name,
        PurchaseOrder.ordered_at,
        PurchaseOrder.received_at,
        PurchaseOrder.quantity,
        PurchaseOrder.unit_cost,
    ).where(PurchaseOrder.status == OrderStatus.COMPLETED, PurchaseOrder.received_at.is_not(None))

    rows = db.execute(stmt).all()
    if not rows:
        return []

    df = pd.DataFrame(rows, columns=["supplier_name", "ordered_at", "received_at", "quantity", "unit_cost"])
    df["lead_time_days"] = (
        pd.to_datetime(df["received_at"]) - pd.to_datetime(df["ordered_at"])
    ).dt.total_seconds() / 86400.0
    df["order_value"] = df["quantity"] * df["unit_cost"].astype(float)

    summary = (
        df.groupby("supplier_name", as_index=False)
        .agg(
            completed_orders=("lead_time_days", "count"),
            total_spend=("order_value", "sum"),
            p50_lead_days=("lead_time_days", lambda s: float(np.percentile(s, 50))),
            p95_lead_days=("lead_time_days", lambda s: float(np.percentile(s, 95))),
        )
        .sort_values("p95_lead_days", ascending=True)
    )
    summary["total_spend"] = summary["total_spend"].round(2)
    summary["p50_lead_days"] = summary["p50_lead_days"].round(2)
    summary["p95_lead_days"] = summary["p95_lead_days"].round(2)

    return summary.to_dict(orient="records")


def compute_reorder_recommendations(db: Session, service_level_z: float = 1.65) -> list[dict]:
    """Calculate dynamic reorder points using demand volatility and 95% service-level safety stock."""
    mov_stmt = select(
        StockMovement.warehouse_id,
        StockMovement.product_id,
        StockMovement.quantity,
        StockMovement.created_at,
    ).where(StockMovement.movement_type == MovementType.OUTBOUND)
    mov_rows = db.execute(mov_stmt).all()

    stock_stmt = (
        select(
            WarehouseStock.warehouse_id,
            Warehouse.name.label("warehouse_name"),
            WarehouseStock.product_id,
            Product.sku,
            Product.name.label("product_name"),
            WarehouseStock.quantity.label("current_stock"),
        )
        .join(Warehouse, WarehouseStock.warehouse_id == Warehouse.id)
        .join(Product, WarehouseStock.product_id == Product.id)
    )
    stock_rows = db.execute(stock_stmt).all()
    if not mov_rows or not stock_rows:
        return []

    mov_df = pd.DataFrame(mov_rows, columns=["warehouse_id", "product_id", "quantity", "created_at"])
    mov_df["date"] = pd.to_datetime(mov_df["created_at"]).dt.date

    daily = mov_df.groupby(["warehouse_id", "product_id", "date"], as_index=False)["quantity"].sum()
    demand_stats = daily.groupby(["warehouse_id", "product_id"], as_index=False).agg(
        avg_daily_demand=("quantity", "mean"),
        std_daily_demand=("quantity", "std"),
    )
    demand_stats["std_daily_demand"] = demand_stats["std_daily_demand"].fillna(0.0)

    stock_df = pd.DataFrame(
        stock_rows,
        columns=["warehouse_id", "warehouse_name", "product_id", "sku", "product_name", "current_stock"],
    )
    merged = stock_df.merge(demand_stats, on=["warehouse_id", "product_id"], how="inner")

    avg_lead_days = 5.0
    merged["safety_stock"] = np.ceil(service_level_z * merged["std_daily_demand"] * np.sqrt(avg_lead_days)).astype(int)
    merged["dynamic_reorder_point"] = np.ceil(
        (merged["avg_daily_demand"] * avg_lead_days) + merged["safety_stock"]
    ).astype(int)
    merged["recommended_order_qty"] = np.maximum(
        0, (merged["dynamic_reorder_point"] * 2) - merged["current_stock"]
    ).astype(int)
    merged["avg_daily_demand"] = merged["avg_daily_demand"].round(2)

    urgent = merged[merged["current_stock"] < merged["dynamic_reorder_point"]].sort_values(
        "recommended_order_qty", ascending=False
    )
    return urgent[
        [
            "warehouse_id",
            "warehouse_name",
            "product_id",
            "sku",
            "product_name",
            "current_stock",
            "avg_daily_demand",
            "safety_stock",
            "dynamic_reorder_point",
            "recommended_order_qty",
        ]
    ].to_dict(orient="records")