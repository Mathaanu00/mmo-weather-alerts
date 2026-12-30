
import os
import asyncio
import logging
import calendar
import json
import secrets

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.responses import Response

from aiogram import Bot
from aiogram.types import Update
from aiogram.exceptions import (
    TelegramRetryAfter,
    TelegramServerError,
    TelegramNetworkError,
)

from sqlalchemy import select, func, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from bot import dp
from weather import get_weather_alerts

from database import (
    engine,
    SessionLocal,
    WeatherAlert,
    AlertDelivery,
    initialize_database
)


# ==================================
# LOGGING
# ==================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("MMO")


# ==================================
# CONFIGURATION
# ==================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")

CHANNEL_ID = "@maldivesweatheragent"
MAX_ATTEMPTS = 5

bot = Bot(token=TOKEN) if TOKEN else None


# ==================================
# FASTAPI APPLICATION
# ==================================

app = FastAPI(
    title="Maldives Meteorological Organization",
    version="2.5.0"
)


# ==================================
# SIX-MONTH HISTORY DATE HELPERS
# ==================================

def get_six_month_cutoff():

    now = datetime.now(timezone.utc)

    month_index = now.year * 12 + now.month - 1 - 6

    year = month_index // 12
    month = month_index % 12 + 1

    day = min(
        now.day,
        calendar.monthrange(year, month)[1]
    )

    cutoff = now.replace(
        year=year,
        month=month,
        day=day
    )

    return now, cutoff


def parse_alert_date(published):

    if not published:
        return None

    try:

        alert_date = parsedate_to_datetime(published)

        if alert_date.tzinfo is None:
            alert_date = alert_date.replace(
                tzinfo=timezone.utc
            )

        return alert_date.astimezone(timezone.utc)

    except (TypeError, ValueError, OverflowError):

        return None


# ==================================
# ALERT MESSAGE FORMAT
# ==================================

def format_alert(alert):

    title = alert.get("title") or "MMS Weather Alert"

    summary = (
        alert.get("summary")
        or "Please check the official MMS alert."
    )

    published = alert.get("published") or "Not provided"

    link = alert.get("link") or "Not available"

    message = (
        "⚠️ MMS WEATHER ALERT\n\n"
        f"{title}\n\n"
        f"{summary[:2500]}\n\n"
        f"Published: {published}\n"
        f"Official MMS alert: {link}\n\n"
        "Source: Maldives Meteorological Service\n"
        "MMO is an independent information channel, "
        "not an official warning authority."
    )

    return message[:4000]


# ==================================
# MMS WEATHER MONITOR
# ==================================

async def monitor_alerts():

    while True:

        try:

            alerts = await get_weather_alerts()

            alert_rows = {
                alert["id"]: {
                    "id": alert["id"],
                    "title": alert["title"],
                    "summary": alert["summary"],
                    "link": alert["link"],
                    "published": alert["published"]
                }
                for alert in alerts
                if alert.get("id")
            }

            async with SessionLocal() as session:

                if alert_rows:

                    statement = (
                        pg_insert(WeatherAlert)
                        .values(list(alert_rows.values()))
                        .on_conflict_do_nothing(
                            index_elements=[WeatherAlert.id]
                        )
                        .returning(WeatherAlert.id)
                    )

                    result = await session.execute(statement)

                    new_ids = result.scalars().all()

                    if new_ids:

                        delivery_rows = [
                            {
                                "alert_id": alert_id,
                                "status": "pending",
                                "attempts": 0
                            }
                            for alert_id in new_ids
                        ]

                        queue_statement = (
                            pg_insert(AlertDelivery)
                            .values(delivery_rows)
                            .on_conflict_do_nothing(
                                index_elements=[
                                    AlertDelivery.alert_id
                                ]
                            )
                        )

                        await session.execute(queue_statement)

                    await session.commit()

                    logger.info(
                        "MMS monitoring complete. New alerts: %s",
                        len(new_ids)
                    )

        except Exception:

            logger.exception("MMS monitoring error")

        await asyncio.sleep(300)


# ==================================
# UPDATE DELIVERY RECORD
# ==================================

async def update_delivery(
    alert_id,
    status,
    error=None,
    message_id=None
):

    async with SessionLocal() as session:

        record = await session.get(
            AlertDelivery,
            alert_id
        )

        if record:

            record.status = status
            record.last_error = error

            if message_id is not None:

                record.telegram_message_id = message_id
                record.sent_at = datetime.now(timezone.utc)

            await session.commit()


