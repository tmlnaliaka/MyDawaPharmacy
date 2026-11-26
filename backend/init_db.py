import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.db.base import engine, Base, SessionLocal
from app.models.models import User, Role, Category, Product, Inventory, SiteContent
from app.api.v1.endpoints.auth import get_password_hash

HOME_CONTENT = {
    "site_info": {
        "brand_name": "PharmForYou",
        "tagline": "Your Health, Delivered",
        "service_area": "Now Serving Nairobi & Surroundings",
        "hero_description": "Order genuine medicines, upload prescriptions, and get pharmacist-verified care delivered to your door.",
        "support_email": "support@pharmforyou.co.ke",
        "support_phone": "+254 700 000 000",
        "footer_description": "Your trusted digital healthcare partner in Kenya.",
        "license": "Licensed by the Pharmacy & Poisons Board of Kenya",
    },
    "hero_stats": {
        "subtitle": "Trusted pharmacy care at your fingertips",
        "stats": [
            {"icon": "fa-star", "label": "Verified Products", "value": "100% Genuine"},
            {"icon": "fa-shield-alt", "label": "Privacy", "value": "Secure"},
            {"icon": "fa-truck", "label": "Delivery", "value": "Fast"},
        ],
    },
    "hero_cards": {
        "cards": [
            {"icon": "fa-prescription", "icon_bg": "#dcfce7", "icon_color": "#059669", "title": "Upload Prescription", "subtitle": "Pharmacist review"},
            {"icon": "fa-truck", "icon_bg": "#e0f2fe", "icon_color": "#0284c7", "title": "Fast Delivery", "subtitle": "Same-day options"},
            {"icon": "fa-pills", "icon_bg": "#fef3c7", "icon_color": "#d97706", "title": "Genuine Medicines", "subtitle": "Verified stock"},
        ],
    },
    "features": {
        "subtitle": "Clean, secure, and pharmacist-led care for every order.",
        "features": [
            {"icon": "fa-shield-alt", "style": "green", "title": "Licensed Pharmacy", "description": "Every order is handled by verified pharmacy professionals and compliant workflows."},
            {"icon": "fa-user-md", "style": "blue", "title": "Pharmacist Verified", "description": "Prescription orders are reviewed before dispensing for safer medicine use."},
            {"icon": "fa-bolt", "style": "amber", "title": "Fast Delivery", "description": "Get your medications delivered to your home or office with tracked options."},
            {"icon": "fa-tags", "style": "indigo", "title": "Affordable Care", "description": "Transparent pricing, discounts, and genuine products for everyday wellness."},
        ],
    },
    "steps": {
        "subtitle": "Four simple steps to get your medications delivered to your door.",
        "steps": [
            {"number": "1", "title": "Search & Add", "description": "Find genuine OTC products, supplements, and prescription medicines."},
            {"number": "2", "title": "Upload Prescription", "description": "For Rx medicines, upload your valid doctor's prescription securely."},
            {"number": "3", "title": "Pharmacist Review", "description": "Our pharmacists verify prescriptions and confirm availability."},
            {"number": "4", "title": "Delivery or Pickup", "description": "Receive your order at home or pick it up from a partner location."},
        ],
    },
    "footer": {
        "legal": [
            {"label": "Privacy Policy", "href": "#"},
            {"label": "Terms of Service", "href": "#"},
            {"label": "Pharmacy License", "href": "#"},
        ],
    },
}


def init_db():
    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully")
    
    db = SessionLocal()
    try:
        if not db.query(Role).filter(Role.name == "customer").first():
            db.add(Role(name="customer", description="Customer account"))
            print("Created customer role")
        if not db.query(Role).filter(Role.name == "pharmacist").first():
            db.add(Role(name="pharmacist", description="Licensed pharmacist"))
            print("Created pharmacist role")
        if not db.query(Role).filter(Role.name == "admin").first():
            db.add(Role(name="admin", description="System administrator"))
            print("Created admin role")
        db.commit()
        
        if not db.query(User).filter(User.email == "customer@demo.com").first():
            customer = User(
                email="customer@demo.com",
                hashed_password=get_password_hash("password123"),
                full_name="Demo Customer"
            )
            db.add(customer)
            db.flush()
            customer.roles.append(db.query(Role).filter(Role.name == "customer").first())
            print("Created demo customer")
        
        pharmacist_user = db.query(User).filter(User.email == "pharmacist@demo.com").first()
        if not pharmacist_user:
            pharmacist_user = User(
                email="pharmacist@demo.com",
                hashed_password=get_password_hash("password123"),
                full_name="Demo Pharmacist"
            )
            db.add(pharmacist_user)
            db.flush()
            pharmacist_user.roles.append(db.query(Role).filter(Role.name == "pharmacist").first())
            print("Created demo pharmacist")

        admin_user = db.query(User).filter(User.email == "admin@demo.com").first()
        if not admin_user:
            admin_user = User(
                email="admin@demo.com",
                hashed_password=get_password_hash("password123"),
                full_name="Demo Admin"
            )
            db.add(admin_user)
            db.flush()
            admin_user.roles.append(db.query(Role).filter(Role.name == "admin").first())
            print("Created demo admin")
        db.commit()
        for user_email, role_name in [("customer@demo.com", "customer"), ("pharmacist@demo.com", "pharmacist"), ("admin@demo.com", "admin")]:
            user = db.query(User).filter(User.email == user_email).first()
            role = db.query(Role).filter(Role.name == role_name).first()
            if user and role and role not in user.roles:
                user.roles.append(role)
        db.commit()
        
        if db.query(Category).count() == 0:
            cat1 = Category(name="Pain Relief", description="Pain relief medications")
            cat2 = Category(name="Antibiotics", description="Prescription antibiotics")
            cat3 = Category(name="Vitamins", description="Dietary supplements")
            db.add(cat1)
            db.add(cat2)
            db.add(cat3)
            db.commit()
            print("Created demo categories")
        
        if db.query(Product).count() == 0:
            cat1 = db.query(Category).filter(Category.name == "Pain Relief").first()
            cat2 = db.query(Category).filter(Category.name == "Antibiotics").first()
            cat3 = db.query(Category).filter(Category.name == "Vitamins").first()
            
            products_data = [
                {"name": "Paracetamol 500mg", "price": 12.99, "is_prescription_required": False, "category_id": cat1.id},
                {"name": "Amoxicillin 500mg", "price": 24.99, "is_prescription_required": True, "category_id": cat2.id},
                {"name": "Vitamin C 1000mg", "price": 18.50, "is_prescription_required": False, "category_id": cat3.id},
            ]
            for p in products_data:
                product = Product(name=p["name"], price=p["price"], is_prescription_required=p["is_prescription_required"], category_id=p["category_id"], is_active=True)
                db.add(product)
            db.commit()
            
            for product in db.query(Product).all():
                inventory = Inventory(product_id=product.id, quantity_on_hand=100, reserved_quantity=0)
                db.add(inventory)
            db.commit()
            print("Created demo products")
        
        for section, content in HOME_CONTENT.items():
            row = db.query(SiteContent).filter(SiteContent.page == "home", SiteContent.section == section).first()
            if row:
                row.content = content
                row.is_active = True
            else:
                sort_order = list(HOME_CONTENT.keys()).index(section) + 1
                db.add(SiteContent(page="home", section=section, content=content, is_active=True, sort_order=sort_order))
        db.commit()
        print("Updated dynamic PharmForYou home page content")
            
    finally:
        db.close()

if __name__ == "__main__":
    init_db()
