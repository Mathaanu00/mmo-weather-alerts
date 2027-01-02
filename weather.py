
import feedparser
import httpx
import html
import logging
import re

MMS_ALERT_FEED = "https://cap.meteorology.gov.mv/rss/alerts/"

# Official national weather website
NATIONAL_WEATHER_URL = "https://website.app.meteorology.gov.mv/"

logger = logging.getLogger(__name__)


def clean_text(value):
    if not value:
        return ""

    return html.unescape(str(value)).strip()


async def get_weather_alerts():
    """Retrieve official weather alerts from the RSS feed."""

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(MMS_ALERT_FEED)
        response.raise_for_status()

    raw_bytes = response.content

    logger.info(
        "MMO DIAGNOSTIC: Content-Type: %s",
        response.headers.get("content-type")
    )

    logger.info(
        "MMO DIAGNOSTIC: XML header: %r",
        raw_bytes[:200]
    )

    position = raw_bytes.find(b"KAANI")

    if position >= 0:
        sample = raw_bytes[
            max(0, position - 100):position + 200
        ]

        logger.info(
            "MMO DIAGNOSTIC: Original bytes: %r",
            sample
        )

        try:
            logger.info(
                "MMO DIAGNOSTIC: Original UTF-8 text: %r",
                sample.decode("utf-8")
            )
        except UnicodeDecodeError:
            logger.info(
                "MMO DIAGNOSTIC: Sample is not valid UTF-8."
            )

    else:
        logger.info(
            "MMO DIAGNOSTIC: KAANI not found in original bytes."
        )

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
            "id": entry.get(
                "id",
                entry.get("link", "")
            )
        })

    return alerts


async def get_national_weather_source_diagnostic():
    """
    Inspect the official national weather website.

    This is a diagnostic only. It does not publish messages
    or invent forecast information.
    """

    headers = {
        "User-Agent": (
            "Mozilla/5.0 "
            "(compatible; MMOWeatherBot/1.0)"
        )
    }

    async with httpx.AsyncClient(
        timeout=30,
        follow_redirects=True,
        headers=headers
    ) as client:

        response = await client.get(
            NATIONAL_WEATHER_URL
        )

        response.raise_for_status()

    page = response.text

    # Remove HTML tags for a basic text inspection.
    visible_text = re.sub(
        r"<[^>]+>",
        " ",
        page
    )

    visible_text = html.unescape(visible_text)

    visible_text = re.sub(
        r"\s+",
        " ",
        visible_text
    ).strip()

    # Search both the HTML and extracted text.
    searchable = (
        page + " " + visible_text
    ).lower()

    keywords = {
        "general_forecast": "general forecast" in searchable,
        "weather": "weather" in searchable,
        "wind": "wind" in searchable,
        "sea": "sea" in searchable,
        "advisory": "advisory" in searchable,
        "nakaiy": "nakaiy" in searchable,
        "furahalha": "furahalha" in searchable
    }

    def extract_context(term, radius=350):
        match = re.search(
            re.escape(term),
            visible_text,
            re.IGNORECASE
        )

        if not match:
            return None

        start = max(0, match.start() - radius)
        end = min(
            len(visible_text),
            match.end() + radius
        )

        return visible_text[start:end]

    diagnostic = {
        "source": NATIONAL_WEATHER_URL,
        "http_status": response.status_code,
        "final_url": str(response.url),
        "content_type": response.headers.get(
            "content-type"
        ),
        "page_size_bytes": len(response.content),
        "keywords_found": keywords,
        "general_forecast_preview": extract_context(
            "General Forecast"
        ),
        "nakaiy_preview": extract_context(
            "Nakaiy"
        ),
        "note": (
            "Source inspection only. "
            "No Telegram messages were sent."
        )
    }

    logger.info(
        "MMO NATIONAL WEATHER SOURCE TEST: %s",
        diagnostic
    )

    return diagnostic
