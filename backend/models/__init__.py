"""Pydantic request/response models grouped by domain.

Re-exports every model so a route module can do `from models import StudentCreate`
without knowing the source file. Prefer the sub-module import for clarity though.
"""
from .auth import (
    SignupRequest, LoginRequest, AuthResponse,
    SendOTPRequest, VerifyOTPRequest,
    LinkPhoneSendRequest, LinkPhoneConfirmRequest,
)
from .student import (
    StudentCreate, StudentUpdate,
    StudentDocumentCreate, StudentDocumentUpdate,
    KanbanMove, AssignRequest, CSVImportRequest, RecoveryScoreRequest,
)
from .messaging import SendWhatsAppRequest, SendEmailRequest
from .reminder import ReminderCreate
from .ai import AICounsellorRequest
from .team import CreateUserRequest
from .routing import RoutingRuleUpdate
from .reroute import (
    DestinationModel, ObjectionScript, ReroutingRuleModel,
    UniversityShortlistModel, RerouteCSVImportRequest,
    ReengagementMessageRequest,
)
from .public import PublicLeadRequest
from .billing import CheckoutRequest, CheckoutResponse, PlanInfo

__all__ = [
    "SignupRequest", "LoginRequest", "AuthResponse",
    "SendOTPRequest", "VerifyOTPRequest",
    "LinkPhoneSendRequest", "LinkPhoneConfirmRequest",
    "StudentCreate", "StudentUpdate",
    "StudentDocumentCreate", "StudentDocumentUpdate",
    "KanbanMove", "AssignRequest", "CSVImportRequest", "RecoveryScoreRequest",
    "SendWhatsAppRequest", "SendEmailRequest",
    "ReminderCreate",
    "AICounsellorRequest",
    "CreateUserRequest",
    "RoutingRuleUpdate",
    "DestinationModel", "ObjectionScript", "ReroutingRuleModel",
    "UniversityShortlistModel", "RerouteCSVImportRequest",
    "ReengagementMessageRequest",
    "PublicLeadRequest",
    "CheckoutRequest", "CheckoutResponse", "PlanInfo",
]