# ==================================
# TELEGRAM DELIVERY WORKER
# ==================================

async def deliver_alerts():

    while True:

        try:

            async with SessionLocal() as session:

                result = await session.execute(

                    select(
                        AlertDelivery,
                        WeatherAlert
                    )

                    .join(
                        WeatherAlert,
                        AlertDelivery.alert_id == WeatherAlert.id
                    )

                    .where(
                        AlertDelivery.status == "pending",
                        AlertDelivery.attempts < MAX_ATTEMPTS
                    )

                    .order_by(
                        AlertDelivery.created_at
                    )

                    .with_for_update(
                        of=AlertDelivery,
                        skip_locked=True
                    )

                    .limit(1)
                )

                item = result.first()

                if item is None:

                    alert_id = None

                else:

                    delivery, alert = item

                    delivery.status = "sending"
                    delivery.attempts += 1

                    delivery.last_attempt_at = (
                        datetime.now(timezone.utc)
                    )

                    alert_data = {
                        "title": alert.title,
                        "summary": alert.summary,
                        "published": alert.published,
                        "link": alert.link
                    }

                    alert_id = delivery.alert_id
                    attempts = delivery.attempts

                    await session.commit()

            if alert_id is None:

                await asyncio.sleep(5)
                continue

            try:

                sent = await bot.send_message(
                    chat_id=CHANNEL_ID,
                    text=format_alert(alert_data),
                    disable_web_page_preview=True
                )

            except TelegramRetryAfter as error:

                delay = min(
                    max(int(error.retry_after) + 1, 1),
                    3600
                )

                if attempts < MAX_ATTEMPTS:

                    await update_delivery(
                        alert_id,
                        "pending",
                        f"Telegram rate limit. Retry after {delay} seconds."
                    )

                    logger.warning(
                        "Telegram rate limit. Retrying %s after %s seconds.",
                        alert_id,
                        delay
                    )

                    await asyncio.sleep(delay)

                else:

                    await update_delivery(
                        alert_id,
                        "failed",
                        "Maximum delivery attempts reached after rate limits."
                    )

                continue

            except TelegramServerError as error:

                if attempts < MAX_ATTEMPTS:

                    delay = min(2 ** attempts, 300)

                    await update_delivery(
                        alert_id,
                        "pending",
                        f"Temporary Telegram server error: {str(error)[:700]}"
                    )

                    logger.warning(
                        "Telegram server error. Retrying %s after %s seconds.",
                        alert_id,
                        delay
                    )

                    await asyncio.sleep(delay)

                else:

                    await update_delivery(
                        alert_id,
                        "failed",
                        f"Maximum attempts reached: {str(error)[:700]}"
                    )

                continue

            except TelegramNetworkError as error:

                await update_delivery(
                    alert_id,
                    "uncertain",
                    (
                        "Telegram network error. Delivery outcome "
                        "could not be confirmed. Manual review required. "
                        f"{str(error)[:600]}"
                    )
                )

                logger.exception(
                    "Telegram delivery outcome uncertain: %s",
                    alert_id
                )

                continue

            except Exception as error:

                await update_delivery(
                    alert_id,
                    "failed",
                    f"{type(error).__name__}: {str(error)[:700]}"
                )

                logger.exception(
                    "Telegram delivery failed: %s",
                    alert_id
                )

                continue

            await update_delivery(
                alert_id,
                "sent",
                error=None,
                message_id=sent.message_id
            )

            logger.info(
                "Telegram alert published successfully. "
                "Alert: %s | Message ID: %s",
                alert_id,
                sent.message_id
            )

        except Exception:

            logger.exception("Delivery worker error")
            await asyncio.sleep(5)


# ==================================
# STARTUP
# ==================================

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

    # Interrupted deliveries require manual review.
    # Never automatically resend uncertain deliveries.

    async with SessionLocal() as session:

        await session.execute(

            update(AlertDelivery)

            .where(
                AlertDelivery.status == "sending"
            )

            .values(
                status="uncertain",
                last_error=(
                    "Server restarted while delivery was in progress. "
                    "Telegram delivery outcome requires manual review."
                )
            )
        )

        await session.commit()

    await bot.set_webhook(
        url=f"{base_url}/telegram/webhook",
        secret_token=SECRET
    )

    app.state.monitor_task = asyncio.create_task(
        monitor_alerts()
    )

    app.state.delivery_task = asyncio.create_task(
        deliver_alerts()
    )

    logger.info(
        "MMO started. Telegram publishing enabled."
    )


