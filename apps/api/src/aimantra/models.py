"""Every domain module's models, imported so Alembic and the app see one complete metadata."""

from aimantra.channels import models as channel_models
from aimantra.core import flags as feature_flags
from aimantra.identity import models as identity_models
from aimantra.trends import models as trend_models

__all__ = ["channel_models", "feature_flags", "identity_models", "trend_models"]
