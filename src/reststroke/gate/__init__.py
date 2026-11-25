"""The gate: the part that stands between an agent and its tools.

The gate runs as its own process, outside Django, and holds the tool keys. It
asks reststroke over HTTP for the answer to each call (ADR-004) and forwards
the call only on "yes". It never imports Django. Install it with the extra
``gate``.
"""
