import os
import asyncio
import logging
from fastapi import FastAPI, Request, HTTPException, Header
from aiogram import Bot
from aiogram.types import Update
from bot import dp
from weather import get_weather_alerts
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
# Automatic MMS alert monitoring
async def monitor_alerts():
    seen_ids = set()
    initialized = False
    while True:
        try:
            alerts = await get_weather_alerts()
            if not initialized:
                seen_ids = {
                    alert["id"]
                    for alert in alerts
                    if alert["id"]
                }
                initialized = True
                logger.info(
                    "MMO monitoring started. "
                    "Existing alerts recorded: %s",
                    len(seen_ids)
                )
            else:
                new_alerts = [
                    alert
                    for alert in alerts
                    if alert["id"]
                    and alert["id"] not in seen_ids
                ]
                for alert in new_alerts:
                    logger.info(
                        "NEW MMS ALERT DETECTED: %s | %s",
                        alert["title"],
                        alert["link"]
                    )
                for alert in alerts:
                    if alert["id"]:
                        seen_ids.add(alert["id"])
        except Exception:
            logger.exception("MMO alert monitoring error")
        # Check again after 5 minutes
        await asyncio.sleep(300)
# Startup
@app.on_event("startup")
async def startup():
    if not bot:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")
    if not SECRET:
        raise RuntimeError("TELEGRAM_WEBHOOK_SECRET is missing")
    base_url = os.getenv("RENDER_EXTERNAL_URL")
    if not base_url:
        raise RuntimeError("RENDER_EXTERNAL_URL is missing")
    await bot.set_webhook(
        url=f"{base_url}/telegram/webhook",
        secret_token=SECRET
    )
    # Start automatic weather monitoring
    asyncio.create_task(monitor_alerts())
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
    return {"status": "healthy"}
# About MMO
@app.get("/about")
async def about():
    return {
        "telegram_channel": "https://t.me/maldivesweatheragent",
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
    if not SECRET or x_telegram_bot_api_secret_token != SECRET:
        raise HTTPException(status_code=403)
    if not bot:
        raise HTTPException(status_code=503)
    data = await request.json()
    update = Update.model_validate(
        data,
        context={"bot": bot}
    )
    await dp.feed_update(bot, update)
    return {"ok": True}
