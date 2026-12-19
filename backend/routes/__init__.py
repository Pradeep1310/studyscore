"""HTTP surface — one file per domain. Every router mounts under /api."""
from fastapi import APIRouter

from .auth import router as auth_router
from .otp import router as otp_router
from .students import router as students_router
from .documents import router as documents_router
from .uploads import router as uploads_router
from .reminders import router as reminders_router
from .messaging import router as messaging_router
from .team import router as team_router
from .routing import router as routing_router
from .ai import router as ai_router
from .reroute import router as reroute_router
from .admin import router as admin_router
from .admin_billing import router as admin_billing_router
from .analytics import router as analytics_router
from .recovery import router as recovery_router
from .audit import router as audit_router
from .kb import router as kb_router
from .public import router as public_router
from .billing import router as billing_router
from .health import router as health_router
from .commission import router as commission_router
from .commission_claims import router as commission_claims_router
from .settings import router as settings_router


api = APIRouter(prefix="/api")
api.include_router(auth_router)
api.include_router(otp_router)
api.include_router(students_router)
api.include_router(documents_router)
api.include_router(uploads_router)
api.include_router(reminders_router)
api.include_router(messaging_router)
api.include_router(team_router)
api.include_router(routing_router)
api.include_router(ai_router)
api.include_router(reroute_router)
api.include_router(admin_router)
api.include_router(admin_billing_router)
api.include_router(analytics_router)
api.include_router(recovery_router)
api.include_router(audit_router)
api.include_router(kb_router)
api.include_router(public_router)
api.include_router(billing_router)
api.include_router(health_router)
api.include_router(commission_router)
api.include_router(commission_claims_router)
api.include_router(settings_router)


__all__ = ["api"]
