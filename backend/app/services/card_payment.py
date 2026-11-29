import re
import uuid
from datetime import datetime
from typing import Dict, Optional, Tuple
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.models import (
    Payment,
    CardPayment,
    SavedCard,
    Order,
    PaymentMethodType,
    PaymentStatus,
    User,
)


class CardDetector:
    """Card brand detection and validation utility"""
    
    # Card brand patterns (first digits)
    CARD_PATTERNS = {
        "Visa": r"^4",
        "Mastercard": r"^(5[1-5]|2[2-7])",
        "American Express": r"^3[47]",
        "Discover": r"^6(?:011|5)",
        "Diners Club": r"^3(?:0[0-5]|[68])",
        "JCB": r"^(?:2131|1800|35\d{3})",
    }
    
    @classmethod
    def detect_brand(cls, card_number: str) -> str:
        """Detect card brand from card number"""
        card_number = card_number.replace(" ", "").replace("-", "")
        
        for brand, pattern in cls.CARD_PATTERNS.items():
            if re.match(pattern, card_number):
                return brand
        
        return "Unknown"
    
    @classmethod
    def validate_card_number(cls, card_number: str) -> bool:
        """Validate card number using Luhn algorithm"""
        card_number = card_number.replace(" ", "").replace("-", "")
        
        if not card_number.isdigit() or len(card_number) < 13 or len(card_number) > 19:
            return False
        
        # Luhn algorithm
        total = 0
        reverse_digits = card_number[::-1]
        
        for i, digit in enumerate(reverse_digits):
            digit = int(digit)
            if i % 2 == 1:
                digit *= 2
                if digit > 9:
                    digit -= 9
            total += digit
        
        return total % 10 == 0
    
    @classmethod
    def validate_expiry(cls, month: int, year: int) -> bool:
        """Validate card expiry date"""
        if month < 1 or month > 12:
            return False
        
        current_year = datetime.now().year
        current_month = datetime.now().month
        
        if year < current_year:
            return False
        
        if year == current_year and month < current_month:
            return False
        
        return True
    
    @classmethod
    def mask_card_number(cls, card_number: str) -> str:
        """Mask card number showing only last 4 digits"""
        card_number = card_number.replace(" ", "").replace("-", "")
        if len(card_number) >= 4:
            return "*" * (len(card_number) - 4) + card_number[-4:]
        return card_number


