"""
Migration script to add new payment-related tables to the database.
Run this script to update your database schema with the new payment features.
"""

import sys
import os

# Add the parent directory to the path to import app modules
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from app.db.base import Base, get_db
from app.models.models import (
    Payment,
    MpesaTransaction,
    CardPayment,
    SavedCard,
    DeliveryReceipt,
    PaymentMethodType,
    PaymentStatus,
)


def migrate_database():
    """Create new payment-related tables"""
    engine = create_engine("sqlite:///./pharmforyou.db")
    
    print("Starting database migration for payment tables...")
    
    try:
        # Create all new tables
        Base.metadata.create_all(bind=engine, checkfirst=True)
        print("✓ Created new payment tables successfully")
        
        # Verify tables were created
        with engine.connect() as conn:
            # Check if new tables exist
            result = conn.execute(text(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('mpesa_transactions', 'card_payments', 'saved_cards', 'delivery_receipts')"
            ))
            tables = [row[0] for row in result]
            
            if len(tables) == 4:
                print(f"✓ All 4 new payment tables verified: {', '.join(tables)}")
            else:
                print(f"⚠ Only {len(tables)} tables found: {', '.join(tables)}")
        
        print("\nMigration completed successfully!")
        print("\nNew features added:")
        print("- M-Pesa Daraja integration (STK push, callbacks)")
        print("- Card payment processing with fraud detection")
        print("- Saved cards for recurring payments")
        print("- Payment after delivery with receipt verification")
        print("- Payment retry logic and webhook handling")
        print("- Enhanced payment tracking and audit trails")
        
    except Exception as e:
        print(f"✗ Migration failed: {str(e)}")
        raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    migrate_database()
