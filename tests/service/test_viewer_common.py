"""What both viewers share (service/api/viewer_common.py): who answered."""

from __future__ import annotations

import uuid

from floorplan_engine.service.api.viewer_common import answer_note
from floorplan_engine.service.db import access as acc


def test_answer_note_names_the_code() -> None:
    """An answer made with a client code is signed with the code's label."""
    kv = uuid.uuid4()
    named = acc.Principal(None, code_project=kv, code_role="client_code", code_label="Иван")
    assert answer_note(named).by == "код: Иван"
    assert answer_note(acc.Principal(None, code_project=kv)).by == "код доступа"
    assert answer_note(acc.VISITOR).by is None
