import secrets
import uuid
from datetime import datetime, timedelta
from typing import Dict, Optional
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.models import (
    Payment,
    DeliveryReceipt,
    Order,
    PaymentMethodType,
    PaymentStatus,
    User,
)


class DeliveryReceiptService:
    """Payment after delivery service with receipt generation and verification"""
    
    def generate_verification_code(self) -> str:
        """Generate a secure verification code"""
        return secrets.token_urlsafe(24)  # 32 characters when base64 encoded
    
    def generate_receipt_number(self) -> str:
        """Generate unique receipt number"""
        timestamp = datetime.now().strftime("%Y%m%d")
        random_part = uuid.uuid4().hex[:8].upper()
        return f"RCP-{timestamp}-{random_part}"
    
    def create_delivery_receipt(
        self,
        order_id: int,
        delivery_address: str,
        delivery_instructions: Optional[str],
        recipient_name: str,
        recipient_phone: str,
        amount_due: float,
        currency: str = "KES",
        db: Session = None
    ) -> DeliveryReceipt:
        """Create a delivery receipt for payment after delivery"""
        try:
            # Generate verification credentials
            verification_code = self.generate_verification_code()
            receipt_number = self.generate_receipt_number()
            
            # Calculate expiry time
            expiry_hours = settings.DELIVERY_VERIFICATION_CODE_EXPIRY_HOURS
            expires_at = datetime.now() + timedelta(hours=expiry_hours)
            
            # Create payment record
            payment = Payment(
                order_id=order_id,
                amount=amount_due,
                payment_method=PaymentMethodType.CASH_ON_DELIVERY,
                transaction_id=receipt_number,
                status=PaymentStatus.PENDING,
                payment_metadata={
                    "type": "delivery_receipt",
                    "verification_code": verification_code
                }
            )
            
            if db:
                db.add(payment)
                db.flush()
            
            # Create delivery receipt
            receipt = DeliveryReceipt(
                payment_id=payment.id,
                receipt_number=receipt_number,
                verification_code=verification_code,
                verification_code_expires_at=expires_at,
                delivery_address=delivery_address,
                delivery_instructions=delivery_instructions,
                recipient_name=recipient_name,
                recipient_phone=recipient_phone,
                amount_due=amount_due,
                currency=currency
            )
            
            if db:
                db.add(receipt)
                db.flush()
                
                # Update order status
                order = db.query(Order).filter(Order.id == order_id).first()
                if order:
                    order.status = "DISPATCHED"
                
                db.commit()
                db.refresh(receipt)
            
            return receipt
            
        except Exception as e:
            if db:
                db.rollback()
            raise Exception(f"Failed to create delivery receipt: {str(e)}")
    
    def verify_delivery_receipt(
        self,
        receipt_number: str,
        verification_code: str,
        verifier_id: Optional[int] = None,
        db: Session = None
    ) -> Dict:
        """Verify a delivery receipt using the special credentials"""
        try:
            # Find the receipt
            receipt = db.query(DeliveryReceipt).filter(
                DeliveryReceipt.receipt_number == receipt_number
            ).first()
            
            if not receipt:
                return {
                    "is_verified": False,
                    "receipt_number": receipt_number,
                    "amount_due": 0,
                    "verified_at": None,
                    "message": "Receipt not found"
                }
            
            # Check if already verified
            if receipt.is_verified:
                return {
                    "is_verified": True,
                    "receipt_number": receipt_number,
                    "amount_due": float(receipt.amount_due),
                    "verified_at": receipt.verified_at.isoformat() if receipt.verified_at else None,
                    "message": "Receipt already verified"
                }
            
            # Check verification code
            if receipt.verification_code != verification_code:
                return {
                    "is_verified": False,
                    "receipt_number": receipt_number,
                    "amount_due": float(receipt.amount_due),
                    "verified_at": None,
                    "message": "Invalid verification code"
                }
            
            # Check if verification code has expired
            if receipt.verification_code_expires_at < datetime.now():
                return {
                    "is_verified": False,
                    "receipt_number": receipt_number,
                    "amount_due": float(receipt.amount_due),
                    "verified_at": None,
                    "message": "Verification code has expired"
                }
            
            # Verify the receipt
            receipt.is_verified = True
            receipt.verified_at = datetime.now()
            if verifier_id:
                receipt.verified_by = verifier_id
            
            # Update payment status
            payment = receipt.payment
            payment.status = PaymentStatus.SUCCESS
            payment.completed_at = datetime.now()
            
            # Update order status
            order = payment.order
            if order:
                order.status = "DELIVERED"
            
            db.commit()
            db.refresh(receipt)
            
            return {
                "is_verified": True,
                "receipt_number": receipt_number,
                "amount_due": float(receipt.amount_due),
                "verified_at": receipt.verified_at.isoformat() if receipt.verified_at else None,
                "message": "Receipt verified successfully"
            }
            
        except Exception as e:
            db.rollback()
            raise Exception(f"Verification failed: {str(e)}")
    
    def get_receipt_details(self, receipt_number: str, db: Session) -> Optional[Dict]:
        """Get receipt details (for display purposes)"""
        receipt = db.query(DeliveryReceipt).filter(
            DeliveryReceipt.receipt_number == receipt_number
        ).first()
        
        if not receipt:
            return None
        
        return {
            "receipt_number": receipt.receipt_number,
            "amount_due": float(receipt.amount_due),
            "currency": receipt.currency,
            "delivery_address": receipt.delivery_address,
            "delivery_instructions": receipt.delivery_instructions,
            "recipient_name": receipt.recipient_name,
            "recipient_phone": receipt.recipient_phone,
            "is_verified": receipt.is_verified,
            "verified_at": receipt.verified_at.isoformat() if receipt.verified_at else None,
            "verification_code_expires_at": receipt.verification_code_expires_at.isoformat() if receipt.verification_code_expires_at else None,
            "issued_at": receipt.issued_at.isoformat() if receipt.issued_at else None,
            "order_id": receipt.payment.order_id if receipt.payment else None
        }
    
    def regenerate_verification_code(
        self,
        receipt_number: str,
        db: Session
    ) -> Dict:
        """Regenerate verification code for a receipt"""
        receipt = db.query(DeliveryReceipt).filter(
            DeliveryReceipt.receipt_number == receipt_number
        ).first()
        
        if not receipt:
            raise ValueError("Receipt not found")
        
        if receipt.is_verified:
            raise ValueError("Cannot regenerate code for verified receipt")
        
        # Generate new verification code
        new_code = self.generate_verification_code()
        expiry_hours = settings.DELIVERY_VERIFICATION_CODE_EXPIRY_HOURS
        new_expires_at = datetime.now() + timedelta(hours=expiry_hours)
        
        receipt.verification_code = new_code
        receipt.verification_code_expires_at = new_expires_at
        
        # Update payment metadata
        payment = receipt.payment
        payment.payment_metadata = payment.payment_metadata or {}
        payment.payment_metadata["verification_code"] = new_code
        payment.payment_metadata["code_regenerated"] = True
        payment.payment_metadata["regeneration_count"] = payment.payment_metadata.get("regeneration_count", 0) + 1
        
        db.commit()
        db.refresh(receipt)
        
        return {
            "receipt_number": receipt_number,
            "new_verification_code": new_code,
            "expires_at": new_expires_at.isoformat()
        }
    
    def get_user_delivery_receipts(self, user_id: int, db: Session) -> list:
        """Get all delivery receipts for a user"""
        from app.models.models import Order
        
        receipts = db.query(DeliveryReceipt).join(Payment).join(Order).filter(
            Order.user_id == user_id
        ).all()
        
        return [
            {
                "receipt_number": receipt.receipt_number,
                "amount_due": float(receipt.amount_due),
                "currency": receipt.currency,
                "delivery_address": receipt.delivery_address,
                "recipient_name": receipt.recipient_name,
                "is_verified": receipt.is_verified,
                "verified_at": receipt.verified_at.isoformat() if receipt.verified_at else None,
                "issued_at": receipt.issued_at.isoformat() if receipt.issued_at else None,
                "order_id": receipt.payment.order_id if receipt.payment else None
            }
            for receipt in receipts
        ]
    
    def mark_as_paid(
        self,
        receipt_number: str,
        db: Session,
        payment_method: str = "CASH"
    ) -> Dict:
        """Mark a delivery receipt as paid (after delivery)"""
        receipt = db.query(DeliveryReceipt).filter(
            DeliveryReceipt.receipt_number == receipt_number
        ).first()
        
        if not receipt:
            raise ValueError("Receipt not found")
        
        if receipt.is_verified:
            return {
                "receipt_number": receipt_number,
                "message": "Receipt already verified and paid"
            }
        
        # Mark as verified and paid
        receipt.is_verified = True
        receipt.verified_at = datetime.now()
        
        payment = receipt.payment
        payment.status = PaymentStatus.SUCCESS
        payment.completed_at = datetime.now()
        payment.payment_metadata = payment.payment_metadata or {}
        payment.payment_metadata["payment_method_used"] = payment_method
        
        # Update order status
        order = payment.order
        if order:
            order.status = "DELIVERED"
        
        db.commit()
        db.refresh(receipt)
        
        return {
            "receipt_number": receipt_number,
            "amount_paid": float(receipt.amount_due),
            "paid_at": receipt.verified_at.isoformat() if receipt.verified_at else None,
            "message": "Payment recorded successfully"
        }


# Singleton instance
delivery_receipt_service = DeliveryReceiptService()