# ==================================
# SHUTDOWN
# ==================================

@app.on_event("shutdown")
async def shutdown():

    for task_name in (
        "monitor_task",
        "delivery_task"
    ):

        task = getattr(
            app.state,
            task_name,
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


# ==================================
# HOME
# ==================================

@app.get("/")
async def home():

    return {
        "project": "MMO",
        "name": "Maldives Meteorological Organization",
        "status": "running"
    }


# ==================================
# HEALTH CHECK
# ==================================

@app.get("/health")
async def health():

    return {
        "status": "healthy"
    }


# ==================================
# ABOUT
# ==================================

@app.get("/about")
async def about():

    return {
        "telegram_channel": "https://t.me/maldivesweatheragent",
        "telegram_bot": "@MaldivesWeatherAgentbot",
        "purpose": "Weather alert information from MMS"
    }


# ==================================
# WEATHER FEED TEST
# ENCODING DIAGNOSTICS
# ==================================

@app.get("/weather-test")
async def weather_test():

    try:

        alerts = await get_weather_alerts()

        for alert in alerts:

            summary = alert.get("summary", "")

            if "KAANI" in summary.upper():

                logger.info(
                    "MMO ROUTE DIAGNOSTIC - Python summary: %r",
                    summary
                )

                break

        result = {
            "source": "Maldives Meteorological Service",
            "alert_count": len(alerts),
            "alerts": alerts
        }

        json_content = json.dumps(
            result,
            ensure_ascii=True,
            allow_nan=False
        )

        return Response(
            content=json_content,
            media_type="application/json"
        )

    except Exception as error:

        logger.exception("Weather test failed")

        raise HTTPException(
            status_code=502,
            detail=f"Weather feed error: {type(error).__name__}"
        )


# ==================================
# PROTECTED DATABASE BACKUP
# ==================================

@app.post("/database-backup")
async def database_backup(
    x_mmo_backup_secret: str = Header(None)
):

    # Authorization uses the existing Render secret.
    # Never write the secret into logs or the backup.

    if (
        not SECRET
        or not x_mmo_backup_secret
        or not secrets.compare_digest(
            x_mmo_backup_secret,
            SECRET
        )
    ):

        raise HTTPException(
            status_code=403,
            detail="Invalid backup authorization"
        )

    try:

        async with SessionLocal() as session:

            alert_result = await session.execute(
                select(WeatherAlert).order_by(
                    WeatherAlert.created_at,
                    WeatherAlert.id
                )
            )

            delivery_result = await session.execute(
                select(AlertDelivery).order_by(
                    AlertDelivery.created_at,
                    AlertDelivery.alert_id
                )
            )

            weather_alerts = alert_result.scalars().all()
            alert_deliveries = delivery_result.scalars().all()

        backup_data = {
            "project": "MMO",
            "backup_format_version": 1,
            "exported_at_utc": datetime.now(
                timezone.utc
            ).isoformat(),
            "weather_alert_count": len(weather_alerts),
            "alert_delivery_count": len(alert_deliveries),

            "weather_alerts": [
                {
                    "id": record.id,
                    "title": record.title,
                    "summary": record.summary,
                    "link": record.link,
                    "published": record.published,
                    "created_at": (
                        record.created_at.isoformat()
                        if record.created_at
                        else None
                    )
                }
                for record in weather_alerts
            ],

            "alert_deliveries": [
                {
                    "alert_id": record.alert_id,
                    "status": record.status,
                    "attempts": record.attempts,
                    "last_error": record.last_error,
                    "telegram_message_id": record.telegram_message_id,
                    "created_at": (
                        record.created_at.isoformat()
                        if record.created_at
                        else None
                    ),
                    "sent_at": (
                        record.sent_at.isoformat()
                        if record.sent_at
                        else None
                    ),
                    "last_attempt_at": (
                        record.last_attempt_at.isoformat()
                        if record.last_attempt_at
                        else None
                    )
                }
                for record in alert_deliveries
            ]
        }

        backup_json = json.dumps(
            backup_data,
            ensure_ascii=False,
            indent=2,
            allow_nan=False
        )

        logger.info(
            "MMO database backup exported. "
            "Weather alerts: %s | Delivery records: %s",
            len(weather_alerts),
            len(alert_deliveries)
        )

        return Response(
            content=backup_json,
            media_type="application/json",
            headers={
                "Content-Disposition": (
                    'attachment; filename="mmo-database-backup.json"'
                )
            }
        )

    except Exception:

        logger.exception("MMO database backup failed")

        raise HTTPException(
            status_code=500,
            detail="Database backup failed"
        )


# ==================================
# PROTECTED DATABASE ENCODING REPAIR
# ==================================

@app.post("/repair-encoding")
async def repair_encoding(
    x_mmo_repair_secret: str = Header(None)
):

    if not SECRET or x_mmo_repair_secret != SECRET:

        raise HTTPException(
            status_code=403,
            detail="Invalid repair authorization"
        )

    try:

        alerts = await get_weather_alerts()

        if not alerts:

            raise HTTPException(
                status_code=502,
                detail="MMS returned no alerts. No database changes made."
            )

        source_alerts = {
            alert["id"]: alert
            for alert in alerts
            if alert.get("id")
        }

        if not source_alerts:

            raise HTTPException(
                status_code=502,
                detail="No valid alert IDs found. No database changes made."
            )

        updated_count = 0
        unchanged_count = 0
        missing_count = 0

        async with SessionLocal() as session:

            result = await session.execute(

                select(WeatherAlert)

                .where(
                    WeatherAlert.id.in_(
                        list(source_alerts.keys())
                    )
                )
            )

            stored_alerts = result.scalars().all()

            for stored in stored_alerts:

                official = source_alerts.get(stored.id)

                if official is None:
                    continue

                correct_title = (
                    official.get("title")
                    or stored.title
                )

                correct_summary = (
                    official.get("summary")
                    or stored.summary
                )

                if (
                    stored.title != correct_title
                    or stored.summary != correct_summary
                ):

                    stored.title = correct_title
                    stored.summary = correct_summary

                    updated_count += 1

                else:

                    unchanged_count += 1

            missing_count = (
                len(source_alerts) - len(stored_alerts)
            )

            await session.commit()

        logger.info(
            "MMO ENCODING REPAIR COMPLETE: "
            "Updated=%s, Unchanged=%s, Missing=%s",
            updated_count,
            unchanged_count,
            missing_count
        )

        return {
            "status": "completed",
            "operation": "database_text_encoding_repair",
            "source": "Maldives Meteorological Service",
            "updated_records": updated_count,
            "unchanged_records": unchanged_count,
            "not_found_in_database": missing_count,
            "telegram_messages_sent": 0,
            "alert_ids_preserved": True,
            "delivery_records_changed": False
        }

    except HTTPException:
        raise

    except Exception:

        logger.exception("MMO encoding repair failed")

        raise HTTPException(
            status_code=500,
            detail="Database encoding repair failed"
        )


# ==================================
# DATABASE TEST
# ==================================

@app.get("/database-test")
async def database_test():

    try:

        async with SessionLocal() as session:

            result = await session.execute(
                select(func.count()).select_from(WeatherAlert)
            )

            total = result.scalar_one()

        return {
            "database": "connected",
            "status": "healthy",
            "stored_alerts": total
        }

    except Exception:

        logger.exception("Database test failed")

        raise HTTPException(
            status_code=503,
            detail="Database connection failed"
        )


# ==================================
# ALERT PREVIEW
# ==================================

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
            alert
            for alert in alerts
            if alert.get("id")
            and alert["id"] not in known_ids
        ]

        return {
            "mode": "preview_only",
            "new_alert_count": len(new_alerts),
            "new_alerts": new_alerts
        }

    except Exception:

        logger.exception("Alert preview failed")

        raise HTTPException(
            status_code=502,
            detail="Could not preview MMS alerts"
        )


