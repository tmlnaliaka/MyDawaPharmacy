import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Dict, Optional, List
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.models import (
    Payment,
    Order,
    PaymentStatus,
    PaymentMethodType,
    AuditLog,
)
from app.services.mpesa import mpesa_service
from app.services.card_payment import card_payment_service
from app.services.delivery_receipt import delivery_receipt_service


class PaymentRetryService:
    """Service for handling payment retries and failed transactions"""
    
    def __init__(self):
        self.max_retries = settings.PAYMENT_MAX_RETRIES
        self.retry_delay = settings.PAYMENT_RETRY_DELAY_SECONDS
    
    async def retry_payment(self, payment_id: int, db: Session) -> Dict:
        """Retry a failed payment"""
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        
        if not payment:
            raise ValueError("Payment not found")
        
        if payment.status != PaymentStatus.FAILED:
            raise ValueError("Only failed payments can be retried")
        
        if payment.retry_count >= self.max_retries:
            raise ValueError(f"Maximum retry attempts ({self.max_retries}) exceeded")
        
        # Check if enough time has passed since last attempt
        if payment.created_at:
            time_since_last = datetime.now() - payment.created_at
            if time_since_last.total_seconds() < self.retry_delay:
                raise ValueError(f"Please wait {self.retry_delay - int(time_since_last.total_seconds())} seconds before retrying")
        
        # Increment retry count
        payment.retry_count += 1
        payment.status = PaymentStatus.PROCESSING
        payment.failed_reason = None
        db.commit()
        
        # Retry based on payment method
        try:
            if payment.payment_method == PaymentMethodType.MPESA:
                # For M-Pesa, we need to initiate a new STK push
                order = payment.order
                if not order:
                    raise ValueError("Order not found")
                
                # Get phone number from existing M-Pesa transaction
                from app.models.models import MpesaTransaction
                mpesa_txn = db.query(MpesaTransaction).filter(
                    MpesaTransaction.payment_id == payment_id
                ).first()
                
                if not mpesa_txn:
                    raise ValueError("M-Pesa transaction not found")
                
                result = await mpesa_service.initiate_stk_push(
                    phone_number=mpesa_txn.phone_number,
                    amount=float(payment.amount),
                    order_id=order.id,
                    db=db
                )
                
                # Update the old payment to cancelled
                payment.status = PaymentStatus.CANCELLED
                payment.payment_metadata = payment.payment_metadata or {}
                payment.payment_metadata["retried_to_payment_id"] = result["payment_id"]
                
                return {
                    "success": True,
                    "message": "Payment retry initiated",
                    "new_payment_id": result["payment_id"],
                    "merchant_request_id": result["merchant_request_id"]
                }
            
            elif payment.payment_method == PaymentMethodType.CARD:
                # For cards, we would retry with the payment gateway
                # For now, simulate success
                payment.status = PaymentStatus.SUCCESS
                payment.completed_at = datetime.now()
                
                # Update order status
                order = payment.order
                if order:
                    order.status = "PAID_AWAITING_DISPATCH"
                    
                    # Update inventory
                    from app.models.models import Inventory
                    for item in order.items:
                        inv = db.query(Inventory).filter(
                            Inventory.product_id == item.product_id
                        ).first()
                        if inv:
                            inv.reserved_quantity = max(inv.reserved_quantity - item.quantity, 0)
                            inv.quantity_on_hand = max(inv.quantity_on_hand - item.quantity, 0)
                
                db.commit()
                
                return {
                    "success": True,
                    "message": "Payment retry successful",
                    "payment_id": payment.id
                }
            
            else:
                raise ValueError(f"Retry not supported for payment method: {payment.payment_method}")
                
        except Exception as e:
            payment.status = PaymentStatus.FAILED
            payment.failed_reason = str(e)
            db.commit()
            raise e
    
    def get_retryable_payments(self, db: Session) -> List[Dict]:
        """Get payments that can be retried"""
        payments = db.query(Payment).filter(
            Payment.status == PaymentStatus.FAILED,
            Payment.retry_count < self.max_retries
        ).all()
        
        return [
            {
                "id": p.id,
                "order_id": p.order_id,
                "amount": float(p.amount),
                "payment_method": p.payment_method.value,
                "retry_count": p.retry_count,
                "max_retries": self.max_retries,
                "created_at": p.created_at.isoformat() if p.created_at else None,
                "failed_reason": p.failed_reason
            }
            for p in payments
        ]


