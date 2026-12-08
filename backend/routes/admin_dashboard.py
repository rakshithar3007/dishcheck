from __future__ import annotations

from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.auth import get_current_admin, require_permissions, resolve_user_permissions
from backend.config import settings
from backend.database import get_db
from backend.models import AdminUser, Category, Dish, DishReview, InventoryItem, Order, OrderItem, Payment

router = APIRouter(prefix="/api/v1/admin", tags=["Admin Dashboard & Analytics"])


def _parse_range(date_range: str, start_date: str | None, end_date: str | None) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if date_range == "today":
        return today_start, now
    if date_range == "7d":
        return today_start - timedelta(days=6), now
    if date_range == "30d":
        return today_start - timedelta(days=29), now
    if date_range == "custom" and start_date and end_date:
        try:
            s = datetime.fromisoformat(start_date).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc)
            e = datetime.fromisoformat(end_date).replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=timezone.utc)
            return s, e
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid custom date format. Use YYYY-MM-DD.") from exc
    return today_start - timedelta(days=29), now


def _aware(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@router.get("/badges")
def get_sidebar_badges(user: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    """Real-time sidebar counts from database."""
    rid = user.restaurant_id
    pending_orders = db.query(Order).filter(Order.restaurant_id == rid, Order.status == "pending").count()
    pending_reviews = db.query(DishReview).filter(DishReview.restaurant_id == rid, DishReview.moderation_status == "pending").count()
    inv_items = db.query(InventoryItem).filter(InventoryItem.restaurant_id == rid).all()
    low_stock = sum(1 for it in inv_items if it.quantity <= it.low_stock_threshold)
    payment_issues = db.query(Payment).filter(Payment.restaurant_id == rid, Payment.status.in_(["failed", "pending", "demo_failed"])).count()
    return {
        "pending_orders": pending_orders,
        "pending_reviews": pending_reviews,
        "low_stock": low_stock,
        "payment_issues": payment_issues,
    }


@router.get("/dashboard")
def get_admin_dashboard(
    date_range: str = Query("30d", pattern="^(today|7d|30d|custom)$"),
    start_date: str | None = None,
    end_date: str | None = None,
    user: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Overview KPIs, live charts, popular dishes, recent orders, and latest reviews from DB."""
    rid = user.restaurant_id
    start_dt, end_dt = _parse_range(date_range, start_date, end_date)
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    orders_all = db.query(Order).filter(Order.restaurant_id == rid).order_by(Order.created_at.desc()).all()
    orders_period = [o for o in orders_all if start_dt <= _aware(o.created_at) <= end_dt]

    payments_all = db.query(Payment).filter(Payment.restaurant_id == rid).all()
    payments_period = [p for p in payments_all if start_dt <= _aware(p.created_at) <= end_dt]

    dishes = db.query(Dish).filter(Dish.restaurant_id == rid, Dish.is_archived.is_(False)).all()
    reviews = db.query(DishReview).filter(DishReview.restaurant_id == rid).order_by(DishReview.created_at.desc()).all()

    demo_order_ids = {
        p.order_id
        for p in payments_all
        if p.payment_mode == "demo" or p.status in {"demo_success", "demo_failed"}
    }
    order_mode_map = {
        p.order_id: p.payment_mode
        for p in sorted(payments_all, key=lambda x: _aware(x.created_at))
    }

    todays_orders = sum(1 for o in orders_all if _aware(o.created_at) >= today_start)
    pending_orders = sum(1 for o in orders_period if o.status == "pending")
    completed_orders = sum(1 for o in orders_period if o.status == "completed")

    # Actual revenue excludes cancelled orders and ALL demo transactions
    valid_revenue_orders = [
        o
        for o in orders_period
        if o.status != "cancelled" and o.id not in demo_order_ids and not str(o.payment_status).startswith("demo_")
    ]
    total_revenue = sum((o.total_amount for o in valid_revenue_orders), Decimal("0.00"))

    live_payments = [p for p in payments_period if p.payment_mode != "demo" and not str(p.status).startswith("demo_")]
    demo_payments = [p for p in payments_period if p.payment_mode == "demo" or str(p.status).startswith("demo_")]

    successful_payments = sum(1 for p in live_payments if p.status == "successful")
    failed_or_pending_payments = sum(1 for p in live_payments if p.status in {"failed", "pending"})
    demo_successful_count = sum(1 for p in demo_payments if p.status == "demo_success")
    demo_failed_count = sum(1 for p in demo_payments if p.status == "demo_failed")
    demo_volume = sum((p.amount for p in demo_payments if p.status == "demo_success"), Decimal("0.00"))

    available_dishes = sum(1 for d in dishes if d.is_available)
    unavailable_dishes = len(dishes) - available_dishes

    approved_ratings = [r.overall_rating for r in reviews if r.moderation_status == "approved" and r.overall_rating is not None]
    avg_rating = round(sum(approved_ratings) / len(approved_ratings), 2) if approved_ratings else 0.0

    # Daily revenue & order series across filtered window (revenue excludes demo transactions)
    daily_buckets: dict[str, dict] = defaultdict(lambda: {"orders": 0, "revenue": Decimal("0.00")})
    for o in orders_period:
        day_key = _aware(o.created_at).strftime("%Y-%m-%d")
        daily_buckets[day_key]["orders"] += 1
        if o.status != "cancelled" and o.id not in demo_order_ids and not str(o.payment_status).startswith("demo_"):
            daily_buckets[day_key]["revenue"] += o.total_amount

    chart_series = [
        {"date": k, "orders": v["orders"], "revenue": float(v["revenue"])}
        for k, v in sorted(daily_buckets.items())
    ]

    # Popular dishes from non-cancelled OrderItems; revenue reflects live transactions only
    period_order_ids = {o.id for o in orders_period if o.status != "cancelled"}
    live_period_ids = {o.id for o in valid_revenue_orders}
    dish_counts: dict[str, dict] = defaultdict(lambda: {"name": "", "qty": 0, "revenue": Decimal("0.00")})
    if period_order_ids:
        items = db.query(OrderItem).filter(OrderItem.order_id.in_(list(period_order_ids))).all()
        for it in items:
            key = it.dish_id or it.dish_name_snapshot
            dish_counts[key]["name"] = it.dish_name_snapshot
            dish_counts[key]["qty"] += it.quantity
            if it.order_id in live_period_ids:
                dish_counts[key]["revenue"] += it.line_total

    popular_dishes = sorted(
        [{"dish_id": k, "name": v["name"], "quantity": v["qty"], "revenue": float(v["revenue"])} for k, v in dish_counts.items()],
        key=lambda x: x["quantity"],
        reverse=True,
    )[:6]

    dish_name_lookup = {d.id: d.name for d in dishes}
    recent_orders = [
        {
            "id": o.id,
            "customer_name": o.customer_name,
            "table_number": o.table_number,
            "total_amount": float(o.total_amount),
            "status": o.status,
            "payment_status": o.payment_status,
            "payment_mode": order_mode_map.get(o.id, "razorpay"),
            "created_at": o.created_at.isoformat() if o.created_at else None,
        }
        for o in orders_all[:8]
    ]

    latest_reviews = [
        {
            "id": r.id,
            "dish_name": dish_name_lookup.get(r.dish_id, r.dish_id),
            "customer_name": r.customer_name,
            "overall_rating": r.overall_rating,
            "comment": r.comment,
            "moderation_status": r.moderation_status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in reviews[:6]
    ]

    return {
        "date_range": date_range,
        "payment_mode": settings.PAYMENT_MODE,
        "metrics": {
            "total_orders": len(orders_period),
            "todays_orders": todays_orders,
            "pending_orders": pending_orders,
            "completed_orders": completed_orders,
            "total_revenue": float(total_revenue),
            "successful_payments": successful_payments,
            "failed_or_pending_payments": failed_or_pending_payments,
            "demo_payments_count": len(demo_payments),
            "demo_successful_payments": demo_successful_count,
            "demo_failed_payments": demo_failed_count,
            "demo_volume": float(demo_volume),
            "total_menu_items": len(dishes),
            "available_dishes": available_dishes,
            "unavailable_dishes": unavailable_dishes,
            "total_reviews": len(reviews),
            "average_dish_rating": avg_rating,
        },
        "chart_series": chart_series,
        "popular_dishes": popular_dishes,
        "recent_orders": recent_orders,
        "latest_reviews": latest_reviews,
        "availability_summary": [
            {"id": d.id, "name": d.name, "is_available": d.is_available, "price": float(d.price)}
            for d in dishes
        ],
    }


def _compute_analytics_payload(
    rid: str,
    start_dt: datetime,
    end_dt: datetime,
    db: Session,
) -> dict:
    demo_order_ids = {
        p.order_id
        for p in db.query(Payment).filter(Payment.restaurant_id == rid).all()
        if p.payment_mode == "demo" or p.status in {"demo_success", "demo_failed"}
    }
    orders = [
        o
        for o in db.query(Order).filter(Order.restaurant_id == rid).all()
        if start_dt <= _aware(o.created_at) <= end_dt
        and o.status != "cancelled"
        and o.id not in demo_order_ids
        and not str(o.payment_status).startswith("demo_")
    ]
    dishes = db.query(Dish).filter(Dish.restaurant_id == rid, Dish.is_archived.is_(False)).all()
    categories = {c.id: c.name for c in db.query(Category).filter(Category.restaurant_id == rid).all()}
    reviews = db.query(DishReview).filter(DishReview.restaurant_id == rid).all()

    total_sales = sum((o.total_amount for o in orders), Decimal("0.00"))
    order_count = len(orders)
    aov = round(float(total_sales) / order_count, 2) if order_count else 0.0

    # Payment method breakdown
    pay_methods: dict[str, dict] = defaultdict(lambda: {"count": 0, "amount": Decimal("0.00")})
    for o in orders:
        pay_methods[o.payment_method]["count"] += 1
        pay_methods[o.payment_method]["amount"] += o.total_amount

    # Revenue trends
    daily_trend: dict[str, dict] = defaultdict(lambda: {"orders": 0, "sales": Decimal("0.00")})
    for o in orders:
        k = _aware(o.created_at).strftime("%Y-%m-%d")
        daily_trend[k]["orders"] += 1
        daily_trend[k]["sales"] += o.total_amount

    # Dish & Category sales
    dish_stats = {
        d.id: {
            "dish_id": d.id,
            "name": d.name,
            "category": categories.get(d.category_id, "Uncategorized"),
            "ordered_qty": 0,
            "sales": Decimal("0.00"),
            "review_count": 0,
            "avg_rating": 0.0,
        }
        for d in dishes
    }

    order_ids = [o.id for o in orders]
    cat_sales: dict[str, dict] = defaultdict(lambda: {"quantity": 0, "sales": Decimal("0.00")})
    if order_ids:
        items = db.query(OrderItem).filter(OrderItem.order_id.in_(order_ids)).all()
        for it in items:
            if it.dish_id and it.dish_id in dish_stats:
                st = dish_stats[it.dish_id]
                st["ordered_qty"] += it.quantity
                st["sales"] += it.line_total
                cat_name = st["category"]
                cat_sales[cat_name]["quantity"] += it.quantity
                cat_sales[cat_name]["sales"] += it.line_total

    revs_by_dish: dict[str, list[int]] = defaultdict(list)
    total_approved_by_dish: dict[str, int] = defaultdict(int)
    for r in reviews:
        if r.moderation_status == "approved":
            total_approved_by_dish[r.dish_id] += 1
            if r.overall_rating is not None:
                revs_by_dish[r.dish_id].append(r.overall_rating)

    for did, st in dish_stats.items():
        rlist = revs_by_dish.get(did, [])
        st["review_count"] = total_approved_by_dish.get(did, 0)
        st["avg_rating"] = round(sum(rlist) / len(rlist), 2) if rlist else 0.0

    all_dish_rows = [
        {**v, "sales": float(v["sales"])}
        for v in dish_stats.values()
    ]
    most_popular = sorted(all_dish_rows, key=lambda x: (x["ordered_qty"], x["sales"]), reverse=True)[:8]
    least_ordered = sorted(all_dish_rows, key=lambda x: (x["ordered_qty"], x["sales"]))[:8]
    most_reviewed = sorted(all_dish_rows, key=lambda x: (x["review_count"], x["avg_rating"]), reverse=True)[:8]

    return {
        "total_sales": float(total_sales),
        "order_count": order_count,
        "average_order_value": aov,
        "revenue_trends": [{"date": k, "orders": v["orders"], "sales": float(v["sales"])} for k, v in sorted(daily_trend.items())],
        "category_sales": [{"category": k, "quantity": v["quantity"], "sales": float(v["sales"])} for k, v in sorted(cat_sales.items())],
        "payment_breakdown": [{"method": k, "count": v["count"], "amount": float(v["amount"])} for k, v in pay_methods.items()],
        "most_popular_dishes": most_popular,
        "least_ordered_dishes": least_ordered,
        "most_reviewed_dishes": most_reviewed,
    }


@router.get("/analytics")
def get_analytics(
    date_range: str = Query("30d", pattern="^(today|7d|30d|custom)$"),
    start_date: str | None = None,
    end_date: str | None = None,
    user: AdminUser = Depends(require_permissions("analytics.read")),
    db: Session = Depends(get_db),
):
    start_dt, end_dt = _parse_range(date_range, start_date, end_date)
    return _compute_analytics_payload(user.restaurant_id, start_dt, end_dt, db)


@router.get("/analytics/export")
def export_analytics_csv(
    date_range: str = Query("30d", pattern="^(today|7d|30d|custom)$"),
    start_date: str | None = None,
    end_date: str | None = None,
    user: AdminUser = Depends(require_permissions("analytics.export")),
    db: Session = Depends(get_db),
):
    start_dt, end_dt = _parse_range(date_range, start_date, end_date)
    data = _compute_analytics_payload(user.restaurant_id, start_dt, end_dt, db)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Label", "Count / Quantity", "Amount / Rating"])
    writer.writerow(["Summary", "Total Sales", data["order_count"], data["total_sales"]])
    writer.writerow(["Summary", "Average Order Value", "", data["average_order_value"]])
    for row in data["category_sales"]:
        writer.writerow(["Category Sales", row["category"], row["quantity"], row["sales"]])
    for row in data["payment_breakdown"]:
        writer.writerow(["Payment Method", row["method"], row["count"], row["amount"]])
    for row in data["most_popular_dishes"]:
        writer.writerow(["Dish Performance", row["name"], row["ordered_qty"], row["sales"]])

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="dishcheck-analytics-{date_range}.csv"'},
    )
