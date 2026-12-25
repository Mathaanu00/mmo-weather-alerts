
import os
from fastapi import FastAPI, Request, HTTPException
from aiogram import Bot
from aiogram.types import Update
from bot import dp

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")

bot = Bot(token=TOKEN) if TOKEN else None

app = FastAPI(
    title="Maldives Meteorological Organization",
    version="1.0.0"
)

@app.on_event("startup")
async def startup():
    if bot and SECRET:
        base_url = os.getenv("RENDER_EXTERNAL_URL")
        if base_url:
            await bot.set_webhook(
                url=f"{base_url}/telegram/webhook/{SECRET}"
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

@app.post("/telegram/webhook/{secret}")
async def telegram_webhook(secret: str, request: Request):
    if not SECRET or secret != SECRET:
        raise HTTPException(status_code=403)

    if not bot:
        raise HTTPException(status_code=503)

    data = await request.json()
    update = Update.model_validate(data, context={"bot": bot})
    await dp.feed_update(bot, update)

    return {"ok": True}