# ==================================
# DELIVERY STATUS
# ==================================

@app.get("/delivery-test")
async def delivery_test():

    try:

        async with SessionLocal() as session:

            result = await session.execute(
                select(
                    AlertDelivery.status,
                    func.count()
                ).group_by(
                    AlertDelivery.status
                )
            )

            counts = {
                status: count
                for status, count in result.all()
            }

        return {
            "delivery_tracking": "connected",
            "pending": counts.get("pending", 0),
            "sending": counts.get("sending", 0),
            "sent": counts.get("sent", 0),
            "failed": counts.get("failed", 0),
            "uncertain": counts.get("uncertain", 0),
            "publishing_enabled": True
        }

    except Exception:

        logger.exception("Delivery tracking failed")

        raise HTTPException(
            status_code=503,
            detail="Delivery tracking database error"
        )


# ==================================
# TELEGRAM TEST
# ==================================

@app.post("/telegram-test")
async def telegram_test(
    x_mmo_test_secret: str = Header(None)
):

    if not SECRET or x_mmo_test_secret != SECRET:
        raise HTTPException(status_code=403)

    if not bot:
        raise HTTPException(status_code=503)

    try:

        sent = await bot.send_message(

            chat_id=CHANNEL_ID,

            text=(
                "🧪 MMO SYSTEM TEST\n\n"
                "This is a test message.\n\n"
                "NOT AN OFFICIAL WEATHER WARNING.\n\n"
                "Telegram channel delivery is working.\n\n"
                "Source: MMO – Maldives Meteorological Organization"
            )
        )

        return {
            "status": "test_message_sent",
            "message_id": sent.message_id,
            "channel": CHANNEL_ID
        }

    except Exception as error:

        logger.exception("Telegram test failed")

        raise HTTPException(
            status_code=502,
            detail=f"Telegram test failed: {type(error).__name__}"
        )


