
import feedparser
import httpx

MMS_ALERT_FEED = "https://cap.meteorology.gov.mv/rss/alerts/"


async def get_weather_alerts():
    """Retrieve weather alerts published by Maldives Meteorological Service."""

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(MMS_ALERT_FEED)
        response.raise_for_status()

    feed = feedparser.parse(response.text)

    alerts = []

    for entry in feed.entries:
        alerts.append({
            "title": entry.get("title", "MMS Weather Alert"),
            "summary": entry.get("summary", ""),
            "link": entry.get("link", ""),
            "published": entry.get("published", ""),
            "id": entry.get("id", entry.get("link", ""))
        })

    return alerts
