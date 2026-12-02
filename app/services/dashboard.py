import pandas as pd
import plotly.express as px
import plotly.io as pio
from sqlalchemy.orm import Session
from app.services.analytics import (
    compute_abc_xyz_classification,
    compute_reorder_recommendations,
    compute_supplier_sla_metrics,
)


def render_executive_dashboard(db: Session) -> str:
    abc_data = compute_abc_xyz_classification(db)
    sla_data = compute_supplier_sla_metrics(db)
    reorder_data = compute_reorder_recommendations(db)

    abc_df = pd.DataFrame(abc_data)
    sla_df = pd.DataFrame(sla_data)

    total_revenue = f"₹{abc_df['total_revenue'].sum():,.0f}" if not abc_df.empty else "₹0"
    a_skus = int((abc_df["abc_class"] == "A").sum()) if not abc_df.empty else 0
    urgent_reorders = len(reorder_data)
    best_supplier = sla_df.iloc[0]["supplier_name"] if not sla_df.empty else "N/A"

    # Chart 1: Revenue by Category & ABC Class
    if not abc_df.empty:
        fig_abc = px.bar(
            abc_df,
            x="category",
            y="total_revenue",
            color="abc_class",
            title="Revenue Contribution by Category & ABC Tier",
            labels={"total_revenue": "Revenue (INR)", "category": "Product Category", "abc_class": "ABC Tier"},
            template="plotly_dark",
        )
        chart_abc_html = pio.to_html(fig_abc, full_html=False, include_plotlyjs="cdn")
    else:
        chart_abc_html = "<p>No outbound sales data available yet.</p>"

    # Chart 2: Supplier p50 vs p95 Delivery Lead Time
    if not sla_df.empty:
        sla_melted = sla_df.melt(
            id_vars=["supplier_name"],
            value_vars=["p50_lead_days", "p95_lead_days"],
            var_name="Metric",
            value_name="Days",
        )
        fig_sla = px.bar(
            sla_melted,
            x="supplier_name",
            y="Days",
            color="Metric",
            barmode="group",
            title="Supplier Delivery SLA: Median (p50) vs Tail Latency (p95)",
            labels={"supplier_name": "Vendor", "Days": "Lead Time (Days)"},
            template="plotly_dark",
        )
        chart_sla_html = pio.to_html(fig_sla, full_html=False, include_plotlyjs=False)
    else:
        chart_sla_html = "<p>No completed purchase orders available yet.</p>"

    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8" />
        <title>StockPilot Supply-Chain Analytics</title>
        <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; }}
            .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px; }}
            .header a {{ color: #38bdf8; text-decoration: none; font-weight: 600; }}
            .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }}
            .card {{ background: #1e293b; padding: 18px; border-radius: 10px; border: 1px solid #334155; }}
            .card .label {{ font-size: 13px; color: #94a3b8; }}
            .card .value {{ font-size: 24px; font-weight: 700; margin-top: 6px; color: #38bdf8; }}
            .charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
            .chart-box {{ background: #1e293b; padding: 14px; border-radius: 10px; border: 1px solid #334155; }}
        </style>
    </head>
    <body>
        <div class="header">
            <h1>StockPilot Executive Supply-Chain Dashboard</h1>
            <a href="/docs">Open API Swagger Docs &rarr;</a>
        </div>
        <div class="kpis">
            <div class="card"><div class="label">Total Outbound Value</div><div class="value">{total_revenue}</div></div>
            <div class="card"><div class="label">Tier-A High-Value SKUs</div><div class="value">{a_skus} SKUs</div></div>
            <div class="card"><div class="label">Urgent Warehouse Restocks</div><div class="value">{urgent_reorders} Alerts</div></div>
            <div class="card"><div class="label">Fastest SLA Supplier</div><div class="value" style="font-size:18px;">{best_supplier}</div></div>
        </div>
        <div class="charts">
            <div class="chart-box">{chart_abc_html}</div>
            <div class="chart-box">{chart_sla_html}</div>
        </div>
    </body>
    </html>
    """