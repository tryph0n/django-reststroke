from pydantic_ai import models

# No test may reach a real AI provider: a request from a real model raises.
models.ALLOW_MODEL_REQUESTS = False
