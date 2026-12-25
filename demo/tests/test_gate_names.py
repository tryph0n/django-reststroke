"""The scripted agent and the tool server use the names of the gate.

They use only the wire protocol of the gate and keep their own copies of its
names, and the demo runs alone after 0.1.0: these tests are the link to the
gate that no import makes.
"""

from demo_tools import server as tool_server
from scripted_agent import script

from reststroke.gate import server as gate


def test_the_scripted_agent_uses_the_names_of_the_gate():
    assert script.ANSWER_TOOL == gate.ANSWER_TOOL
    assert script.META_PREFIX == gate.META_PREFIX


def test_the_tool_server_reads_the_requester_key_of_the_gate():
    assert tool_server.REQUESTER_KEY == gate.REQUESTER_KEY
