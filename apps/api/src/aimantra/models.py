"""Every domain module's models, imported so Alembic and the app see one complete metadata."""

from aimantra.assets import models as asset_models
from aimantra.audio import models as audio_models
from aimantra.channels import models as channel_models
from aimantra.core import costs as cost_models
from aimantra.core import flags as feature_flags
from aimantra.editorial import models as editorial_models
from aimantra.identity import models as identity_models
from aimantra.render import models as render_models
from aimantra.research import models as research_models
from aimantra.safety import models as safety_models
from aimantra.topics import models as topic_models
from aimantra.trends import models as trend_models

__all__ = [
    "asset_models",
    "audio_models",
    "channel_models",
    "cost_models",
    "editorial_models",
    "feature_flags",
    "identity_models",
    "render_models",
    "research_models",
    "safety_models",
    "topic_models",
    "trend_models",
]
