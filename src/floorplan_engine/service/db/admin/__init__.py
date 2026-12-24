"""Platform admin (docs/database.md, "Admin"): what the superuser sees and
changes — studios (with their price list and profile, read-only), users, clients, projects,
members, invites, access codes, support, the audit log, the project's chat (`chat`).

Changes go through the same rules as everywhere (access.py, access_codes.py): one workspace per
person, a client has one project, a studio keeps an owner. Every change is in the audit log with
the admin as its author. Functions take an open Session and do not commit, like access.py; views
return plain data for the API (api/admin.py).

Views are `views`, changes `changes`; callers import both from here (`admin as adm`).
"""

from __future__ import annotations

from floorplan_engine.service.db.admin.changes import (
    add_project_member,
    add_studio_member,
    end_sessions,
    remove_project_member,
    remove_studio_member,
    revoke_invite,
    set_active,
    set_project_assistant,
    set_services,
    set_studio_assistant,
    set_studio_role,
)
from floorplan_engine.service.db.admin.chat import project_chat
from floorplan_engine.service.db.admin.views import (
    EVENTS_LIMIT,
    clients,
    events,
    get,
    project_brief,
    project_detail,
    projects,
    studio_brief,
    studio_detail,
    studios,
    summary,
    user_brief,
    user_detail,
    users,
)

__all__ = [
    "EVENTS_LIMIT",
    "add_project_member",
    "add_studio_member",
    "clients",
    "end_sessions",
    "events",
    "get",
    "project_brief",
    "project_chat",
    "project_detail",
    "projects",
    "remove_project_member",
    "remove_studio_member",
    "revoke_invite",
    "set_active",
    "set_project_assistant",
    "set_services",
    "set_studio_assistant",
    "set_studio_role",
    "studio_brief",
    "studio_detail",
    "studios",
    "summary",
    "user_brief",
    "user_detail",
    "users",
]
