"""Service database tables (SQLAlchemy 2): Postgres in production, SQLite in tests.

The schema follows the ER diagram in docs/database.md. YAML stays the project model format:
the database stores its versions (model_version), and the core still builds the drawing from
a folder. Files (sources, DXF, .epd, PNG, symbol samples) live in object storage: the database
holds only the object_key.

The tables are split by subject: `accounts` (studios, users, login), `projects` (projects, access
to one project, audit log, sources), `versions` (model versions and revisions, questions, threads
and notes, builds, price lists, LLM usage), `work` (installation by tasks), `purchase` (material
purchase), `feedback`; all on one `Base` (`base`).
Import them from here: this package registers every table on `Base.metadata` (Alembic env).
"""

from __future__ import annotations

from floorplan_engine.service.db.models.accounts import (
    AppUser,
    EmailCode,
    LoginTicket,
    Membership,
    OAuthAccount,
    Studio,
    StudioProfile,
    Symbol,
    UserSession,
)
from floorplan_engine.service.db.models.base import Base, Json, now
from floorplan_engine.service.db.models.feedback import Feedback
from floorplan_engine.service.db.models.projects import (
    AccessCode,
    AuditEvent,
    FactsPage,
    Invite,
    Project,
    ProjectMember,
    Source,
    SupportGrant,
)
from floorplan_engine.service.db.models.purchase import PurchaseItem, StudioProduct
from floorplan_engine.service.db.models.versions import (
    AnswerRevision,
    Build,
    BuildFile,
    ModelVersion,
    PriceList,
    Question,
    QuestionRevision,
    QuestionThread,
    Revision,
    ThreadMessage,
    Usage,
)
from floorplan_engine.service.db.models.work import (
    WorkComment,
    WorkLine,
    WorkPayment,
    WorkPhoto,
    WorkPlan,
    WorkTask,
)

__all__ = [
    "AccessCode",
    "AnswerRevision",
    "AppUser",
    "AuditEvent",
    "Base",
    "Build",
    "BuildFile",
    "EmailCode",
    "FactsPage",
    "Feedback",
    "Invite",
    "Json",
    "LoginTicket",
    "Membership",
    "ModelVersion",
    "OAuthAccount",
    "PriceList",
    "Project",
    "ProjectMember",
    "PurchaseItem",
    "Question",
    "QuestionRevision",
    "QuestionThread",
    "Revision",
    "Source",
    "Studio",
    "StudioProduct",
    "StudioProfile",
    "SupportGrant",
    "Symbol",
    "ThreadMessage",
    "Usage",
    "UserSession",
    "WorkComment",
    "WorkLine",
    "WorkPayment",
    "WorkPhoto",
    "WorkPlan",
    "WorkTask",
    "now",
]
