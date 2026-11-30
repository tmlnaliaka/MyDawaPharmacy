from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Header, Query
from sqlalchemy.orm import Session
from typing import Optional
import hmac
import logging

logger = logging.getLogger("pharmforyou.payments")

from app.core.config import settings
from app.db.base import get_db, SessionLocal
from app.schemas.schemas import (
    MpesaPaymentRequest,
    MpesaPaymentResponse,
    MpesaCallback,
    CardPaymentRequest,
    CardPaymentResponse,
    SavedCardCreate,
    SavedCardResponse,
    DeliveryReceiptRequest,
    DeliveryReceiptResponse,
    DeliveryVerificationRequest,
    DeliveryVerificationResponse,
)
from app.models.models import User, Order, Payment, DeliveryReceipt
from app.api.v1.endpoints.auth import get_current_active_user
from app.services.mpesa import mpesa_service
from app.services.card_payment import card_payment_service
from app.services.delivery_receipt import delivery_receipt_service
from app.services.payment import payment_service
from app.core.middleware import sanitize_text

router = APIRouter()


def _status_val(status_obj) -> str:
    return status_obj.value if hasattr(status_obj, "value") else str(status_obj)


def _has_staff_role(user: User) -> bool:
    roles = {r.name for r in user.roles}
    return bool(roles & {"pharmacist", "admin"})


def _validate_order_amount(order: Order, requested_amount: Optional[float]) -> float:
    """Enforce server-side order.total_amount and reject price tampering."""
    expected = round(float(order.total_amount), 2)
    if requested_amount is not None and abs(round(float(requested_amount), 2) - expected) > 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"Amount mismatch: expected {expected:.2f} {settings.DEFAULT_CURRENCY}",
        )
    return expected


