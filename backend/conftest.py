import sys
import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker, Session
from fastapi.testclient import TestClient
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.db.base import Base
from app.models.models import User, Role, Product, Category, Inventory, CartItem, Order, OrderItem, Payment
from app.main import app as fastapi_app
from app.core.cache import catalog_cache
from app.core.config import settings
from app.api.v1.endpoints.auth import get_password_hash

TEST_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db: Session = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


from app.db.base import get_db as _orig_get_db
fastapi_app.dependency_overrides[_orig_get_db] = override_get_db


@pytest.fixture(autouse=True)
def setup_test_db():
    catalog_cache.clear()
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        for r in ["customer", "pharmacist", "admin"]:
            if not db.query(Role).filter(Role.name == r).first():
                db.add(Role(name=r, description=f"{r} role"))
        db.commit()
    finally:
        db.close()
    yield
    catalog_cache.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    db: Session = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client():
    return TestClient(fastapi_app)


def _make_role(db: Session, name: str) -> Role:
    role = db.query(Role).filter(Role.name == name).first()
    if not role:
        role = Role(name=name, description=f"{name} role")
        db.add(role)
        db.flush()
    return role


@pytest.fixture
def test_user(db: Session) -> User:
    user = db.query(User).filter(User.email == "test@example.com").first()
    if not user:
        user = User(
            email="test@example.com",
            hashed_password=get_password_hash("securepass123"),
            full_name="Test User",
            phone="123456789",
            is_active=True,
        )
        db.add(user)
        db.flush()
        _make_role(db, "customer")
        customer_role = db.query(Role).filter(Role.name == "customer").first()
        user.roles.append(customer_role)
        db.commit()
        db.refresh(user)
    return user


@pytest.fixture
def test_pharmacist(db: Session) -> User:
    user = db.query(User).filter(User.email == "pharmacist@example.com").first()
    if not user:
        user = User(
            email="pharmacist@example.com",
            hashed_password=get_password_hash("pharmacistpass"),
            full_name="Dr. Pharmacist",
            phone="987654321",
            is_active=True,
        )
        db.add(user)
        db.flush()
        _make_role(db, "pharmacist")
        pharmacist_role = db.query(Role).filter(Role.name == "pharmacist").first()
        user.roles.append(pharmacist_role)
        db.commit()
        db.refresh(user)
    return user


@pytest.fixture
def auth_headers(client, test_user: User) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": test_user.email, "password": "securepass123"},
    )
    token = response.json().get("access_token", "")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def pharmacist_auth_headers(client, test_pharmacist: User) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": test_pharmacist.email, "password": "pharmacistpass"},
    )
    token = response.json().get("access_token", "")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sample_category(db: Session) -> Category:
    category = db.query(Category).filter(Category.name == "Pain Relief").first()
    if not category:
        category = Category(name="Pain Relief", description="Pain relief medications", is_prescription_required=False)
        db.add(category)
        db.commit()
        db.refresh(category)
    return category


@pytest.fixture
def sample_product(db: Session, sample_category: Category) -> Product:
    product = db.query(Product).filter(Product.name == "Paracetamol 500mg").first()
    if not product:
        product = Product(
            name="Paracetamol 500mg",
            description="Pain relief",
            price=Decimal("12.99"),
            is_prescription_required=False,
            category_id=sample_category.id,
        )
        db.add(product)
        db.flush()
        inv = Inventory(product_id=product.id, quantity_on_hand=100, reserved_quantity=0, reorder_level=10)
        db.add(inv)
        db.commit()
        db.refresh(product)
    return product
