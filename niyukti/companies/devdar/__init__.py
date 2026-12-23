"""Company A. Devdar Pharma Distribution: a wholesaler running on a twenty-year-old ERP."""

from .build import NAME, TASKS, TOOLS, build, build_crossing
from .solve import solve

TITLE = "Devdar Pharma Distribution"
__all__ = ["NAME", "TASKS", "TITLE", "TOOLS", "build", "build_crossing", "solve"]
