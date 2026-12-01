"""QNX Doctor — static analyzer + build-health checker for QNX 8.0 projects.

Host tool (Linux), Python 3 standard library only, no network access.
"""

from .findings import VERSION

__version__ = VERSION
__all__ = ["__version__"]
