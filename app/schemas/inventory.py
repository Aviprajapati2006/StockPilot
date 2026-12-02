from datetime import datetime
from pydantic import BaseModel, Field
from app.models.inventory import OrderStatus


class WarehouseCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, examples=["Vadodara Central Hub"])
    city: str = Field(..., min_length=2, max_length=100, examples=["Vadodara"])
    capacity: int = Field(default=10000, gt=0)


class WarehouseResponse(WarehouseCreate):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=2, max_length=50, examples=["DELL-XPS-15"])
    name: str = Field(..., min_length=2, max_length=150, examples=["Dell XPS 15 Laptop"])
    category: str = Field(..., min_length=2, max_length=80, examples=["Laptops"])
    unit_price: float = Field(..., gt=0, examples=[115000.0])
    min_stock_level: int = Field(default=10, ge=0)


class ProductResponse(ProductCreate):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class StockBalanceResponse(BaseModel):
    warehouse_id: int
    warehouse_name: str
    product_id: int
    sku: str
    product_name: str
    quantity: int
    min_stock_level: int
    is_low_stock: bool


class StockTransferRequest(BaseModel):
    from_warehouse_id: int
    to_warehouse_id: int
    product_id: int
    quantity: int = Field(..., gt=0)


class PurchaseOrderCreate(BaseModel):
    supplier_name: str = Field(..., min_length=2, max_length=120, examples=["Redington India"])
    warehouse_id: int
    product_id: int
    quantity: int = Field(..., gt=0)
    unit_cost: float = Field(..., gt=0)


class PurchaseOrderResponse(PurchaseOrderCreate):
    id: int
    status: OrderStatus
    ordered_at: datetime
    received_at: datetime | None

    model_config = {"from_attributes": True}


class SalesOrderCreate(BaseModel):
    customer_name: str = Field(..., min_length=2, max_length=120, examples=["Reliance Digital Vadodara"])
    warehouse_id: int
    product_id: int
    quantity: int = Field(..., gt=0)
    selling_price: float = Field(..., gt=0)


class SalesOrderResponse(SalesOrderCreate):
    id: int
    status: OrderStatus
    created_at: datetime
    dispatched_at: datetime | None

    model_config = {"from_attributes": True}