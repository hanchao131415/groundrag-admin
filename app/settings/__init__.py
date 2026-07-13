from .config import settings

# Aerich imports this stable snapshot; the singleton settings are immutable after startup import.
TORTOISE_ORM = settings.TORTOISE_ORM