@router.post("/mpesa/initiate", response_model=MpesaPaymentResponse)
async def initiate_mpesa_payment(
    request: MpesaPaymentRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Initiate M-Pesa STK Push payment using server-verified order total."""
    order = db.query(Order).filter(
        Order.id == request.order_id,
        Order.user_id == current_user.id,
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order_status = _status_val(order.status)
    if order_status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot process payment for order in status: {order_status}",
        )

    verified_amount = _validate_order_amount(order, request.amount)
    phone_number = sanitize_text(request.phone_number)

    try:
        result = await mpesa_service.initiate_stk_push(
            phone_number=phone_number,
            amount=verified_amount,
            order_id=request.order_id,
            db=db,
        )
        return MpesaPaymentResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("M-Pesa payment initiation failed for order_id=%s", request.order_id)
        raise HTTPException(status_code=500, detail="Payment initiation failed. Please try again.")


@router.post("/mpesa/callback")
async def mpesa_callback(
    callback: MpesaCallback,
    background_tasks: BackgroundTasks,
    x_mpesa_callback_secret: Optional[str] = Header(default=None),
    secret: Optional[str] = Query(default=None),
):
    """Handle M-Pesa callback webhook with optional shared-secret verification and fresh DB session."""
    expected_secret = settings.MPESA_CALLBACK_SECRET
    if expected_secret:
        provided = x_mpesa_callback_secret or secret or ""
        if not hmac.compare_digest(provided, expected_secret):
            raise HTTPException(status_code=403, detail="Invalid callback secret")

    payload = callback.model_dump() if hasattr(callback, "model_dump") else callback.dict()

    def process_callback():
        bg_db = SessionLocal()
        try:
            mpesa_service.process_callback(payload, bg_db)
        except Exception:
            logger.exception("M-Pesa callback processing failed")
        finally:
            bg_db.close()

    background_tasks.add_task(process_callback)
    return {"status": "success", "message": "Callback received"}


@router.get("/mpesa/status/{merchant_request_id}/{checkout_request_id}")
def check_mpesa_status(
    merchant_request_id: str,
    checkout_request_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Check M-Pesa transaction status (owner, pharmacist, or admin only)."""
    from app.models.models import MpesaTransaction

    txn = (
        db.query(MpesaTransaction)
        .filter(
            MpesaTransaction.merchant_request_id == merchant_request_id,
            MpesaTransaction.checkout_request_id == checkout_request_id,
        )
        .first()
    )
    if not txn:
        raise HTTPException(status_code=404, detail="M-Pesa transaction not found")

    owner_id = txn.payment.order.user_id if (txn.payment and txn.payment.order) else None
    if owner_id != current_user.id and not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Access denied")

    try:
        return mpesa_service.check_transaction_status(
            merchant_request_id=merchant_request_id,
            checkout_request_id=checkout_request_id,
            db=db,
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Payment endpoint unexpected error")
        raise HTTPException(status_code=500, detail="Internal payment processing error.")


@router.post("/card/process", response_model=CardPaymentResponse)
async def process_card_payment(
    request: CardPaymentRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Process card payment using server-verified order total and fraud checks."""
    if settings.ENVIRONMENT.lower() == "production" and not settings.PAYMENT_GATEWAY_URL:
        raise HTTPException(
            status_code=503,
            detail="Card payment gateway is not configured for production. Use a hosted gateway token or M-Pesa.",
        )
    order = db.query(Order).filter(
        Order.id == request.order_id,
        Order.user_id == current_user.id,
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order_status = _status_val(order.status)
    if order_status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot process payment for order in status: {order_status}",
        )

    verified_amount = _validate_order_amount(order, request.amount)
    cardholder_name = sanitize_text(request.cardholder_name)

    try:
        result = await card_payment_service.process_card_payment(
            order_id=request.order_id,
            card_number=request.card_number,
            cardholder_name=cardholder_name,
            expiry_month=request.expiry_month,
            expiry_year=request.expiry_year,
            cvv=request.cvv,
            amount=verified_amount,
            save_card=request.save_card,
            user=current_user,
            db=db,
        )
        return CardPaymentResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Card payment processing failed for order_id=%s", request.order_id)
        raise HTTPException(status_code=500, detail="Card payment processing failed. Please try again.")


@router.post("/card/detect")
def detect_card_info(card_number: str):
    """Detect card brand and validate card number."""
    try:
        return card_payment_service.detect_card_info(card_number)
    except Exception:
        logger.exception("Payment endpoint unexpected error")
        raise HTTPException(status_code=500, detail="Internal payment processing error.")


@router.post("/card/save", response_model=SavedCardResponse)
def save_card(
    request: SavedCardCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Save a card token for future use."""
    try:
        cardholder_name = sanitize_text(request.cardholder_name)
        saved_card = card_payment_service.save_card(
            user_id=current_user.id,
            card_number=request.card_number,
            cardholder_name=cardholder_name,
            expiry_month=request.expiry_month,
            expiry_year=request.expiry_year,
            is_default=request.is_default,
            db=db,
        )
        db.commit()
        db.refresh(saved_card)
        return SavedCardResponse(
            id=saved_card.id,
            card_last_four=saved_card.card_last_four,
            card_brand=saved_card.card_brand,
            cardholder_name=saved_card.cardholder_name,
            expiry_month=saved_card.expiry_month,
            expiry_year=saved_card.expiry_year,
            is_default=saved_card.is_default,
            is_active=saved_card.is_active,
            created_at=saved_card.created_at,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to save card for user_id=%s", current_user.id)
        raise HTTPException(status_code=500, detail="Failed to save card. Please try again.")


@router.get("/card/saved")
def get_saved_cards(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get all saved cards for the user."""
    try:
        cards = card_payment_service.get_user_saved_cards(current_user.id, db)
        return {"cards": cards}
    except Exception:
        logger.exception("Payment endpoint unexpected error")
        raise HTTPException(status_code=500, detail="Internal payment processing error.")


@router.delete("/card/saved/{card_id}")
def delete_saved_card(
    card_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Delete a saved card."""
    success = card_payment_service.delete_saved_card(card_id, current_user.id, db)
    if not success:
        raise HTTPException(status_code=404, detail="Card not found")
    return {"message": "Card deleted successfully"}


@router.put("/card/saved/{card_id}/default")
def set_default_card(
    card_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Set a card as default."""
    success = card_payment_service.set_default_card(card_id, current_user.id, db)
    if not success:
        raise HTTPException(status_code=404, detail="Card not found")
    return {"message": "Default card updated successfully"}


@router.post("/card/pay/{saved_card_id}")
async def pay_with_saved_card(
    saved_card_id: int,
    order_id: int,
    amount: Optional[float] = None,
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Pay using a saved card with server-verified order total."""
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id,
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order_status = _status_val(order.status)
    if order_status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot process payment for order in status: {order_status}",
        )

    verified_amount = _validate_order_amount(order, amount)

    try:
        return await card_payment_service.pay_with_saved_card(
            order_id=order_id,
            saved_card_id=saved_card_id,
            amount=verified_amount,
            user=current_user,
            db=db,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Saved card payment failed for order_id=%s", order_id)
        raise HTTPException(status_code=500, detail="Payment processing failed. Please try again.")


@router.post("/delivery/receipt", response_model=DeliveryReceiptResponse)
def create_delivery_receipt(
    request: DeliveryReceiptRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Create a delivery receipt for payment after delivery using server-verified total."""
    order = db.query(Order).filter(
        Order.id == request.order_id,
        Order.user_id == current_user.id,
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order_status = _status_val(order.status)
    if order_status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot create receipt for order in status: {order_status}",
        )

    verified_amount = _validate_order_amount(order, request.amount_due)
    delivery_address = sanitize_text(request.delivery_address)
    delivery_instructions = sanitize_text(request.delivery_instructions) if request.delivery_instructions else None
    recipient_name = sanitize_text(request.recipient_name)
    recipient_phone = sanitize_text(request.recipient_phone)

    try:
        receipt = delivery_receipt_service.create_delivery_receipt(
            order_id=request.order_id,
            delivery_address=delivery_address,
            delivery_instructions=delivery_instructions,
            recipient_name=recipient_name,
            recipient_phone=recipient_phone,
            amount_due=verified_amount,
            currency=settings.DEFAULT_CURRENCY,
            db=db,
        )
        return DeliveryReceiptResponse(
            payment_id=receipt.payment_id,
            receipt_number=receipt.receipt_number,
            verification_code=receipt.verification_code,
            verification_code_expires_at=receipt.verification_code_expires_at,
            amount_due=float(receipt.amount_due),
            currency=receipt.currency,
            issued_at=receipt.issued_at,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Delivery receipt creation failed for order_id=%s", request.order_id)
        raise HTTPException(status_code=500, detail="Failed to create delivery receipt.")


def _require_staff(current_user: User = Depends(get_current_active_user)) -> User:
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Staff authorization required")
    return current_user


@router.post("/delivery/verify", response_model=DeliveryVerificationResponse)
def verify_delivery_receipt(
    request: DeliveryVerificationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_staff),
):
    """Verify a delivery receipt (pharmacist or admin only)."""
    receipt_number = sanitize_text(request.receipt_number)
    verification_code = sanitize_text(request.verification_code)
    try:
        result = delivery_receipt_service.verify_delivery_receipt(
            receipt_number=receipt_number,
            verification_code=verification_code,
            verifier_id=current_user.id,
            db=db,
        )
        return DeliveryVerificationResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Delivery receipt verification failed for receipt=%s", receipt_number)
        raise HTTPException(status_code=500, detail="Delivery receipt verification failed.")


@router.get("/delivery/receipt/{receipt_number}")
def get_delivery_receipt(
    receipt_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get delivery receipt details (owner, pharmacist, or admin only)."""
    receipt_number = sanitize_text(receipt_number)
    receipt_obj = db.query(DeliveryReceipt).filter(
        DeliveryReceipt.receipt_number == receipt_number
    ).first()
    if not receipt_obj:
        raise HTTPException(status_code=404, detail="Receipt not found")

    owner_id = receipt_obj.payment.order.user_id if (receipt_obj.payment and receipt_obj.payment.order) else None
    if owner_id != current_user.id and not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Access denied")

    receipt = delivery_receipt_service.get_receipt_details(receipt_number, db)
    return receipt


@router.get("/delivery/my-receipts")
def get_my_delivery_receipts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get all delivery receipts for the current user."""
    receipts = delivery_receipt_service.get_user_delivery_receipts(current_user.id, db)
    return {"receipts": receipts}


@router.post("/delivery/{receipt_number}/mark-paid")
def mark_delivery_as_paid(
    receipt_number: str,
    payment_method: str = "CASH",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Mark a delivery receipt as paid (pharmacist or admin only)."""
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Staff authorization required to mark receipts paid")

    receipt_number = sanitize_text(receipt_number)
    payment_method = sanitize_text(payment_method)
    try:
        return delivery_receipt_service.mark_as_paid(
            receipt_number=receipt_number,
            payment_method=payment_method,
            db=db,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Payment endpoint unexpected error")
        raise HTTPException(status_code=500, detail="Internal payment processing error.")


@router.get("/payment/{payment_id}")
def get_payment_status(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get comprehensive payment status."""
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    order = payment.order
    if order.user_id != current_user.id and not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Access denied")

    return payment_service.get_payment_status(payment_id, db)


@router.get("/order/{order_id}/payments")
def get_order_payments(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get all payments for an order."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.user_id != current_user.id and not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Access denied")

    payments = payment_service.get_order_payments(order_id, db)
    return {"payments": payments}


@router.post("/payment/{payment_id}/retry")
async def retry_payment(
    payment_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Retry a failed payment."""
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    order = payment.order
    if order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    try:
        return await payment_service.retry_service.retry_payment(payment_id, db)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Payment endpoint unexpected error")
        raise HTTPException(status_code=500, detail="Internal payment processing error.")


@router.post("/payment/{payment_id}/cancel")
def cancel_payment(
    payment_id: int,
    reason: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Cancel a payment."""
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    order = payment.order
    if order.user_id != current_user.id and not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Access denied")

    try:
        reason = sanitize_text(reason)
        payment_service.cancel_payment(payment_id, reason, db)
        return {"message": "Payment cancelled successfully"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Payment endpoint unexpected error")
        raise HTTPException(status_code=500, detail="Internal payment processing error.")


@router.get("/methods")
def get_payment_methods():
    """Get available payment methods."""
    return {
        "currency": settings.DEFAULT_CURRENCY,
        "payment_methods": [
            {
                "id": "MPESA",
                "name": "M-Pesa",
                "description": "Pay using M-Pesa mobile money",
                "enabled": True,
            },
            {
                "id": "CARD",
                "name": "Credit/Debit Card",
                "description": "Pay using Visa, Mastercard, or other cards",
                "enabled": True,
            },
            {
                "id": "CASH_ON_DELIVERY",
                "name": "Cash on Delivery",
                "description": "Pay when your order is delivered",
                "enabled": True,
            },
        ],
    }
