"""Motor client + database handle.

Single instance re-used across the app. Import `db` and `client` directly.
"""
from motor.motor_asyncio import AsyncIOMotorClient

from .config import MONGO_URL, DB_NAME

client = AsyncIOMotorClient(MONGO_URL)
db = client[DB_NAME]
