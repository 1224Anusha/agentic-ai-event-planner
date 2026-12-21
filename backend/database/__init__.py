"""Database initialization helpers and safe SQLite column migration utilities."""

from sqlalchemy import inspect, text
from backend.extensions import db


_COLUMN_MIGRATIONS = {
    "events": {
        "order_status": "VARCHAR(40) DEFAULT 'Unpaid'",
    },
    "users": {
        "supabase_user_id": "VARCHAR(120) DEFAULT ''",
        "email_verified": "BOOLEAN DEFAULT 0",
        "phone_verified": "BOOLEAN DEFAULT 0",
        "is_verified": "BOOLEAN DEFAULT 0",
        "verification_method": "VARCHAR(30) DEFAULT 'dual'",
        "account_status": "VARCHAR(50) DEFAULT 'Pending Verification'",
        "pending_email": "VARCHAR(180) DEFAULT ''",
        "pending_phone": "VARCHAR(30) DEFAULT ''",
        "last_verified_at": "DATETIME",
    },
    "event_requirements": {
        "preferred_city": "VARCHAR(160) DEFAULT ''",
        "venue_preferences": "TEXT DEFAULT ''",
        "staff_requirements": "TEXT DEFAULT ''",
        "special_instructions": "TEXT DEFAULT ''",
    },
    "payments": {
        "total_estimated_budget": "FLOAT DEFAULT 0.0",
        "advance_percentage": "FLOAT DEFAULT 100.0",
        "remaining_amount": "FLOAT DEFAULT 0.0",
        "gateway_mode": "VARCHAR(30) DEFAULT 'simulation'",
        "gateway_order_id": "VARCHAR(120) DEFAULT ''",
        "gateway_payment_id": "VARCHAR(120) DEFAULT ''",
        "verified_at": "DATETIME",
        "upi_transaction_id": "VARCHAR(120) DEFAULT ''",
        "screenshot_path": "VARCHAR(500) DEFAULT ''",
        "rejection_reason": "TEXT DEFAULT ''",
        "verified_by_user_id": "INTEGER",
        "domain_key": "VARCHAR(60) DEFAULT 'full'",
        "domain_label": "VARCHAR(120) DEFAULT 'Full Event Payment'",
    },
}


def init_db(app) -> None:
    """Create all SQLAlchemy tables and apply safe additive column migrations."""
    with app.app_context():
        import backend.models  # noqa: F401
        db.create_all()

        inspector = inspect(db.engine)
        existing_tables = set(inspector.get_table_names())
        for table_name, cols in _COLUMN_MIGRATIONS.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
            for col_name, col_ddl in cols.items():
                if col_name not in existing_cols:
                    db.session.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}")
                    )
        db.session.commit()
