from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.routes import router as inventory_router
from app.core.config import get_settings
from app.core.database import Base, engine, get_db
from app.models import inventory  # noqa: F401
from app.services.dashboard import render_executive_dashboard

settings = get_settings()
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Multi-Warehouse ERP Inventory & Supply-Chain Analytics API",
)

app.include_router(inventory_router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/dashboard")


@app.get("/dashboard", response_class=HTMLResponse, tags=["Dashboard"])
def executive_dashboard(db: Session = Depends(get_db)):
    return render_executive_dashboard(db)


@app.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "healthy", "database": "connected"}