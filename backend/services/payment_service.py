from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import hashlib
import hmac
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models import Order, Payment

DEMO_METHOD_CODES = {
    "upi": "UPI",
    "card": "CARD",
    "netbanking": "NETB",
    "cod": "COD",
    "pay_at_table": "TBL",
}


class BasePaymentService(ABC):
    """Payment provider abstraction allowing seamless switching between Demo and Razorpay modes."""

    mode_name: str = "demo"

    @abstractmethod
    def create_initial_payment(self, order: Order, payment_method: str) -> Payment:
        """Build the initial Payment record when an order is created."""

    @abstractmethod
    def build_checkout_instructions(self, order: Order, payment: Payment, is_offline: bool) -> dict:
        """Return non-sensitive checkout initialization metadata for the frontend."""

    @abstractmethod
    def verify_or_complete_payment(
        self,
        db: Session,
        order: Order,
        payment_method: str,
        payload_data: dict,
    ) -> dict:
        """Verify live gateway response or process payment completion."""


class DemoPaymentService(BasePaymentService):
    """Simulated demonstration payment processor (never moves real money or mimics real Razorpay signatures)."""

    mode_name = "demo"

    def create_initial_payment(self, order: Order, payment_method: str) -> Payment:
        is_offline = payment_method in {"cod", "pay_at_table"}
        code = DEMO_METHOD_CODES.get(payment_method, "DEMO")
        now_iso = datetime.now(timezone.utc).isoformat()
        provider = f"demo_{payment_method}" if is_offline else "demo"
        txn_ref = f"DEMO-{code}-{order.id}" if is_offline else None

        return Payment(
            id=f"PAY-{uuid.uuid4().hex[:8].upper()}",
            order_id=order.id,
            restaurant_id=order.restaurant_id,
            payment_method=payment_method,
            payment_mode="demo",
            gateway_provider=provider,
            gateway_order_id=None,
            transaction_ref=txn_ref,
            amount=order.total_amount,
            status="pending",
            verified_by_gateway=False,
            gateway_payload={
                "mode": "demo",
                "offline": is_offline,
                "initiated_at": now_iso,
            },
        )

    def build_checkout_instructions(self, order: Order, payment: Payment, is_offline: bool) -> dict:
        return {
            "confirmed": is_offline,
            "payment_mode": "demo",
            "key_id": None,
            "gateway_order_id": None,
            "transaction_ref": payment.transaction_ref,
        }

    def verify_or_complete_payment(
        self,
        db: Session,
        order: Order,
        payment_method: str,
        payload_data: dict,
    ) -> dict:
        if settings.PAYMENT_MODE != "demo":
            raise HTTPException(
                status_code=403,
                detail="Demo payment processing is disabled while PAYMENT_MODE is set to razorpay.",
            )

        if order.payment_status in {"demo_success", "successful"}:
            raise HTTPException(status_code=409, detail="Payment has already been completed for this order.")

        outcome = str(payload_data.get("simulate_outcome") or "success").strip().lower()
        if outcome not in {"success", "fail"}:
            raise HTTPException(status_code=400, detail="Invalid simulated outcome.")

        method_code = DEMO_METHOD_CODES.get(payment_method, "DEMO")
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        demo_txn_ref = f"DEMO-TXN-{method_code}-{now_dt.strftime('%y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        method_label = str(payload_data.get("method_label") or payment_method.upper()).strip()[:120]
        raw_reason = str(payload_data.get("failure_reason") or "").strip()[:255]
        failure_reason = raw_reason or "Simulated bank decline requested in Demo Mode (no money deducted)."

        latest_payment = (
            db.query(Payment)
            .filter(Payment.order_id == order.id)
            .order_by(Payment.created_at.desc())
            .first()
        )

        # Preserve prior failed attempts in DB; reuse only the initial pending placeholder
        if latest_payment and latest_payment.status == "pending":
            payment = latest_payment
        else:
            payment = Payment(
                id=f"PAY-{uuid.uuid4().hex[:8].upper()}",
                order_id=order.id,
                restaurant_id=order.restaurant_id,
                amount=order.total_amount,
            )
            db.add(payment)

        next_status = "demo_success" if outcome == "success" else "demo_failed"
        payment.payment_method = payment_method
        payment.payment_mode = "demo"
        payment.gateway_provider = "demo"
        payment.gateway_order_id = None
        payment.transaction_ref = demo_txn_ref
        payment.status = next_status
        payment.verified_by_gateway = False
        payment.gateway_payload = {
            "mode": "demo",
            "method_label": method_label,
            "simulated_outcome": outcome,
            "failure_reason": failure_reason if outcome == "fail" else None,
            "processed_at": now_iso,
        }

        order.payment_method = payment_method
        order.payment_status = next_status
        history = list(order.status_history or [])
        history.append(
            {
                "status": order.status,
                "at": now_iso,
                "by": "demo_payment",
                "note": (
                    f"Demo payment succeeded ({method_label}) · Ref: {demo_txn_ref}"
                    if outcome == "success"
                    else f"Demo payment failed ({method_label}): {failure_reason} · Ref: {demo_txn_ref}"
                ),
            }
        )
        order.status_history = history
        db.commit()
        db.refresh(order)
        db.refresh(payment)

        return {
            "paid": outcome == "success",
            "payment_mode": "demo",
            "payment_status": next_status,
            "payment_id": payment.id,
            "transaction_ref": demo_txn_ref,
            "payment_method": payment_method,
            "method_label": method_label,
            "failure_reason": failure_reason if outcome == "fail" else None,
            "processed_at": now_iso,
            "order": order,
        }


