"""Company C. Thar Sunworks: solar service. Never used for training or tuning."""

from .build import NAME, TASKS, TOOLS, build
from .solve import solve

TITLE = "Thar Sunworks"
__all__ = ["NAME", "TASKS", "TITLE", "TOOLS", "build", "solve"]
