from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.analytics import (
    compute_abc_xyz_classification,
    compute_reorder_recommendations,
    compute_supplier_sla_metrics,
)

from app.core.database import get_db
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
from app.schemas.inventory import (
    ProductCreate,
    ProductResponse,
    PurchaseOrderCreate,
    PurchaseOrderResponse,
    SalesOrderCreate,
    SalesOrderResponse,
    StockBalanceResponse,
    StockTransferRequest,
    WarehouseCreate,
    WarehouseResponse,
)

router = APIRouter()


def _get_or_create_stock_locked(db: Session, warehouse_id: int, product_id: int) -> WarehouseStock:
    stmt = (
        select(WarehouseStock)
        .where(
            WarehouseStock.warehouse_id == warehouse_id,
            WarehouseStock.product_id == product_id,
        )
        .with_for_update()
    )
    stock = db.scalar(stmt)
    if not stock:
        stock = WarehouseStock(warehouse_id=warehouse_id, product_id=product_id, quantity=0)
        db.add(stock)
        db.flush()
    return stock


@router.post("/warehouses", response_model=WarehouseResponse, status_code=status.HTTP_201_CREATED, tags=["Warehouses"])
def create_warehouse(payload: WarehouseCreate, db: Session = Depends(get_db)):
    if db.scalar(select(Warehouse).where(Warehouse.name == payload.name)):
        raise HTTPException(status_code=400, detail="Warehouse with this name already exists")
    wh = Warehouse(**payload.model_dump())
    db.add(wh)
    db.commit()
    db.refresh(wh)
    return wh


@router.get("/warehouses", response_model=list[WarehouseResponse], tags=["Warehouses"])
def list_warehouses(db: Session = Depends(get_db)):
    return list(db.scalars(select(Warehouse)).all())


@router.post("/products", response_model=ProductResponse, status_code=status.HTTP_201_CREATED, tags=["Products"])
def create_product(payload: ProductCreate, db: Session = Depends(get_db)):
    if db.scalar(select(Product).where(Product.sku == payload.sku)):
        raise HTTPException(status_code=400, detail="SKU already exists")
    prod = Product(**payload.model_dump())
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return prod


@router.get("/products", response_model=list[ProductResponse], tags=["Products"])
def list_products(db: Session = Depends(get_db)):
    return list(db.scalars(select(Product)).all())


@router.get("/stock", response_model=list[StockBalanceResponse], tags=["Inventory & Transfers"])
def get_all_stock(db: Session = Depends(get_db)):
    rows = db.execute(
        select(WarehouseStock, Warehouse, Product)
        .join(Warehouse, WarehouseStock.warehouse_id == Warehouse.id)
        .join(Product, WarehouseStock.product_id == Product.id)
    ).all()

    return [
        StockBalanceResponse(
            warehouse_id=wh.id,
            warehouse_name=wh.name,
            product_id=prod.id,
            sku=prod.sku,
            product_name=prod.name,
            quantity=ws.quantity,
            min_stock_level=prod.min_stock_level,
            is_low_stock=ws.quantity < prod.min_stock_level,
        )
        for ws, wh, prod in rows
    ]


@router.post("/stock/transfer", tags=["Inventory & Transfers"])
def transfer_stock(payload: StockTransferRequest, db: Session = Depends(get_db)):
    if payload.from_warehouse_id == payload.to_warehouse_id:
        raise HTTPException(status_code=400, detail="Source and destination warehouses must differ")

    source_stock = _get_or_create_stock_locked(db, payload.from_warehouse_id, payload.product_id)
    if source_stock.quantity < payload.quantity:
        raise HTTPException(status_code=400, detail="Insufficient stock in source warehouse")

    dest_stock = _get_or_create_stock_locked(db, payload.to_warehouse_id, payload.product_id)

    source_stock.quantity -= payload.quantity
    dest_stock.quantity += payload.quantity

    ref = f"TRF-{payload.from_warehouse_id}-TO-{payload.to_warehouse_id}"
    db.add_all(
        [
            StockMovement(
                warehouse_id=payload.from_warehouse_id,
                product_id=payload.product_id,
                movement_type=MovementType.TRANSFER_OUT,
                quantity=payload.quantity,
                reference_id=ref,
            ),
            StockMovement(
                warehouse_id=payload.to_warehouse_id,
                product_id=payload.product_id,
                movement_type=MovementType.TRANSFER_IN,
                quantity=payload.quantity,
                reference_id=ref,
            ),
        ]
    )
    db.commit()
    return {"message": "Transfer completed", "reference": ref, "transferred_qty": payload.quantity}


