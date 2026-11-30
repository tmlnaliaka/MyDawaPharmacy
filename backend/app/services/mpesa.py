import base64
import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Dict, Optional
import httpx
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.models import (
    Payment,
    MpesaTransaction,
    Order,
    PaymentMethodType,
    PaymentStatus,
)


class MpesaService:
    """Daraja M-Pesa Integration Service"""
    
    def __init__(self):
        self.consumer_key = settings.MPESA_CONSUMER_KEY
        self.consumer_secret = settings.MPESA_CONSUMER_SECRET
        self.passkey = settings.MPESA_PASSKEY
        self.shortcode = settings.MPESA_SHORTCODE
        self.environment = settings.MPESA_ENVIRONMENT
        self.callback_url = settings.MPESA_CALLBACK_URL
        
        # Set URLs based on environment
        if self.environment == "production":
            self.auth_url = "https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials"
            self.stk_push_url = "https://api.safaricom.co.ke/mpesa/stkpush/v1/processrequest"
        else:
            # Sandbox environment
            self.auth_url = settings.MPESA_AUTH_URL
            self.stk_push_url = settings.MPESA_STK_PUSH_URL
            
        self._access_token = None
        self._token_expiry = None
    
    async def get_access_token(self) -> str:
        """Get OAuth access token from M-Pesa"""
        if self._access_token and self._token_expiry and datetime.now() < self._token_expiry:
            return self._access_token
        
        auth_string = f"{self.consumer_key}:{self.consumer_secret}"
        encoded_auth = base64.b64encode(auth_string.encode()).decode()
        
        headers = {
            "Authorization": f"Basic {encoded_auth}",
            "Content-Type": "application/json"
        }
        
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
            response = await client.get(self.auth_url, headers=headers)
            response.raise_for_status()
            data = response.json()
            
            self._access_token = data.get("access_token")
            # Token expires in 1 hour, set expiry to 55 minutes to be safe
            self._token_expiry = datetime.now() + timedelta(minutes=55)
            
            return self._access_token
    
    def generate_password(self, timestamp: str) -> str:
        """Generate password for STK push"""
        data_to_encode = f"{self.shortcode}{self.passkey}{timestamp}"
        encoded_string = base64.b64encode(data_to_encode.encode()).decode()
        return encoded_string
    
    async def initiate_stk_push(
        self, 
        phone_number: str, 
        amount: float, 
        order_id: int,
        db: Session
    ) -> Dict:
        """Initiate STK Push payment"""
        try:
            # Format phone number (remove leading +254 or 0, add 254)
            phone_number = phone_number.replace("+", "").replace(" ", "")
            if phone_number.startswith("0"):
                phone_number = "254" + phone_number[1:]
            elif not phone_number.startswith("254"):
                phone_number = "254" + phone_number
            
            # Local/sandbox simulation when Daraja credentials are missing or sandbox rejects placeholders
            def _sandbox_fallback():
                mr_id = f"SANDBOX-MR-{uuid.uuid4().hex[:10].upper()}"
                cr_id = f"SANDBOX-CR-{uuid.uuid4().hex[:10].upper()}"
                return mr_id, cr_id, {
                    "ResponseCode": "0",
                    "ResponseDescription": "Sandbox STK Push simulated successfully",
                    "CustomerMessage": "Sandbox STK Push initiated. Complete payment on your phone.",
                    "MerchantRequestID": mr_id,
                    "CheckoutRequestID": cr_id,
                }

            if self.environment != "production" and (not self.consumer_key or not self.consumer_secret):
                merchant_request_id, checkout_request_id, data = _sandbox_fallback()
            else:
                try:
                    access_token = await self.get_access_token()
                    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
                    password = self.generate_password(timestamp)

                    callback_url = f"{self.callback_url}/api/v1/payments/mpesa/callback"
                    if settings.MPESA_CALLBACK_SECRET:
                        callback_url = f"{callback_url}?secret={settings.MPESA_CALLBACK_SECRET}"
                    payload = {
                        "BusinessShortCode": self.shortcode,
                        "Password": password,
                        "Timestamp": timestamp,
                        "TransactionType": "CustomerPayBillOnline",
                        "Amount": int(round(amount)),
                        "PartyA": phone_number,
                        "PartyB": self.shortcode,
                        "PhoneNumber": phone_number,
                        "CallBackURL": callback_url,
                        "AccountReference": f"ORD-{order_id}",
                        "TransactionDesc": f"Payment for Order {order_id}"
                    }

                    headers = {
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json"
                    }

                    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
                        response = await client.post(self.stk_push_url, json=payload, headers=headers)
                        response.raise_for_status()
                        data = response.json()

                    merchant_request_id = data.get("MerchantRequestID") or str(uuid.uuid4())
                    checkout_request_id = data.get("CheckoutRequestID") or str(uuid.uuid4())
                except httpx.HTTPError:
                    if self.environment != "production":
                        merchant_request_id, checkout_request_id, data = _sandbox_fallback()
                    else:
                        raise
                
                # Create payment record
                payment = Payment(
                    order_id=order_id,
                    amount=amount,
                    payment_method=PaymentMethodType.MPESA,
                    transaction_id=checkout_request_id,
                    status=PaymentStatus.PENDING,
                    payment_metadata={"merchant_request_id": merchant_request_id}
                )
                db.add(payment)
                db.flush()
                
                # Create M-Pesa transaction record
                mpesa_transaction = MpesaTransaction(
                    payment_id=payment.id,
                    phone_number=phone_number,
                    merchant_request_id=merchant_request_id,
                    checkout_request_id=checkout_request_id,
                    response_code=data.get("ResponseCode"),
                    response_description=data.get("ResponseDescription"),
                    customer_message=data.get("CustomerMessage"),
                    stk_push_sent=True,
                    stk_push_timestamp=datetime.now()
                )
                db.add(mpesa_transaction)
                db.commit()
                db.refresh(payment)
                
                return {
                    "payment_id": payment.id,
                    "merchant_request_id": merchant_request_id,
                    "checkout_request_id": checkout_request_id,
                    "customer_message": data.get("CustomerMessage", ""),
                    "response_code": data.get("ResponseCode", ""),
                    "response_description": data.get("ResponseDescription", "")
                }
                
        except httpx.HTTPError as e:
            raise Exception(f"M-Pesa STK push failed: {str(e)}")
        except Exception as e:
            raise Exception(f"Payment initiation failed: {str(e)}")
    
    def process_callback(self, callback_data: Dict, db: Session) -> bool:
        """Process M-Pesa callback"""
        try:
            body = callback_data.get("Body", {})
            stk_callback = body.get("stkCallback", {})
            
            merchant_request_id = stk_callback.get("MerchantRequestID")
            checkout_request_id = stk_callback.get("CheckoutRequestID")
            result_code = stk_callback.get("ResultCode")
            result_desc = stk_callback.get("ResultDesc")
            
            # Find the transaction
            mpesa_transaction = db.query(MpesaTransaction).filter(
                MpesaTransaction.merchant_request_id == merchant_request_id,
                MpesaTransaction.checkout_request_id == checkout_request_id
            ).first()
            
            if not mpesa_transaction:
                return False

            payment = mpesa_transaction.payment
            # Idempotency guard: ignore duplicate webhook deliveries to prevent double stock deduction
            if mpesa_transaction.callback_received or (
                payment and (payment.webhook_received or payment.status in (PaymentStatus.SUCCESS, PaymentStatus.FAILED))
            ):
                return True

            # Update transaction record
            mpesa_transaction.callback_received = True
            mpesa_transaction.callback_timestamp = datetime.now()
            mpesa_transaction.response_code = str(result_code)
            mpesa_transaction.response_description = result_desc
            mpesa_transaction.callback_metadata = stk_callback

            # Update payment status (Daraja sends integer 0 or string "0" on success)
            if str(result_code) == "0":  # Success
                payment.status = PaymentStatus.SUCCESS
                payment.completed_at = datetime.now()
                payment.webhook_received = True

                # Update order status
                order = payment.order
                if order:
                    from app.models.models import Inventory, OrderStatus
                    order.status = OrderStatus.PAID_AWAITING_DISPATCH

                    # Update inventory
                    for item in order.items:
                        inv = db.query(Inventory).filter(
                            Inventory.product_id == item.product_id
                        ).first()
                        if inv:
                            inv.reserved_quantity = max(inv.reserved_quantity - item.quantity, 0)
                            inv.quantity_on_hand = max(inv.quantity_on_hand - item.quantity, 0)
            else:
                payment.status = PaymentStatus.FAILED
                payment.failed_reason = result_desc
                payment.webhook_received = True
                
                # Increment retry count if applicable
                if payment.retry_count < settings.PAYMENT_MAX_RETRIES:
                    payment.retry_count += 1
            
            db.commit()
            return True
            
        except Exception as e:
            db.rollback()
            raise Exception(f"Callback processing failed: {str(e)}")
    
    def check_transaction_status(
        self, 
        merchant_request_id: str, 
        checkout_request_id: str,
        db: Session
    ) -> Dict:
        """Check transaction status (for manual polling if callback fails)"""
        mpesa_transaction = db.query(MpesaTransaction).filter(
            MpesaTransaction.merchant_request_id == merchant_request_id,
            MpesaTransaction.checkout_request_id == checkout_request_id
        ).first()
        
        if not mpesa_transaction:
            return {"error": "Transaction not found"}
        
        payment = mpesa_transaction.payment
        
        return {
            "payment_id": payment.id,
            "status": payment.status.value,
            "callback_received": mpesa_transaction.callback_received,
            "response_code": mpesa_transaction.response_code,
            "response_description": mpesa_transaction.response_description,
            "created_at": payment.created_at.isoformat() if payment.created_at else None,
            "completed_at": payment.completed_at.isoformat() if payment.completed_at else None
        }


# Singleton instance
mpesa_service = MpesaService()
