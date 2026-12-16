"""Keep local retraining results separate from the published benchmarks."""

import os
from pathlib import Path

LOCAL = os.getenv("USE_LOCAL_REPORTS") == "1"
REPORTS = Path("artifacts/reports/v1" if LOCAL else "docs")
