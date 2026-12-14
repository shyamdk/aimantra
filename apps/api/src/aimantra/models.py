"""Every domain module's models, imported so Alembic and the app see one complete metadata."""

from aimantra.identity import models as identity_models

__all__ = ["identity_models"]
