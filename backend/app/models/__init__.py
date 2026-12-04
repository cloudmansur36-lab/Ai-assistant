"""ORM metadata registry. Importing this module registers every table."""
from app.models.billing import Invoice, Subscription, UsageEvent
from app.models.calls import Call, CallRule, Contact, Notification, TranscriptSegment
from app.models.identity import AuditLog, Device, KnowledgeEntry, RefreshToken, User, WebhookEvent

__all__ = [
    "AuditLog",
    "Call",
    "CallRule",
    "Contact",
    "Device",
    "Invoice",
    "KnowledgeEntry",
    "Notification",
    "RefreshToken",
    "Subscription",
    "TranscriptSegment",
    "UsageEvent",
    "User",
    "WebhookEvent",
]
