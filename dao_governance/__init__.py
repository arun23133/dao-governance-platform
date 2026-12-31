"""DAO governance platform (stdlib only, fictional demo tokens)."""
from . import governance
from .service import DaoService

__version__ = "1.0.0"
__all__ = ["DaoService", "governance", "__version__"]