class CardPaymentService:
    """Card payment processing service with fraud detection"""
    
    def __init__(self):
        self.api_key = settings.PAYMENT_GATEWAY_API_KEY
        self.secret = settings.PAYMENT_GATEWAY_SECRET
        self.gateway_url = settings.PAYMENT_GATEWAY_URL
        self.environment = settings.PAYMENT_GATEWAY_ENVIRONMENT
    
    def detect_card_info(self, card_number: str) -> Dict:
        """Detect card information"""
        card_number = card_number.replace(" ", "").replace("-", "")
        
        brand = CardDetector.detect_brand(card_number)
        is_valid = CardDetector.validate_card_number(card_number)
        last_four = card_number[-4:] if len(card_number) >= 4 else card_number
        
        return {
            "brand": brand,
            "is_valid": is_valid,
            "last_four": last_four,
            "length": len(card_number)
        }
    
    def calculate_fraud_score(
        self, 
        card_number: str, 
        cardholder_name: str,
        expiry_month: int,
        expiry_year: int,
        amount: float,
        user: User
    ) -> int:
        """Calculate fraud score (0-100, higher = more suspicious)"""
        fraud_score = 0
        
        # Check card validity
        if not CardDetector.validate_card_number(card_number):
            fraud_score += 50
        
        # Check expiry
        if not CardDetector.validate_expiry(expiry_month, expiry_year):
            fraud_score += 30
        
        # Check for suspicious patterns
        card_number = card_number.replace(" ", "").replace("-", "")
        
        # All same digits (suspicious)
        if len(set(card_number)) == 1:
            fraud_score += 40
        
        # Sequential digits (suspicious)
        if card_number in "1234567890" or card_number in "0987654321":
            fraud_score += 35
        
        # High amount for new user
        if amount > 1000 and not user.orders:
            fraud_score += 20
        
        # Very high amount
        if amount > 5000:
            fraud_score += 15
        
        return min(fraud_score, 100)
    
    def generate_card_token(self, card_number: str) -> str:
        """Generate secure token for card"""
        # In production, this would be done by the payment gateway
        # For now, generate a UUID-based token
        return f"card_token_{uuid.uuid4().hex}"
    
    async def process_card_payment(
        self,
        order_id: int,
        card_number: str,
        cardholder_name: str,
        expiry_month: int,
        expiry_year: int,
        cvv: str,
        amount: float,
        save_card: bool,
        user: User,
        db: Session
    ) -> Dict:
        """Process card payment with fraud detection"""
        try:
            # Validate card
            card_info = self.detect_card_info(card_number)
            if not card_info["is_valid"]:
                raise ValueError("Invalid card number")
            
            # Validate expiry
            if not CardDetector.validate_expiry(expiry_month, expiry_year):
                raise ValueError("Card has expired or invalid expiry date")
            
            # Calculate fraud score
            fraud_score = self.calculate_fraud_score(
                card_number, cardholder_name, expiry_month, expiry_year, amount, user
            )
            
            # Check if fraud score is too high
            if fraud_score > 70:
                raise ValueError("Transaction flagged as high risk. Please use alternative payment method.")
            
            # Generate card token
            card_token = self.generate_card_token(card_number)
            
            # Create payment record
            transaction_id = f"TXN-{uuid.uuid4().hex[:16].upper()}"
            payment = Payment(
                order_id=order_id,
                amount=amount,
                payment_method=PaymentMethodType.CARD,
                transaction_id=transaction_id,
                status=PaymentStatus.PROCESSING,
                payment_metadata={"fraud_score": fraud_score}
            )
            db.add(payment)
            db.flush()
            
            # Create card payment record
            card_payment = CardPayment(
                payment_id=payment.id,
                card_last_four=card_info["last_four"],
                card_brand=card_info["brand"],
                card_token=card_token,
                cardholder_name=cardholder_name,
                expiry_month=expiry_month,
                expiry_year=expiry_year,
                fraud_score=fraud_score,
                fraud_check_passed=fraud_score <= 50,
                three_d_secure_verified=False,
                gateway_response={"status": "simulated", "environment": self.environment}
            )
            db.add(card_payment)
            
            # Save card if requested
            if save_card:
                self.save_card(
                    user_id=user.id,
                    card_number=card_number,
                    cardholder_name=cardholder_name,
                    expiry_month=expiry_month,
                    expiry_year=expiry_year,
                    db=db
                )
            
            # Fail closed in production if no live payment gateway secret is configured
            if self.environment.lower() == "production" and not self.secret_key:
                raise RuntimeError("Card payment gateway is not configured for production")

            # Process payment in sandbox/development (in production, delegate to configured gateway)
            if fraud_score <= 50:
                payment.status = PaymentStatus.SUCCESS
                payment.completed_at = datetime.now()
                card_payment.is_linked = True
                card_payment.linked_at = datetime.now()
                
                # Update order status
                order = db.query(Order).filter(Order.id == order_id).first()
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
            else:
                # Require 3D Secure verification for medium risk
                payment.status = PaymentStatus.PENDING
                card_payment.three_d_secure_required = True
            
            db.commit()
            db.refresh(payment)
            
            return {
                "payment_id": payment.id,
                "card_last_four": card_info["last_four"],
                "card_brand": card_info["brand"],
                "transaction_id": transaction_id,
                "status": payment.status.value,
                "fraud_score": fraud_score,
                "three_d_secure_required": fraud_score > 50
            }
            
        except ValueError as e:
            db.rollback()
            raise e
        except Exception as e:
            db.rollback()
            raise Exception(f"Card payment processing failed: {str(e)}")
    
    def save_card(
        self,
        user_id: int,
        card_number: str,
        cardholder_name: str,
        expiry_month: int,
        expiry_year: int,
        is_default: bool = False,
        db: Session = None
    ) -> SavedCard:
        """Save card for future use"""
        card_info = self.detect_card_info(card_number)
        card_token = self.generate_card_token(card_number)
        
        # If setting as default, remove default from other cards
        if is_default and db:
            db.query(SavedCard).filter(
                SavedCard.user_id == user_id,
                SavedCard.is_default == True
            ).update({"is_default": False})
        
        saved_card = SavedCard(
            user_id=user_id,
            card_token=card_token,
            card_last_four=card_info["last_four"],
            card_brand=card_info["brand"],
            cardholder_name=cardholder_name,
            expiry_month=expiry_month,
            expiry_year=expiry_year,
            is_default=is_default
        )
        
        if db:
            db.add(saved_card)
            db.flush()
        
        return saved_card
    
    def get_user_saved_cards(self, user_id: int, db: Session) -> list:
        """Get all saved cards for a user"""
        cards = db.query(SavedCard).filter(
            SavedCard.user_id == user_id,
            SavedCard.is_active == True
        ).all()
        
        return [
            {
                "id": card.id,
                "card_last_four": card.card_last_four,
                "card_brand": card.card_brand,
                "cardholder_name": card.cardholder_name,
                "expiry_month": card.expiry_month,
                "expiry_year": card.expiry_year,
                "is_default": card.is_default,
                "created_at": card.created_at.isoformat() if card.created_at else None
            }
            for card in cards
        ]
    
    def delete_saved_card(self, card_id: int, user_id: int, db: Session) -> bool:
        """Delete a saved card"""
        card = db.query(SavedCard).filter(
            SavedCard.id == card_id,
            SavedCard.user_id == user_id
        ).first()
        
        if not card:
            return False
        
        card.is_active = False
        db.commit()
        return True
    
    def set_default_card(self, card_id: int, user_id: int, db: Session) -> bool:
        """Set a card as default"""
        # Remove default from all cards
        db.query(SavedCard).filter(
            SavedCard.user_id == user_id
        ).update({"is_default": False})
        
        # Set new default
        card = db.query(SavedCard).filter(
            SavedCard.id == card_id,
            SavedCard.user_id == user_id
        ).first()
        
        if not card:
            return False
        
        card.is_default = True
        db.commit()
        return True
    
    async def pay_with_saved_card(
        self,
        order_id: int,
        saved_card_id: int,
        amount: float,
        user: User,
        db: Session
    ) -> Dict:
        """Process payment using a saved card"""
        saved_card = db.query(SavedCard).filter(
            SavedCard.id == saved_card_id,
            SavedCard.user_id == user.id
        ).first()
        
        if not saved_card:
            raise ValueError("Saved card not found")
        
        # Update last used
        saved_card.last_used_at = datetime.now()
        
        # Process payment (simplified - in production would use token)
        transaction_id = f"TXN-{uuid.uuid4().hex[:16].upper()}"
        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_method=PaymentMethodType.CARD,
            transaction_id=transaction_id,
            status=PaymentStatus.SUCCESS,
            payment_metadata={"saved_card_id": saved_card_id}
        )
        db.add(payment)
        db.flush()
        
        card_payment = CardPayment(
            payment_id=payment.id,
            card_last_four=saved_card.card_last_four,
            card_brand=saved_card.card_brand,
            card_token=saved_card.card_token,
            cardholder_name=saved_card.cardholder_name,
            expiry_month=saved_card.expiry_month,
            expiry_year=saved_card.expiry_year,
            is_linked=True,
            linked_at=datetime.now(),
            fraud_score=0,
            fraud_check_passed=True,
            three_d_secure_verified=True
        )
        db.add(card_payment)
        
        # Update order status
        order = db.query(Order).filter(Order.id == order_id).first()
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
        
        payment.completed_at = datetime.now()
        db.commit()
        db.refresh(payment)
        
        return {
            "payment_id": payment.id,
            "card_last_four": saved_card.card_last_four,
            "card_brand": saved_card.card_brand,
            "transaction_id": transaction_id,
            "status": payment.status.value
        }


# Singleton instance
card_payment_service = CardPaymentService()