class RazorpayPaymentService(BasePaymentService):
    """Real Razorpay gateway integration with strict server-side HMAC-SHA256 verification."""

    mode_name = "razorpay"

    def create_initial_payment(self, order: Order, payment_method: str) -> Payment:
        is_offline = payment_method in {"cod", "pay_at_table"}
        gateway_order_id = None
        if not is_offline and settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET:
            gateway_order_id = f"order_{uuid.uuid4().hex[:14]}"

        return Payment(
            id=f"PAY-{uuid.uuid4().hex[:8].upper()}",
            order_id=order.id,
            restaurant_id=order.restaurant_id,
            payment_method=payment_method,
            payment_mode="razorpay",
            gateway_provider="pay_at_table" if is_offline else "razorpay",
            gateway_order_id=gateway_order_id,
            transaction_ref=f"COD-{order.id}" if is_offline else None,
            amount=order.total_amount,
            status="pending",
            verified_by_gateway=False,
        )

    def build_checkout_instructions(self, order: Order, payment: Payment, is_offline: bool) -> dict:
        return {
            "confirmed": is_offline,
            "payment_mode": "razorpay",
            "key_id": settings.RAZORPAY_KEY_ID or None,
            "gateway_order_id": payment.gateway_order_id,
            "transaction_ref": payment.transaction_ref,
        }

    def verify_or_complete_payment(
        self,
        db: Session,
        order: Order,
        payment_method: str,
        payload_data: dict,
    ) -> dict:
        payment = db.query(Payment).filter(Payment.order_id == order.id).order_by(Payment.created_at.desc()).first()
        if not payment:
            raise HTTPException(status_code=404, detail="Payment record not found.")

        if not settings.RAZORPAY_KEY_SECRET:
            raise HTTPException(
                status_code=501,
                detail="Payment gateway verification keys (RAZORPAY_KEY_SECRET) are not configured on this server.",
            )

        gateway_response = payload_data.get("gateway_response") or {}
        rp_order_id = str(gateway_response.get("razorpay_order_id") or "")
        rp_payment_id = str(gateway_response.get("razorpay_payment_id") or "")
        rp_signature = str(gateway_response.get("razorpay_signature") or "")

        if not (rp_order_id and rp_payment_id and rp_signature):
            payment.status = "failed"
            order.payment_status = "failed"
            db.commit()
            raise HTTPException(status_code=400, detail="Incomplete gateway verification fields.")

        expected = hmac.new(
            settings.RAZORPAY_KEY_SECRET.encode("utf-8"),
            f"{rp_order_id}|{rp_payment_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(expected, rp_signature):
            payment.status = "failed"
            order.payment_status = "failed"
            db.commit()
            raise HTTPException(status_code=400, detail="Payment signature verification failed.")

        payment.payment_mode = "razorpay"
        payment.gateway_provider = "razorpay"
        payment.status = "successful"
        payment.verified_by_gateway = True
        payment.transaction_ref = rp_payment_id
        payment.gateway_payload = {"razorpay_order_id": rp_order_id, "razorpay_payment_id": rp_payment_id}
        order.payment_status = "successful"
        db.commit()
        db.refresh(order)

        return {
            "paid": True,
            "payment_mode": "razorpay",
            "payment_status": "successful",
            "transaction_ref": rp_payment_id,
            "order": order,
        }


def get_payment_service(mode: str | None = None) -> BasePaymentService:
    """Resolve the active backend payment service from configuration."""
    resolved = (mode or settings.PAYMENT_MODE or "demo").strip().lower()
    if resolved == "razorpay":
        return RazorpayPaymentService()
    return DemoPaymentService()
