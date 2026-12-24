"""Project pipeline without screen output: assessment, report, DXF build, artifact and PNG.

Shared by the CLI and the service: the CLI prints the result, the service stores it in the
project state.
"""

from __future__ import annotations

from floorplan_engine.electrical.estimate.items import WORK_PREFIX
from floorplan_engine.pipeline.answers import (
    MAX_ANSWER_TEXT,
    AnswerSaved,
    for_client,
    for_installer,
    reset_setup,
    review_answer,
    save_answer,
    save_answers,
    save_wizard,
)
from floorplan_engine.pipeline.assessment import (
    Assessment,
    AuditError,
    assess_project,
    furniture_of,
    plumbing_of,
    price_service,
    save_checked,
    write_report,
)
from floorplan_engine.pipeline.build import BuildResult, build_project, render_sheets
from floorplan_engine.pipeline.delivery import is_delivery, write_delivery
from floorplan_engine.pipeline.estimates import (
    EstimateResult,
    estimate_project,
    write_estimate,
    write_plumbing_estimate,
)
from floorplan_engine.pipeline.files import (
    ALBUM_FILE,
    ARTIFACT_FILE,
    CHASES_FILE,
    LOADS_FILE,
    OUT_DIR,
    PLUMBING_ESTIMATE_FILES,
    PROJECT_FILE,
    ROOMS_ARCHIVE,
    ROOMS_DIR,
    SEWER_ROUTES_FILE,
    SHEETS_DIR,
    STICKERS_COLOR_FILE,
    STICKERS_COLOR_SHORT_FILE,
    STICKERS_FILE,
    STICKERS_FILES,
    STICKERS_SHORT_FILE,
    VARIANTS_FILE,
    WIRING_JOURNAL_FILE,
)
from floorplan_engine.pipeline.prices import (
    NEW_PRICES,
    estimate_prices,
    find_prices,
    load_market,
    load_price_layers,
    load_prices,
    price_page,
    save_prices,
)
from floorplan_engine.pipeline.printing import PrintResult, print_project
from floorplan_engine.pipeline.variants import (
    cached_comparison,
    save_variant,
    variant_block,
    variant_comparison,
)

__all__ = [
    "ALBUM_FILE",
    "ARTIFACT_FILE",
    "CHASES_FILE",
    "LOADS_FILE",
    "MAX_ANSWER_TEXT",
    "NEW_PRICES",
    "OUT_DIR",
    "PLUMBING_ESTIMATE_FILES",
    "PROJECT_FILE",
    "ROOMS_ARCHIVE",
    "ROOMS_DIR",
    "SEWER_ROUTES_FILE",
    "SHEETS_DIR",
    "STICKERS_COLOR_FILE",
    "STICKERS_COLOR_SHORT_FILE",
    "STICKERS_FILE",
    "STICKERS_FILES",
    "STICKERS_SHORT_FILE",
    "VARIANTS_FILE",
    "WIRING_JOURNAL_FILE",
    "WORK_PREFIX",
    "AnswerSaved",
    "Assessment",
    "AuditError",
    "BuildResult",
    "EstimateResult",
    "PrintResult",
    "assess_project",
    "build_project",
    "cached_comparison",
    "estimate_prices",
    "estimate_project",
    "find_prices",
    "for_client",
    "for_installer",
    "furniture_of",
    "is_delivery",
    "load_market",
    "load_price_layers",
    "load_prices",
    "plumbing_of",
    "price_page",
    "price_service",
    "print_project",
    "render_sheets",
    "reset_setup",
    "review_answer",
    "save_answer",
    "save_answers",
    "save_checked",
    "save_prices",
    "save_variant",
    "save_wizard",
    "variant_block",
    "variant_comparison",
    "write_delivery",
    "write_estimate",
    "write_plumbing_estimate",
    "write_report",
]
