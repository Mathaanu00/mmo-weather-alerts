
import feedparser
import httpx
import html

MMS_ALERT_FEED = "https://cap.meteorology.gov.mv/rss/alerts/"


def clean_text(value):
    """Clean text received from the MMS RSS feed."""

    if not value:
        return ""

    return html.unescape(str(value)).strip()


async def get_weather_alerts():
    """Retrieve weather alerts published by Maldives Meteorological Service."""

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(MMS_ALERT_FEED)
        response.raise_for_status()

    # Explicitly decode the RSS feed as UTF-8.
    xml_text = response.content.decode("utf-8-sig")

    # Parse the already-decoded text.
    feed = feedparser.parse(xml_text)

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