class PaymentWebhookService:
    """Service for handling payment webhooks"""
    
    def __init__(self):
        self.timeout = settings.PAYMENT_WEBHOOK_TIMEOUT_SECONDS
    
    async def send_webhook(
        self,
        payment_id: int,
        event_type: str,
        payload: Dict,
        webhook_url: Optional[str] = None
    ) -> bool:
        """Send webhook notification for payment events"""
        if not webhook_url:
            # In production, get webhook URL from user settings or order config
            return True
        
        try:
            import httpx
            
            webhook_payload = {
                "event": event_type,
                "payment_id": payment_id,
                "timestamp": datetime.now().isoformat(),
                "data": payload
            }
            
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    webhook_url,
                    json=webhook_payload,
                    headers={"Content-Type": "application/json"}
                )
                response.raise_for_status()
                
                return True
                
        except Exception as e:
            # Log webhook failure but don't fail the payment
            print(f"Webhook delivery failed: {str(e)}")
            return False
    
    def verify_webhook_signature(
        self,
        payload: str,
        signature: str,
        secret: str
    ) -> bool:
        """Verify webhook signature for security"""
        import hmac
        import hashlib
        
        expected_signature = hmac.new(
            secret.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()
        
        return hmac.compare_digest(signature, expected_signature)


class PaymentService:
    """Main payment service orchestrating all payment methods"""
    
    def __init__(self):
        self.retry_service = PaymentRetryService()
        self.webhook_service = PaymentWebhookService()
    
    def get_payment_status(self, payment_id: int, db: Session) -> Dict:
        """Get comprehensive payment status"""
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        
        if not payment:
            raise ValueError("Payment not found")
        
        result = {
            "payment_id": payment.id,
            "order_id": payment.order_id,
            "amount": float(payment.amount),
            "payment_method": payment.payment_method.value,
            "status": payment.status.value,
            "transaction_id": payment.transaction_id,
            "created_at": payment.created_at.isoformat() if payment.created_at else None,
            "completed_at": payment.completed_at.isoformat() if payment.completed_at else None,
            "retry_count": payment.retry_count,
            "webhook_received": payment.webhook_received,
            "failed_reason": payment.failed_reason
        }
        
        # Add method-specific details
        if payment.payment_method == PaymentMethodType.MPESA:
            from app.models.models import MpesaTransaction
            mpesa_txn = db.query(MpesaTransaction).filter(
                MpesaTransaction.payment_id == payment_id
            ).first()
            if mpesa_txn:
                result["mpesa_details"] = {
                    "phone_number": mpesa_txn.phone_number,
                    "merchant_request_id": mpesa_txn.merchant_request_id,
                    "checkout_request_id": mpesa_txn.checkout_request_id,
                    "callback_received": mpesa_txn.callback_received,
                    "response_code": mpesa_txn.response_code,
                    "response_description": mpesa_txn.response_description
                }
        
        elif payment.payment_method == PaymentMethodType.CARD:
            from app.models.models import CardPayment
            card_payment = db.query(CardPayment).filter(
                CardPayment.payment_id == payment_id
            ).first()
            if card_payment:
                result["card_details"] = {
                    "card_last_four": card_payment.card_last_four,
                    "card_brand": card_payment.card_brand,
                    "is_linked": card_payment.is_linked,
                    "fraud_score": card_payment.fraud_score,
                    "fraud_check_passed": card_payment.fraud_check_passed,
                    "three_d_secure_verified": card_payment.three_d_secure_verified
                }
        
        elif payment.payment_method == PaymentMethodType.CASH_ON_DELIVERY:
            from app.models.models import DeliveryReceipt
            receipt = db.query(DeliveryReceipt).filter(
                DeliveryReceipt.payment_id == payment_id
            ).first()
            if receipt:
                result["delivery_details"] = {
                    "receipt_number": receipt.receipt_number,
                    "recipient_name": receipt.recipient_name,
                    "delivery_address": receipt.delivery_address,
                    "is_verified": receipt.is_verified,
                    "verified_at": receipt.verified_at.isoformat() if receipt.verified_at else None
                }
        
        return result
    
    def get_order_payments(self, order_id: int, db: Session) -> List[Dict]:
        """Get all payments for an order"""
        payments = db.query(Payment).filter(Payment.order_id == order_id).all()
        
        return [self.get_payment_status(p.id, db) for p in payments]
    
    def cancel_payment(self, payment_id: int, reason: str, db: Session) -> bool:
        """Cancel a payment"""
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        
        if not payment:
            raise ValueError("Payment not found")
        
        if payment.status in [PaymentStatus.SUCCESS, PaymentStatus.CANCELLED, PaymentStatus.REFUNDED]:
            raise ValueError(f"Cannot cancel payment with status: {payment.status}")
        
        payment.status = PaymentStatus.CANCELLED
        payment.failed_reason = reason
        payment.payment_metadata = payment.payment_metadata or {}
        payment.payment_metadata["cancellation_reason"] = reason
        payment.payment_metadata["cancelled_at"] = datetime.now().isoformat()
        
        # Update order status if applicable
        order = payment.order
        if order and order.status == "PAID_AWAITING_DISPATCH":
            order.status = "AWAITING_PAYMENT"
        
        db.commit()
        
        # Log the cancellation
        self._log_payment_action(db, payment_id, "CANCEL", reason)
        
        return True
    
    def refund_payment(self, payment_id: int, reason: str, db: Session) -> bool:
        """Process a refund"""
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        
        if not payment:
            raise ValueError("Payment not found")
        
        if payment.status != PaymentStatus.SUCCESS:
            raise ValueError("Only successful payments can be refunded")
        
        payment.status = PaymentStatus.REFUNDED
        payment.payment_metadata = payment.payment_metadata or {}
        payment.payment_metadata["refund_reason"] = reason
        payment.payment_metadata["refunded_at"] = datetime.now().isoformat()
        
        # Update order status
        order = payment.order
        if order:
            order.status = "CANCELLED"
            
            # Restore inventory
            from app.models.models import Inventory
            for item in order.items:
                inv = db.query(Inventory).filter(
                    Inventory.product_id == item.product_id
                ).first()
                if inv:
                    inv.quantity_on_hand += item.quantity
        
        db.commit()
        
        # Log the refund
        self._log_payment_action(db, payment_id, "REFUND", reason)
        
        return True
    
    def _log_payment_action(self, db: Session, payment_id: int, action: str, details: str):
        """Log payment actions for audit trail"""
        try:
            audit_log = AuditLog(
                user_id=None,  # System action
                action_taken=f"PAYMENT_{action}",
                table_affected="payments",
                record_id=payment_id,
                previous_values=None,
                new_values={"action": action, "details": details}
            )
            db.add(audit_log)
            db.commit()
        except Exception as e:
            print(f"Failed to log payment action: {str(e)}")
    
    async def check_pending_payments(self, db: Session) -> Dict:
        """Check and update status of pending payments"""
        pending_payments = db.query(Payment).filter(
            Payment.status == PaymentStatus.PENDING
        ).all()
        
        updated_count = 0
        for payment in pending_payments:
            # Check if payment has been pending too long (more than 1 hour)
            if payment.created_at:
                time_pending = datetime.now() - payment.created_at
                if time_pending > timedelta(hours=1):
                    # Mark as failed if still pending after 1 hour
                    payment.status = PaymentStatus.FAILED
                    payment.failed_reason = "Payment timeout - no response received"
                    updated_count += 1
        
        if updated_count > 0:
            db.commit()
        
        return {
            "checked": len(pending_payments),
            "updated": updated_count
        }


# Singleton instance
payment_service = PaymentService()
