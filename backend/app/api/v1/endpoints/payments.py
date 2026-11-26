from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List
from app.db.base import get_db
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
from app.models.models import User, Order, Payment, PaymentStatus
from app.api.v1.endpoints.auth import get_current_active_user
from app.services.mpesa import mpesa_service
from app.services.card_payment import card_payment_service
from app.services.delivery_receipt import delivery_receipt_service
from app.services.payment import payment_service
from app.core.middleware import sanitize_text

router = APIRouter()


@router.post("/mpesa/initiate", response_model=MpesaPaymentResponse)
async def initiate_mpesa_payment(
    request: MpesaPaymentRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Initiate M-Pesa STK Push payment"""
    try:
        # Validate order
        order = db.query(Order).filter(
            Order.id == request.order_id,
            Order.user_id == current_user.id
        ).first()
        
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        
        if order.status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot process payment for order in status: {order.status}"
            )
        
        # Sanitize phone number
        phone_number = sanitize_text(request.phone_number)
        
        # Initiate STK push
        result = await mpesa_service.initiate_stk_push(
            phone_number=phone_number,
            amount=request.amount,
            order_id=request.order_id,
            db=db
        )
        
        return MpesaPaymentResponse(**result)
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Payment initiation failed: {str(e)}")


@router.post("/mpesa/callback")
async def mpesa_callback(
    callback: MpesaCallback,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Handle M-Pesa callback webhook"""
    try:
        # Process callback in background
        def process_callback():
            try:
                mpesa_service.process_callback(callback.dict(), db)
            except Exception as e:
                print(f"Callback processing failed: {str(e)}")
        
        background_tasks.add_task(process_callback)
        
        return {"status": "success", "message": "Callback received"}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Callback processing failed: {str(e)}")


@router.get("/mpesa/status/{merchant_request_id}/{checkout_request_id}")
def check_mpesa_status(
    merchant_request_id: str,
    checkout_request_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Check M-Pesa transaction status"""
    try:
        status = mpesa_service.check_transaction_status(
            merchant_request_id=merchant_request_id,
            checkout_request_id=checkout_request_id,
            db=db
        )
        return status
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/card/process", response_model=CardPaymentResponse)
async def process_card_payment(
    request: CardPaymentRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Process card payment with fraud detection"""
    try:
        # Validate order
        order = db.query(Order).filter(
            Order.id == request.order_id,
            Order.user_id == current_user.id
        ).first()
        
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        
        if order.status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot process payment for order in status: {order.status}"
            )
        
        # Sanitize inputs
        cardholder_name = sanitize_text(request.cardholder_name)
        
        # Process payment
        result = await card_payment_service.process_card_payment(
            order_id=request.order_id,
            card_number=request.card_number,
            cardholder_name=cardholder_name,
            expiry_month=request.expiry_month,
            expiry_year=request.expiry_year,
            cvv=request.cvv,
            amount=request.amount,
            save_card=request.save_card,
            user=current_user,
            db=db
        )
        
        return CardPaymentResponse(**result)
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Card payment failed: {str(e)}")


@router.post("/card/detect")
def detect_card_info(card_number: str):
    """Detect card brand and validate card number"""
    try:
        card_info = card_payment_service.detect_card_info(card_number)
        return card_info
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/card/save", response_model=SavedCardResponse)
def save_card(
    request: SavedCardCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Save a card for future use"""
    try:
        # Sanitize inputs
        cardholder_name = sanitize_text(request.cardholder_name)
        
        saved_card = card_payment_service.save_card(
            user_id=current_user.id,
            card_number=request.card_number,
            cardholder_name=cardholder_name,
            expiry_month=request.expiry_month,
            expiry_year=request.expiry_year,
            is_default=request.is_default,
            db=db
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
            created_at=saved_card.created_at
        )
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save card: {str(e)}")


@router.get("/card/saved")
def get_saved_cards(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Get all saved cards for the user"""
    try:
        cards = card_payment_service.get_user_saved_cards(current_user.id, db)
        return {"cards": cards}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/card/saved/{card_id}")
def delete_saved_card(
    card_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Delete a saved card"""
    try:
        success = card_payment_service.delete_saved_card(card_id, current_user.id, db)
        if not success:
            raise HTTPException(status_code=404, detail="Card not found")
        return {"message": "Card deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/card/saved/{card_id}/default")
def set_default_card(
    card_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Set a card as default"""
    try:
        success = card_payment_service.set_default_card(card_id, current_user.id, db)
        if not success:
            raise HTTPException(status_code=404, detail="Card not found")
        return {"message": "Default card updated successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/card/pay/{saved_card_id}")
async def pay_with_saved_card(
    saved_card_id: int,
    order_id: int,
    amount: float,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Pay using a saved card"""
    try:
        # Validate order
        order = db.query(Order).filter(
            Order.id == order_id,
            Order.user_id == current_user.id
        ).first()
        
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        
        if order.status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot process payment for order in status: {order.status}"
            )
        
        result = await card_payment_service.pay_with_saved_card(
            order_id=order_id,
            saved_card_id=saved_card_id,
            amount=amount,
            user=current_user,
            db=db
        )
        
        return result
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Payment failed: {str(e)}")


@router.post("/delivery/receipt", response_model=DeliveryReceiptResponse)
def create_delivery_receipt(
    request: DeliveryReceiptRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Create a delivery receipt for payment after delivery"""
    try:
        # Validate order
        order = db.query(Order).filter(
            Order.id == request.order_id,
            Order.user_id == current_user.id
        ).first()
        
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        
        if order.status not in ["AWAITING_PAYMENT", "PENDING_VERIFICATION"]:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot create receipt for order in status: {order.status}"
            )
        
        # Sanitize inputs
        delivery_address = sanitize_text(request.delivery_address)
        delivery_instructions = sanitize_text(request.delivery_instructions) if request.delivery_instructions else None
        recipient_name = sanitize_text(request.recipient_name)
        recipient_phone = sanitize_text(request.recipient_phone)
        
        receipt = delivery_receipt_service.create_delivery_receipt(
            order_id=request.order_id,
            delivery_address=delivery_address,
            delivery_instructions=delivery_instructions,
            recipient_name=recipient_name,
            recipient_phone=recipient_phone,
            amount_due=request.amount_due,
            db=db
        )
        
        return DeliveryReceiptResponse(
            payment_id=receipt.payment_id,
            receipt_number=receipt.receipt_number,
            verification_code=receipt.verification_code,
            verification_code_expires_at=receipt.verification_code_expires_at,
            amount_due=float(receipt.amount_due),
            currency=receipt.currency,
            issued_at=receipt.issued_at
        )
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create receipt: {str(e)}")


@router.post("/delivery/verify", response_model=DeliveryVerificationResponse)
def verify_delivery_receipt(
    request: DeliveryVerificationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Verify a delivery receipt using special credentials"""
    try:
        # Sanitize inputs
        receipt_number = sanitize_text(request.receipt_number)
        verification_code = sanitize_text(request.verification_code)
        
        result = delivery_receipt_service.verify_delivery_receipt(
            receipt_number=receipt_number,
            verification_code=verification_code,
            verifier_id=current_user.id,
            db=db
        )
        
        return DeliveryVerificationResponse(**result)
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Verification failed: {str(e)}")


@router.get("/delivery/receipt/{receipt_number}")
def get_delivery_receipt(
    receipt_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Get delivery receipt details"""
    try:
        receipt_number = sanitize_text(receipt_number)
        receipt = delivery_receipt_service.get_receipt_details(receipt_number, db)
        
        if not receipt:
            raise HTTPException(status_code=404, detail="Receipt not found")
        
        return receipt
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/delivery/my-receipts")
def get_my_delivery_receipts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Get all delivery receipts for the user"""
    try:
        receipts = delivery_receipt_service.get_user_delivery_receipts(current_user.id, db)
        return {"receipts": receipts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/delivery/{receipt_number}/mark-paid")
def mark_delivery_as_paid(
    receipt_number: str,
    payment_method: str = "CASH",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Mark a delivery receipt as paid (after delivery)"""
    try:
        receipt_number = sanitize_text(receipt_number)
        payment_method = sanitize_text(payment_method)
        
        result = delivery_receipt_service.mark_as_paid(
            receipt_number=receipt_number,
            payment_method=payment_method,
            db=db
        )
        
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/payment/{payment_id}")
def get_payment_status(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Get comprehensive payment status"""
    try:
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        
        if not payment:
            raise HTTPException(status_code=404, detail="Payment not found")
        
        # Check if user owns this payment
        order = payment.order
        if order.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied")
        
        status = payment_service.get_payment_status(payment_id, db)
        return status
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/order/{order_id}/payments")
def get_order_payments(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Get all payments for an order"""
    try:
        order = db.query(Order).filter(
            Order.id == order_id,
            Order.user_id == current_user.id
        ).first()
        
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        
        payments = payment_service.get_order_payments(order_id, db)
        return {"payments": payments}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/payment/{payment_id}/retry")
async def retry_payment(
    payment_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Retry a failed payment"""
    try:
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        
        if not payment:
            raise HTTPException(status_code=404, detail="Payment not found")
        
        # Check if user owns this payment
        order = payment.order
        if order.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied")
        
        result = await payment_service.retry_service.retry_payment(payment_id, db)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/payment/{payment_id}/cancel")
def cancel_payment(
    payment_id: int,
    reason: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """Cancel a payment"""
    try:
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        
        if not payment:
            raise HTTPException(status_code=404, detail="Payment not found")
        
        # Check if user owns this payment
        order = payment.order
        if order.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied")
        
        reason = sanitize_text(reason)
        success = payment_service.cancel_payment(payment_id, reason, db)
        
        return {"message": "Payment cancelled successfully"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/methods")
def get_payment_methods():
    """Get available payment methods"""
    return {
        "payment_methods": [
            {
                "id": "MPESA",
                "name": "M-Pesa",
                "description": "Pay using M-Pesa mobile money",
                "enabled": True
            },
            {
                "id": "CARD",
                "name": "Credit/Debit Card",
                "description": "Pay using Visa, Mastercard, or other cards",
                "enabled": True
            },
            {
                "id": "CASH_ON_DELIVERY",
                "name": "Cash on Delivery",
                "description": "Pay when your order is delivered",
                "enabled": True
            }
        ]
    }
