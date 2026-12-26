import os

from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
)

from sqlalchemy.orm import DeclarativeBase

from sqlalchemy import (
    Column,
    String,
    Text,
    DateTime,
    Integer,
    ForeignKey,
    text,
)

from sqlalchemy.sql import func


# ==================================
# DATABASE CONNECTION
# ==================================

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing")


# Render PostgreSQL connection
if DATABASE_URL.startswith("postgres://"):

    DATABASE_URL = DATABASE_URL.replace(
        "postgres://",
        "postgresql+asyncpg://",
        1
    )

elif DATABASE_URL.startswith("postgresql://"):

    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://",
        "postgresql+asyncpg://",
        1
    )


engine = create_async_engine(
    DATABASE_URL,
    pool_pre_ping=True
)


SessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False
)


# ==================================
# DATABASE BASE
# ==================================

class Base(DeclarativeBase):
    pass


# ==================================
# WEATHER ALERTS
# ==================================

class WeatherAlert(Base):

    __tablename__ = "weather_alerts"

    id = Column(
        String(500),
        primary_key=True
    )

    title = Column(
        String(500),
        nullable=False
    )

    summary = Column(
        Text,
        nullable=True
    )

    link = Column(
        Text,
        nullable=True
    )

    published = Column(
        String(100),
        nullable=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )


# ==================================
# TELEGRAM DELIVERY TRACKING
# ==================================

class AlertDelivery(Base):

    __tablename__ = "alert_deliveries"

    alert_id = Column(
        String(500),
        ForeignKey("weather_alerts.id"),
        primary_key=True
    )

    status = Column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending"
    )

    attempts = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0"
    )

    last_error = Column(
        Text,
        nullable=True
    )

    telegram_message_id = Column(
        Integer,
        nullable=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    sent_at = Column(
        DateTime(timezone=True),
        nullable=True
    )

    last_attempt_at = Column(
        DateTime(timezone=True),
        nullable=True
    )


# ==================================
# DATABASE INITIALIZATION
# ==================================

async def initialize_database():

    async with engine.begin() as connection:

        # Create tables if they do not exist
        await connection.run_sync(
            Base.metadata.create_all
        )

        # Add Telegram message ID column safely
        await connection.execute(
            text("""
                ALTER TABLE alert_deliveries
                ADD COLUMN IF NOT EXISTS telegram_message_id INTEGER
            """)
        )

        # Add delivery attempt timestamp safely
        await connection.execute(
            text("""
                ALTER TABLE alert_deliveries
                ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMP WITH TIME ZONE
            """)
        )
