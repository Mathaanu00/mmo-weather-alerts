
import feedparser
import httpx
import html
import logging

MMS_ALERT_FEED = "https://cap.meteorology.gov.mv/rss/alerts/"

logger = logging.getLogger(__name__)


def clean_text(value):
    if not value:
        return ""

    return html.unescape(str(value)).strip()


async def get_weather_alerts():
    """Retrieve and diagnose MMS RSS weather alert encoding."""

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(MMS_ALERT_FEED)
        response.raise_for_status()

    raw_bytes = response.content

    # Diagnostic 1: Inspect the original server response.
    logger.info("MMO DIAGNOSTIC: Content-Type: %s",
                response.headers.get("content-type"))

    logger.info("MMO DIAGNOSTIC: XML header: %r",
                raw_bytes[:200])

    # Diagnostic 2: Inspect the original bytes near KAANI.
    position = raw_bytes.find(b"KAANI")

    if position >= 0:
        sample = raw_bytes[max(0, position - 100):position + 200]
        logger.info("MMO DIAGNOSTIC: Original bytes: %r", sample)

        try:
            logger.info(
                "MMO DIAGNOSTIC: Original UTF-8 text: %r",
                sample.decode("utf-8")
            )
        except UnicodeDecodeError:
            logger.info("MMO DIAGNOSTIC: Sample is not valid UTF-8.")

    else:
        logger.info("MMO DIAGNOSTIC: KAANI not found in original bytes.")

    # Diagnostic 3: Inspect Feedparser output.
    feed = feedparser.parse(raw_bytes)

    for entry in feed.entries:
        summary = entry.get("summary", "")

        if "KAANI" in summary.upper():
            logger.info(
                "MMO DIAGNOSTIC: Feedparser summary: %r",
                summary
            )
            break

    alerts = []

    for entry in feed.entries:
        alerts.append({
            "title": clean_text(
                entry.get("title", "MMS Weather Alert")
            ),
            "summary": clean_text(
                entry.get("summary", "")
            ),
            "link": entry.get("link", ""),
            "published": entry.get("published", ""),
            "id": entry.get("id", entry.get("link", ""))
        })

    return alerts