# ==================================
# TELEGRAM WEBHOOK
# ==================================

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

    update_data = Update.model_validate(
        data,
        context={"bot": bot}
    )

    await dp.feed_update(
        bot,
        update_data
    )

    return {
        "ok": True
    }


# ==================================
# PUBLIC WEATHER ALERT HISTORY
# SIX-MONTH FILTER
# ==================================

@app.get("/alerts")
async def public_alert_history(
    limit: int = 20,
    offset: int = 0
):

    if limit < 1 or limit > 100:

        raise HTTPException(
            status_code=400,
            detail="Limit must be between 1 and 100"
        )

    if offset < 0:

        raise HTTPException(
            status_code=400,
            detail="Offset cannot be negative"
        )

    try:

        now, cutoff = get_six_month_cutoff()

        async with SessionLocal() as session:

            result = await session.execute(
                select(WeatherAlert)
            )

            all_alerts = result.scalars().all()

        recent_alerts = []

        for alert in all_alerts:

            published_date = parse_alert_date(
                alert.published
            )

            if published_date is None:
                continue

            if cutoff <= published_date <= now:

                recent_alerts.append(
                    (published_date, alert)
                )

        recent_alerts.sort(
            key=lambda item: item[0],
            reverse=True
        )

        total = len(recent_alerts)

        page = recent_alerts[
            offset:offset + limit
        ]

        return {
            "project": "MMO",
            "source": "Maldives Meteorological Service",
            "history_period": "Last six months",
            "total_alerts": total,
            "limit": limit,
            "offset": offset,
            "alerts": [
                {
                    "id": alert.id,
                    "title": alert.title,
                    "summary": alert.summary,
                    "official_link": alert.link,
                    "published": alert.published,
                    "stored_at": (
                        alert.created_at.isoformat()
                        if alert.created_at
                        else None
                    )
                }
                for published_date, alert in page
            ]
        }

    except Exception:

        logger.exception(
            "Public alert history failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve weather alert history"
        )


# ==================================
# SINGLE PUBLIC WEATHER ALERT
# ==================================

@app.get("/alerts/{alert_id}")
async def public_alert_detail(
    alert_id: str
):

    try:

        async with SessionLocal() as session:

            result = await session.execute(

                select(WeatherAlert)

                .where(
                    WeatherAlert.id == alert_id
                )
            )

            alert = result.scalar_one_or_none()

        if alert is None:

            raise HTTPException(
                status_code=404,
                detail="Weather alert not found"
            )

        return {
            "project": "MMO",
            "source": "Maldives Meteorological Service",
            "alert": {
                "id": alert.id,
                "title": alert.title,
                "summary": alert.summary,
                "official_link": alert.link,
                "published": alert.published,
                "stored_at": (
                    alert.created_at.isoformat()
                    if alert.created_at
                    else None
                )
            }
        }

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Public alert detail failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve weather alert"
        )
