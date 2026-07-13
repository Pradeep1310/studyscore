"""PyMongo Async client + database handle.

Single instance re-used across the app. Import `db` and `client` directly. Uses PyMongo's native async API (pymongo.AsyncMongoClient) rather than theMotor library — Motor is now deprecated by MongoDB in favor of this API.

"""
from pymongo import AsyncMongoClient

from .config import MONGO_URL, DB_NAME

client = AsyncMongoClient(MONGO_URL)
db = client[DB_NAME]
