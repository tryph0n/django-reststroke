"""The tool server of the demo: the billing tools behind the gate.

It runs outside Django, with its own database account, and imports no Django.
"""

DB_ROLE = "demo_tools"
