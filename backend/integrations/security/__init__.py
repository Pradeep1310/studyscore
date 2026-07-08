"""Security primitives for the integrations subsystem.

Only `token_vault.py` may read or write the `integration_credentials`
collection. This module boundary is enforced by code review and
architectural convention (see spec §4.3).
"""
