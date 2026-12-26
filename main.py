import os
import asyncio
import logging

from fastapi import FastAPI, Request, HTTPException, Header
from aiogram import Bot
from aiogram.types import Update
from sqlalchemy import select, func

from bot import dp
from weather import get_weather_alerts
from database import (
    engine,
    SessionLocal,
    WeatherAlert,
    initialize_database
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("MMO")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")

bot = Bot(token=TOKEN) if TOKEN else None

app = FastAPI(
    title="Maldives Meteorological Organization",
    version="1.1.0"
)


async def monitor_alerts():
    while True:
        try:
            alerts = await get_weather_alerts()

            async with SessionLocal() as session:
                result = await session.execute(
                    select(WeatherAlert.id)
                )
                known_ids = set(result.scalars().all())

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

                logger.info(
                    "MMS check complete. New alerts saved: %s",
                    len(new_alerts)
                )

        except Exception:
            logger.exception("MMO alert monitoring error")

        await asyncio.sleep(300)


@app.on_event("startup")
async def startup():
    if not bot:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")

    if not SECRET:
        raise RuntimeError("TELEGRAM_WEBHOOK_SECRET is missing")

    base_url = os.getenv("RENDER_EXTERNAL_URL")

    if not base_url:
        raise RuntimeError("RENDER_EXTERNAL_URL is missing")

    await initialize_database()

    await bot.set_webhook(
        url=f"{base_url}/telegram/webhook",
        secret_token=SECRET
    )

    app.state.monitor_task = asyncio.create_task(
        monitor_alerts()
    )

    logger.info("MMO application started successfully.")


@app.on_event("shutdown")
async def shutdown():
    task = getattr(app.state, "monitor_task", None)

    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    if bot:
        await bot.session.close()

    await engine.dispose()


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
        logger.exception("MMS feed test failed")
        raise HTTPException(
            status_code=502,
            detail=f"Could not retrieve MMS alerts: {type(error).__name__}"
        )


@app.get("/database-test")
async def database_test():
    try:
        async with SessionLocal() as session:
            result = await session.execute(
                select(func.count()).select_from(WeatherAlert)
            )
            total_alerts = result.scalar_one()

        return {
            "database": "connected",
            "status": "healthy",
            "stored_alerts": total_alerts
        }

    except Exception as error:
        logger.exception("Database test failed")
        raise HTTPException(
            status_code=503,
            detail=f"Database connection failed: {type(error).__name__}"
        )


@app.get("/alert-preview")
async def alert_preview():
    try:
        alerts = await get_weather_alerts()

        async with SessionLocal() as session:
            result = await session.execute(
                select(WeatherAlert.id)
            )
            known_ids = set(result.scalars().all())

        new_alerts = [
            alert for alert in alerts
            if alert["id"]
            and alert["id"] not in known_ids
        ]

        return {
            "mode": "preview_only",
            "publishing_enabled": False,
            "new_alert_count": len(new_alerts),
            "new_alerts": new_alerts
        }

    except Exception:
        logger.exception("Alert preview failed")
        raise HTTPException(
            status_code=502,
            detail="Could not preview MMS alerts"
        )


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

    return {"ok": True}
