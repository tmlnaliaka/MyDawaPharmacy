import enum
from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    DateTime,
    Boolean,
    Numeric,
    Text,
    JSON,
    Table,
    Enum as SAEnum,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.db.base import Base

Base = Base


class OrderStatus(enum.Enum):
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    AWAITING_PAYMENT = "AWAITING_PAYMENT"
    PAID_AWAITING_DISPATCH = "PAID_AWAITING_DISPATCH"
    DISPATCHED = "DISPATCHED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class VerificationStatus(str, enum.Enum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("assigned_at", DateTime(timezone=True), server_default=func.now()),
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    phone = Column(String(50))
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    orders = relationship("Order", back_populates="user")
    roles = relationship("Role", secondary=user_roles, back_populates="users")
    cart_items = relationship("CartItem", back_populates="user", cascade="all, delete-orphan")


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False)
    description = Column(Text)

    users = relationship("User", secondary=user_roles, back_populates="roles")


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text)
    is_prescription_required = Column(Boolean, default=False)

    products = relationship("Product", back_populates="category")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    description = Column(Text)
    price = Column(Numeric(10, 2), nullable=False)
    is_prescription_required = Column(Boolean, default=False, index=True)
    requires_consultation = Column(Boolean, default=False)
    dosage_form = Column(String(100))
    strength = Column(String(100))
    sku = Column(String(100), unique=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"))
    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    inventory = relationship("Inventory", back_populates="product", uselist=False)
    category = relationship("Category", back_populates="products")


class Inventory(Base):
    __tablename__ = "inventory"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), unique=True, nullable=False)
    quantity_on_hand = Column(Integer, nullable=False, default=0)
    reserved_quantity = Column(Integer, nullable=False, default=0)
    reorder_level = Column(Integer, nullable=False, default=10)
    last_stock_update = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    product = relationship("Product", back_populates="inventory")


