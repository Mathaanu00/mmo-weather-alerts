
import os

from fastapi import FastAPI, Request, HTTPException, Header
from aiogram import Bot
from aiogram.types import Update

from bot import dp
from weather import get_weather_alerts

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")

bot = Bot(token=TOKEN) if TOKEN else None

app = FastAPI(
    title="Maldives Meteorological Organization",
    version="1.0.0"
)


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


@app.get("/")
async def home():
    return {
        "project": "MMO",
        "name": "Maldives Meteorological Organization",
        "status": "running"
    }


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/about")
async def about():
    return {
        "telegram_channel": "https://t.me/maldivesweatheragent",
        "telegram_bot": "@MaldivesWeatherAgentbot",
        "purpose": "Weather alert information from MMS"
    }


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
            detail=f"Could not retrieve MMS alerts: {type(error).__name__}"
        )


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
