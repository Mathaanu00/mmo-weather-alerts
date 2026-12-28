
import feedparser
import httpx
import html
import re

MMS_ALERT_FEED = "https://cap.meteorology.gov.mv/rss/alerts/"


def clean_text(value):
    """Clean and normalize text received from the MMS RSS feed."""

    if not value:
        return ""

    value = html.unescape(str(value))

    # Fix common UTF-8 text decoded with the wrong character encoding.
    replacements = {
        "â€œ": "“",
        "â€": "”",
        "â€˜": "‘",
        "â€™": "’",
        "â€“": "–",
        "â€”": "—",
        "Â ": " ",
        "Â": "",
    }

    for wrong, correct in replacements.items():
        value = value.replace(wrong, correct)

    # Remove unwanted repeated whitespace.
    value = re.sub(r"\s+", " ", value).strip()

    return value


async def get_weather_alerts():
    """Retrieve weather alerts published by Maldives Meteorological Service."""

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(MMS_ALERT_FEED)
        response.raise_for_status()

    # Let feedparser detect the RSS feed's declared encoding.
    feed = feedparser.parse(response.content)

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
