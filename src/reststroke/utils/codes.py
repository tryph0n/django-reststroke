"""The short codes that a gate and reststroke exchange."""

import re

# A code that a log line may hold as it is: 1 to 64 ASCII letters, digits or
# "_", so it carries no text of a tool server. Match it with ``fullmatch``.
SHORT_CODE = re.compile(r"[A-Za-z0-9_]{1,64}")