@router.post("/purchases", response_model=PurchaseOrderResponse, status_code=status.HTTP_201_CREATED, tags=["Purchases"])
def create_purchase_order(payload: PurchaseOrderCreate, db: Session = Depends(get_db)):
    if not db.get(Warehouse, payload.warehouse_id) or not db.get(Product, payload.product_id):
        raise HTTPException(status_code=404, detail="Warehouse or Product not found")
    po = PurchaseOrder(**payload.model_dump())
    db.add(po)
    db.commit()
    db.refresh(po)
    return po


@router.post("/purchases/{po_id}/receive", response_model=PurchaseOrderResponse, tags=["Purchases"])
def receive_purchase_order(po_id: int, db: Session = Depends(get_db)):
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    if po.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail=f"Cannot receive order with status {po.status}")

    stock = _get_or_create_stock_locked(db, po.warehouse_id, po.product_id)
    stock.quantity += po.quantity
    po.status = OrderStatus.COMPLETED
    po.received_at = datetime.now(timezone.utc)

    db.add(
        StockMovement(
            warehouse_id=po.warehouse_id,
            product_id=po.product_id,
            movement_type=MovementType.INBOUND,
            quantity=po.quantity,
            reference_id=f"PO-{po.id}",
        )
    )
    db.commit()
    db.refresh(po)
    return po


@router.post("/sales", response_model=SalesOrderResponse, status_code=status.HTTP_201_CREATED, tags=["Sales"])
def create_sales_order(payload: SalesOrderCreate, db: Session = Depends(get_db)):
    if not db.get(Warehouse, payload.warehouse_id) or not db.get(Product, payload.product_id):
        raise HTTPException(status_code=404, detail="Warehouse or Product not found")
    so = SalesOrder(**payload.model_dump())
    db.add(so)
    db.commit()
    db.refresh(so)
    return so


@router.post("/sales/{so_id}/dispatch", response_model=SalesOrderResponse, tags=["Sales"])
def dispatch_sales_order(so_id: int, db: Session = Depends(get_db)):
    so = db.scalar(select(SalesOrder).where(SalesOrder.id == so_id).with_for_update())
    if not so:
        raise HTTPException(status_code=404, detail="Sales order not found")
    if so.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail=f"Cannot dispatch order with status {so.status}")

    stock = _get_or_create_stock_locked(db, so.warehouse_id, so.product_id)
    if stock.quantity < so.quantity:
        raise HTTPException(status_code=400, detail="Insufficient stock to dispatch order")

    stock.quantity -= so.quantity
    so.status = OrderStatus.COMPLETED
    so.dispatched_at = datetime.now(timezone.utc)

    db.add(
        StockMovement(
            warehouse_id=so.warehouse_id,
            product_id=so.product_id,
            movement_type=MovementType.OUTBOUND,
            quantity=so.quantity,
            reference_id=f"SO-{so.id}",
        )
    )
    db.commit()
    db.refresh(so)
    return so


@router.get("/alerts/low-stock", response_model=list[StockBalanceResponse], tags=["Alerts"])
def get_low_stock_alerts(db: Session = Depends(get_db)):
    rows = db.execute(
        select(WarehouseStock, Warehouse, Product)
        .join(Warehouse, WarehouseStock.warehouse_id == Warehouse.id)
        .join(Product, WarehouseStock.product_id == Product.id)
        .where(WarehouseStock.quantity < Product.min_stock_level)
    ).all()

    return [
        StockBalanceResponse(
            warehouse_id=wh.id,
            warehouse_name=wh.name,
            product_id=prod.id,
            sku=prod.sku,
            product_name=prod.name,
            quantity=ws.quantity,
            min_stock_level=prod.min_stock_level,
            is_low_stock=True,
        )
        for ws, wh, prod in rows
    ]

# --- 7. Supply-Chain Analytics Endpoints ---
@router.get("/analytics/abc-xyz", tags=["Supply-Chain Analytics"])
def get_abc_xyz_analysis(db: Session = Depends(get_db)):
    return compute_abc_xyz_classification(db)


@router.get("/analytics/supplier-sla", tags=["Supply-Chain Analytics"])
def get_supplier_sla_analysis(db: Session = Depends(get_db)):
    return compute_supplier_sla_metrics(db)


@router.get("/analytics/reorder-recommendations", tags=["Supply-Chain Analytics"])
def get_reorder_recommendations(db: Session = Depends(get_db)):
    return compute_reorder_recommendations(db)