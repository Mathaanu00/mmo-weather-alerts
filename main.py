import os
import asyncio
import logging
from fastapi import FastAPI, Request, HTTPException, Header
from aiogram import Bot
from aiogram.types import Update
from sqlalchemy import select
from bot import dp
from weather import get_weather_alerts
from database import (
    engine,
    SessionLocal,
    WeatherAlert,
    initialize_database
)
# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("MMO")
# Environment variables
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")
bot = Bot(token=TOKEN) if TOKEN else None
# FastAPI application
app = FastAPI(
    title="Maldives Meteorological Organization",
    version="1.0.0"
)
# Five-minute MMS alert monitoring
async def monitor_alerts():
    while True:
        try:
            alerts = await get_weather_alerts()
            async with SessionLocal() as session:
                result = await session.execute(
                    select(WeatherAlert.id)
                )
                known_ids = set(result.scalars().all())
                # First run: save existing alerts as history
                first_run = len(known_ids) == 0
                new_alerts = [
                    alert for alert in alerts
                    if alert["id"]
                    and alert["id"] not in known_ids
                ]
                for alert in new_alerts:
                    session.add(
                        WeatherAlert(
                            id=alert["id"],
                            title=alert["title"],
                            summary=alert["summary"],
                            link=alert["link"],
                            published=alert["published"]
                        )
                    )
                await session.commit()
                if first_run:
                    logger.info(
                        "MMO database initialized. "
                        "Existing alerts saved: %s",
                        len(new_alerts)
                    )
                else:
                    for alert in new_alerts:
                        logger.info(
                            "NEW MMS ALERT SAVED: %s | %s",
                            alert["title"],
                            alert["link"]
                        )
                    if not new_alerts:
                        logger.info(
                            "MMS check complete. No new alerts."
                        )
        except Exception:
            logger.exception(
                "MMO alert monitoring error"
            )
        # Wait 5 minutes before checking again
        await asyncio.sleep(300)
# Startup
@app.on_event("startup")
async def startup():
    if not bot:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN is missing"
        )
    if not SECRET:
        raise RuntimeError(
            "TELEGRAM_WEBHOOK_SECRET is missing"
        )
    base_url = os.getenv("RENDER_EXTERNAL_URL")
    if not base_url:
        raise RuntimeError(
            "RENDER_EXTERNAL_URL is missing"
        )
    # Create database tables
    await initialize_database()
    # Configure Telegram webhook
    await bot.set_webhook(
        url=f"{base_url}/telegram/webhook",
        secret_token=SECRET
    )
    # Start monitoring
    app.state.monitor_task = asyncio.create_task(
        monitor_alerts()
    )
    logger.info("MMO application started successfully.")
# Shutdown
@app.on_event("shutdown")
async def shutdown():
    task = getattr(
        app.state,
        "monitor_task",
        None
    )
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    if bot:
        await bot.session.close()
    await engine.dispose()
# Home page
@app.get("/")
async def home():
    return {
        "project": "MMO",
        "name": "Maldives Meteorological Organization",
        "status": "running"
    }
# Health check
@app.get("/health")
async def health():
    return {
        "status": "healthy"
    }
# About MMO
@app.get("/about")
async def about():
    return {
        "telegram_channel": (
            "https://t.me/maldivesweatheragent"
        ),
        "telegram_bot": "@MaldivesWeatherAgentbot",
        "purpose": "Weather alert information from MMS"
    }
# Test MMS weather feed
@app.get("/weather-test")
async def weather_test():
    try:
        alerts = await get_weather_alerts()
        return {
            "source": "Maldives Meteorological Service",
            "alert_count": len(alerts),
            "alerts": alerts
        }
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=(
                "Could not retrieve MMS alerts: "
                f"{type(error).__name__}"
            )
        )
# Telegram webhook
@app.post("/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str = Header(None)
):
    if (
        not SECRET
        or x_telegram_bot_api_secret_token != SECRET
    ):
        raise HTTPException(status_code=403)
    if not bot:
        raise HTTPException(status_code=503)
    data = await request.json()
    update = Update.model_validate(
        data,
        context={"bot": bot}
    )
    await dp.feed_update(bot, update)
    return {
        "ok": True
    }