class CartItem(Base):
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="cart_items")
    product = relationship("Product")

    __table_args__ = (UniqueConstraint("user_id", "product_id", name="uq_user_product_cart"),)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    order_number = Column(String(50), unique=True, nullable=False, index=True)
    status = Column(SAEnum(OrderStatus), nullable=False, index=True)
    total_amount = Column(Numeric(10, 2), nullable=False)
    currency = Column(String(10), default="KES")
    notes = Column(Text)
    discount_code = Column(String(50), nullable=True)
    discount_amount = Column(Numeric(10, 2), nullable=False, default=0)
    tax_amount = Column(Numeric(10, 2), nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    prescription = relationship("Prescription", back_populates="order", uselist=False)
    payments = relationship("Payment", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(10, 2), nullable=False)
    pharmacist_notes = Column(Text)
    generic_substitute_id = Column(Integer, ForeignKey("products.id", ondelete="SET NULL"))
    is_verified = Column(Boolean, default=False)

    order = relationship("Order", back_populates="items")
    product = relationship("Product", foreign_keys=[product_id])
    generic_substitute = relationship("Product", foreign_keys=[generic_substitute_id])

    @property
    def product_name(self) -> str:
        return self.product.name if self.product else ""


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    encrypted_file_path = Column(String(500), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    mime_type = Column(String(100), nullable=False)
    upload_timestamp = Column(DateTime(timezone=True), server_default=func.now())
    verification_status = Column(SAEnum(VerificationStatus), default=VerificationStatus.PENDING, index=True)
    pharmacist_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    verification_timestamp = Column(DateTime(timezone=True))
    rejection_reason = Column(Text)

    order = relationship("Order", back_populates="prescription")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action_taken = Column(String(100), nullable=False)
    table_affected = Column(String(100), nullable=False)
    record_id = Column(Integer, index=True)
    previous_values = Column(JSON)
    new_values = Column(JSON)
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    ip_address = Column(String(45))
    user_agent = Column(Text)

    user = relationship("User")


class SiteContent(Base):
    __tablename__ = "site_content"

    id = Column(Integer, primary_key=True, index=True)
    page = Column(String(100), nullable=False, index=True)
    section = Column(String(100), nullable=False, index=True)
    content = Column(JSON, nullable=False, default=dict)
    is_active = Column(Boolean, default=True, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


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


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = Column(Numeric(10, 2), nullable=False)
    payment_method = Column(SAEnum(PaymentMethodType), nullable=False)
    transaction_id = Column(String(255), unique=True)
    status = Column(SAEnum(PaymentStatus), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True))
    failed_reason = Column(Text)
    payment_metadata = Column(JSON)
    retry_count = Column(Integer, default=0)
    webhook_received = Column(Boolean, default=False)

    order = relationship("Order", back_populates="payments")
    mpesa_transaction = relationship("MpesaTransaction", back_populates="payment", uselist=False)
    card_payment = relationship("CardPayment", back_populates="payment", uselist=False)
    delivery_receipt = relationship("DeliveryReceipt", back_populates="payment", uselist=False)


class NewsletterSubscriber(Base):
    __tablename__ = "newsletter_subscribers"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    subscribed_at = Column(DateTime(timezone=True), server_default=func.now())
    is_active = Column(Boolean, default=True, nullable=False)


class Consultation(Base):
    __tablename__ = "consultations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    doctor_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    consultation_type = Column(String(50), default="general")
    preferred_date = Column(String(20), nullable=True)
    preferred_time = Column(String(20), nullable=True)
    mode = Column(String(20), default="video")  # video, phone, chat
    request_message = Column(Text, nullable=False)
    attachment_paths = Column(JSON, default=list)
    doctor_response = Column(Text, nullable=True)
    status = Column(String(20), default="pending", index=True)  # pending, accepted, rejected, completed
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", foreign_keys=[user_id])
    doctor = relationship("User", foreign_keys=[doctor_id])


class HIVTestSubmission(Base):
    __tablename__ = "hiv_test_submissions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    test_date = Column(String(20), nullable=False)
    facility = Column(String(255), nullable=False)
    test_result = Column(String(30), nullable=False)  # negative, positive
    test_type = Column(String(50), nullable=False)    # rapid, elisa, pcr, western-blot, other
    notes = Column(Text, nullable=True)
    encrypted_file_path = Column(String(500), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    mime_type = Column(String(100), nullable=False)
    status = Column(String(20), default="PENDING", index=True)  # PENDING, REVIEWED, FOLLOW_UP
    reviewer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", foreign_keys=[user_id])
    reviewer = relationship("User", foreign_keys=[reviewer_id])


class SupportInquiry(Base):
    __tablename__ = "support_inquiries"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    name = Column(String(255), nullable=True)
    email = Column(String(255), nullable=True)
    message = Column(Text, nullable=False)
    status = Column(String(20), default="OPEN", index=True)  # OPEN, RESPONDED, CLOSED
    response = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", foreign_keys=[user_id])


class MpesaTransaction(Base):
    __tablename__ = "mpesa_transactions"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, unique=True)
    phone_number = Column(String(20), nullable=False)
    merchant_request_id = Column(String(255), unique=True)
    checkout_request_id = Column(String(255), unique=True)
    response_code = Column(String(10))
    response_description = Column(Text)
    customer_message = Column(Text)
    callback_metadata = Column(JSON)
    stk_push_sent = Column(Boolean, default=False)
    stk_push_timestamp = Column(DateTime(timezone=True))
    callback_received = Column(Boolean, default=False)
    callback_timestamp = Column(DateTime(timezone=True))

    payment = relationship("Payment", back_populates="mpesa_transaction")


class CardPayment(Base):
    __tablename__ = "card_payments"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, unique=True)
    card_last_four = Column(String(4))
    card_brand = Column(String(50))  # Visa, Mastercard, etc.
    card_token = Column(String(255), unique=True)  # Secure token from payment gateway
    cardholder_name = Column(String(255))
    expiry_month = Column(Integer)
    expiry_year = Column(Integer)
    is_linked = Column(Boolean, default=False)
    linked_at = Column(DateTime(timezone=True))
    fraud_score = Column(Integer)  # 0-100, higher = more suspicious
    fraud_check_passed = Column(Boolean, nullable=True)
    three_d_secure_verified = Column(Boolean, default=False)
    gateway_response = Column(JSON)

    payment = relationship("Payment", back_populates="card_payment")


class SavedCard(Base):
    __tablename__ = "saved_cards"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_token = Column(String(255), unique=True, nullable=False)
    card_last_four = Column(String(4), nullable=False)
    card_brand = Column(String(50), nullable=False)
    cardholder_name = Column(String(255))
    expiry_month = Column(Integer, nullable=False)
    expiry_year = Column(Integer, nullable=False)
    is_default = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_used_at = Column(DateTime(timezone=True))

    user = relationship("User")


class DeliveryReceipt(Base):
    __tablename__ = "delivery_receipts"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, unique=True)
    receipt_number = Column(String(50), unique=True, nullable=False, index=True)
    verification_code = Column(String(32), unique=True, nullable=False)  # Special credential for verification
    verification_code_expires_at = Column(DateTime(timezone=True), nullable=False)
    delivery_address = Column(Text, nullable=False)
    delivery_instructions = Column(Text)
    recipient_name = Column(String(255), nullable=False)
    recipient_phone = Column(String(20), nullable=False)
    is_verified = Column(Boolean, default=False)
    verified_at = Column(DateTime(timezone=True))
    verified_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    amount_due = Column(Numeric(10, 2), nullable=False)
    currency = Column(String(10), default="KES")
    issued_at = Column(DateTime(timezone=True), server_default=func.now())

    payment = relationship("Payment", back_populates="delivery_receipt")
    verifier = relationship("User")
