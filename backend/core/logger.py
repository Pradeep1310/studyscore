"""App-wide logger.

All modules that log route through the same `erp` root logger so the
integrations subsystem's log-redaction filter catches them all.
"""
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("erp")
