
import os
from fastapi import FastAPI

app = FastAPI(
    title="Maldives Meteorological Organization",
    description="MMO weather alert platform",
    version="1.0.0"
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
        "purpose": "Official weather alert information from Maldives Meteorological Service"
    }
