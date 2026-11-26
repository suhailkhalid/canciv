"""Build flags.

CIHI (Canadian Institute for Health Information) data are NOT open: CIHI's terms forbid incorporating CIHI Materials
into software applications of any kind without CIHI's prior written authorization (copyright@cihi.ca), see
research/interim/cihi_terms.md and docs/KNOWN_ISSUES.md. So CIHI values reach web/data only when the builder is asked
explicitly — env CANCIV_CIHI=1 or `pipeline build --with-cihi` — and `pipeline package` never ships them.
"""

from __future__ import annotations

import os

CIHI_ENV = "CANCIV_CIHI"


def cihi_enabled() -> bool:
    return os.environ.get(CIHI_ENV, "").strip().lower() in ("1", "true", "yes", "on")
