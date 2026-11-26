import enum
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator, ConfigDict
from datetime import datetime


class OrderStatus(str, enum.Enum):
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    AWAITING_PAYMENT = "AWAITING_PAYMENT"
    PAID_AWAITING_DISPATCH = "PAID_AWAITING_DISPATCH"
    DISPATCHED = "DISPATCHED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class PaymentMethodType(str, enum.Enum):
    MPESA = "MPESA"
    CARD = "CARD"
    CASH_ON_DELIVERY = "CASH_ON_DELIVERY"
    BANK_TRANSFER = "BANK_TRANSFER"


class PaymentStatus(str, enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REFUNDED = "REFUNDED"


class UserBase(BaseModel):
    email: EmailStr
    full_name: str = Field(..., max_length=200)


class UserCreate(UserBase):
    password: str = Field(..., min_length=8, max_length=72)
    phone: Optional[str] = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v[:72]


class RoleOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class User(UserBase):
    id: int
    is_active: bool
    roles: List[RoleOut] = []
    model_config = ConfigDict(from_attributes=True)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    user_id: Optional[int] = None


class ProductBase(BaseModel):
    name: str
    description: Optional[str] = None
    price: float = Field(..., gt=0)
    is_prescription_required: bool = False
    dosage_form: Optional[str] = None
    strength: Optional[str] = None
    sku: Optional[str] = None


class ProductCreate(ProductBase):
    category_id: Optional[int] = None
    is_active: bool = True


class Product(ProductBase):
    id: int
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class CategoryBase(BaseModel):
    name: str
    description: Optional[str] = None
    is_prescription_required: bool = False


class CategoryCreate(CategoryBase):
    pass


class Category(CategoryBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class OrderItemBase(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0)

    @field_validator("quantity")
    @classmethod
    def quantity_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Quantity must be greater than 0")
        return v


class OrderItemCreate(OrderItemBase):
    pass


class OrderItem(OrderItemBase):
    id: int
    unit_price: float
    product_name: Optional[str] = None
    is_verified: bool = False
    model_config = ConfigDict(from_attributes=True)


class OrderBase(BaseModel):
    notes: Optional[str] = None
    discount_code: Optional[str] = None


class OrderCreate(OrderBase):
    items: List[OrderItemCreate]


class Order(OrderBase):
    id: int
    order_number: str
    status: str
    total_amount: float
    subtotal: float = 0.0
    tax_amount: float = 0.0
    discount_amount: float = 0.0
    currency: str
    created_at: datetime
    items: List[OrderItem] = []
    model_config = ConfigDict(from_attributes=True)


class OrderSummary(BaseModel):
    order_number: str
    status: str
    total_amount: float
    payment_status: str
    created_at: datetime


class PrescriptionUpload(BaseModel):
    order_id: int


class PrescriptionVerify(BaseModel):
    order_id: int
    items: Optional[List[dict]] = None
    rejection_reason: Optional[str] = None


class OrderVerification(BaseModel):
    order_id: int
    action: str
    notes: Optional[str] = None
    modified_items: Optional[List[dict]] = None


class PaymentCreate(BaseModel):
    order_id: int
    payment_method: PaymentMethodType
    amount: float = Field(..., gt=0)


class Payment(BaseModel):
    id: int
    order_id: int
    amount: float
    payment_method: str
    status: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class MpesaPaymentRequest(BaseModel):
    order_id: int
    phone_number: str = Field(..., min_length=10, max_length=20)
    amount: float = Field(..., gt=0)


class MpesaPaymentResponse(BaseModel):
    payment_id: int
    merchant_request_id: str
    checkout_request_id: str
    customer_message: str
    response_code: str
    response_description: str


class MpesaCallback(BaseModel):
    Body: dict


class CardPaymentRequest(BaseModel):
    order_id: int
    card_number: str = Field(..., min_length=13, max_length=19)
    cardholder_name: str = Field(..., min_length=2, max_length=255)
    expiry_month: int = Field(..., ge=1, le=12)
    expiry_year: int = Field(..., ge=2024, le=2099)
    cvv: str = Field(..., min_length=3, max_length=4)
    save_card: bool = False
    amount: float = Field(..., gt=0)


class CardPaymentResponse(BaseModel):
    payment_id: int
    card_last_four: str
    card_brand: str
    transaction_id: str
    status: str
    fraud_score: Optional[int] = None
    three_d_secure_required: bool = False


class SavedCardCreate(BaseModel):
    card_number: str = Field(..., min_length=13, max_length=19)
    cardholder_name: str = Field(..., min_length=2, max_length=255)
    expiry_month: int = Field(..., ge=1, le=12)
    expiry_year: int = Field(..., ge=2024, le=2099)
    is_default: bool = False


class SavedCardResponse(BaseModel):
    id: int
    card_last_four: str
    card_brand: str
    cardholder_name: str
    expiry_month: int
    expiry_year: int
    is_default: bool
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class DeliveryReceiptRequest(BaseModel):
    order_id: int
    delivery_address: str = Field(..., min_length=10, max_length=500)
    delivery_instructions: Optional[str] = Field(None, max_length=500)
    recipient_name: str = Field(..., min_length=2, max_length=255)
    recipient_phone: str = Field(..., min_length=10, max_length=20)
    amount_due: float = Field(..., gt=0)


class DeliveryReceiptResponse(BaseModel):
    payment_id: int
    receipt_number: str
    verification_code: str
    verification_code_expires_at: datetime
    amount_due: float
    currency: str
    issued_at: datetime
    model_config = ConfigDict(from_attributes=True)


class DeliveryVerificationRequest(BaseModel):
    receipt_number: str
    verification_code: str = Field(..., min_length=32, max_length=32)


class DeliveryVerificationResponse(BaseModel):
    is_verified: bool
    receipt_number: str
    amount_due: float
    verified_at: Optional[datetime] = None
    message: str


class InventoryBase(BaseModel):
    quantity_on_hand: int = Field(..., ge=0)
    reserved_quantity: int = Field(..., ge=0)
    reorder_level: int = Field(..., ge=0)


class Inventory(InventoryBase):
    product_id: int
    product_name: str
    available: int
    model_config = ConfigDict(from_attributes=True)


class CartItemBase(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0, le=100)

    @field_validator("quantity")
    @classmethod
    def quantity_range(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Quantity must be greater than 0")
        if v > 100:
            raise ValueError("Quantity cannot exceed 100")
        return v


class CartItemCreate(CartItemBase):
    pass


class CartItemUpdate(BaseModel):
    quantity: int = Field(..., gt=0, le=100)

    @field_validator("quantity")
    @classmethod
    def quantity_range(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Quantity must be greater than 0")
        if v > 100:
            raise ValueError("Quantity cannot exceed 100")
        return v


class CartItemResponse(BaseModel):
    id: int
    product_id: int
    quantity: int
    product_name: str
    product_price: float
    is_prescription_required: bool
    subtotal: float


class CartTotalResponse(BaseModel):
    items: List[CartItemResponse]
    subtotal: float
    discount_code: Optional[str] = None
    discount_amount: float
    tax_rate: float
    tax_amount: float
    total: float
    item_count: int


class DiscountApplyRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    model_config = ConfigDict(str_strip_whitespace=True)


class DiscountApplyResponse(BaseModel):
    code: str
    discount_amount: float
    new_total: float


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str


class AuditLogEntry(BaseModel):
    id: int
    user_id: Optional[int]
    action_taken: str
    table_affected: str
    record_id: int
    timestamp: datetime
    model_config = ConfigDict(from_attributes=True)


class SiteContent(BaseModel):
    page: str
    section: str
    content: dict
    sort_order: int = 0
    model_config = ConfigDict(from_attributes=True)


class SiteContentCreate(BaseModel):
    page: str
    section: str
    content: dict
    is_active: bool = True
    sort_order: int = 0

