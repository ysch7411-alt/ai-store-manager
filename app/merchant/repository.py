"""MerchantRepository — asyncpg-based PostgreSQL access for merchants.

Manages connection pool, auto-creates table on connect, and provides
CRUD operations for the Merchant model.
"""

import logging
from typing import Optional

import asyncpg
import structlog

from app.merchant.models import Merchant

logger = structlog.get_logger(__name__)

# SQL to create the merchants table
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS merchants (
    id              SERIAL PRIMARY KEY,
    name            VARCHAR(255) NOT NULL,
    phone_number    VARCHAR(32) NOT NULL UNIQUE,
    category        VARCHAR(64) DEFAULT '',
    business_hours  TEXT DEFAULT '',
    address         TEXT DEFAULT '',
    parking_info    TEXT DEFAULT '',
    menu_or_services TEXT DEFAULT '',
    booking_rules   TEXT DEFAULT '',
    special_notes   TEXT DEFAULT '',
    greeting_template TEXT DEFAULT '您好，欢迎致电{name}，请问有什么可以帮您？',
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Trigger to auto-update updated_at
DO $$ BEGIN
    CREATE TRIGGER merchants_updated_at
        BEFORE UPDATE ON merchants
        FOR EACH ROW EXECUTE FUNCTION trigger_set_updated_at();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
"""

# Ensure the trigger_set_updated_at function exists
CREATE_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION trigger_set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class MerchantRepository:
    """Async PostgreSQL repository for Merchant entities."""

    def __init__(self, database_url: str, pool_min: int = 2, pool_max: int = 10):
        """Initialize repository.

        Args:
            database_url: PostgreSQL connection string.
            pool_min: Minimum pool size.
            pool_max: Maximum pool size.
        """
        self._database_url = database_url
        self._pool_min = pool_min
        self._pool_max = pool_max
        self._pool: Optional[asyncpg.Pool] = None

    async def connect(self) -> None:
        """Create connection pool and initialize table schema.

        Raises:
            asyncpg.PostgresError: If database connection fails.
        """
        if not self._database_url:
            raise ValueError("DATABASE_URL is not set")

        self._pool = await asyncpg.create_pool(
            self._database_url,
            min_size=self._pool_min,
            max_size=self._pool_max,
        )

        async with self._pool.acquire() as conn:
            await conn.execute(CREATE_FUNCTION_SQL)
            await conn.execute(CREATE_TABLE_SQL)

        logger.info("MerchantRepository connected and schema initialized")

    async def close(self) -> None:
        """Close the connection pool."""
        if self._pool:
            await self._pool.close()
            self._pool = None
            logger.info("MerchantRepository connection pool closed")

    async def get_by_phone(self, phone: str) -> Optional[Merchant]:
        """Look up a merchant by phone number.

        Args:
            phone: Phone number to search (international format preferred, e.g. +8613800138000).

        Returns:
            Merchant if found, None otherwise.
        """
        if not self._pool:
            raise RuntimeError("Repository not connected. Call connect() first.")

        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM merchants WHERE phone_number = $1 AND is_active = TRUE",
                phone,
            )
            if row is None:
                return None
            return Merchant.from_row(dict(row))

    async def get_all_active(self) -> list[Merchant]:
        """Get all active merchants.

        Returns:
            List of active Merchant objects.
        """
        if not self._pool:
            raise RuntimeError("Repository not connected. Call connect() first.")

        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM merchants WHERE is_active = TRUE ORDER BY name"
            )
            return [Merchant.from_row(dict(r)) for r in rows]

    async def create(self, merchant: Merchant) -> Merchant:
        """Create a new merchant record.

        Args:
            merchant: Merchant object to insert (id is auto-generated).

        Returns:
            Created Merchant with id populated.
        """
        if not self._pool:
            raise RuntimeError("Repository not connected. Call connect() first.")

        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO merchants (
                    name, phone_number, category, business_hours, address,
                    parking_info, menu_or_services, booking_rules, special_notes,
                    greeting_template, is_active
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                RETURNING *
                """,
                merchant.name,
                merchant.phone_number,
                merchant.category,
                merchant.business_hours,
                merchant.address,
                merchant.parking_info,
                merchant.menu_or_services,
                merchant.booking_rules,
                merchant.special_notes,
                merchant.greeting_template,
                merchant.is_active,
            )
            return Merchant.from_row(dict(row))

    async def update(self, merchant: Merchant) -> Optional[Merchant]:
        """Update an existing merchant.

        Args:
            merchant: Merchant object with id set.

        Returns:
            Updated Merchant, or None if not found.
        """
        if not self._pool:
            raise RuntimeError("Repository not connected. Call connect() first.")

        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE merchants SET
                    name = $2, phone_number = $3, category = $4,
                    business_hours = $5, address = $6, parking_info = $7,
                    menu_or_services = $8, booking_rules = $9,
                    special_notes = $10, greeting_template = $11, is_active = $12
                WHERE id = $1
                RETURNING *
                """,
                merchant.id,
                merchant.name,
                merchant.phone_number,
                merchant.category,
                merchant.business_hours,
                merchant.address,
                merchant.parking_info,
                merchant.menu_or_services,
                merchant.booking_rules,
                merchant.special_notes,
                merchant.greeting_template,
                merchant.is_active,
            )
            if row is None:
                return None
            return Merchant.from_row(dict(row))

    @property
    def is_connected(self) -> bool:
        """Check if connected to database."""
        return self._pool is not None and not self._pool.is_closing()
