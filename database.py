import os
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import Column, String, Text, DateTime
from sqlalchemy.sql import func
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
class Base(DeclarativeBase):
    pass
class WeatherAlert(Base):
    __tablename__ = "weather_alerts"
    id = Column(String(500), primary_key=True)
    title = Column(String(500), nullable=False)
    summary = Column(Text, nullable=True)
    link = Column(Text, nullable=True)
    published = Column(String(100), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )
async def initialize_database():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
