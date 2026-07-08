"""Routing engine request models."""
from typing import Literal
from pydantic import BaseModel


class RoutingRuleUpdate(BaseModel):
    strategy: Literal["least_busy", "round_robin", "country_match"]
    country_specialists: dict = {}
