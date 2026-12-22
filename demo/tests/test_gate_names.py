"""The names that agent programs copy from the gate match the gate.

The demo keeps its own copies of the agent code and of the tool server, and
runs alone after 0.1.0: these tests are the link to the gate that no import
makes.
"""

import pytest
from demo_tools import server as tool_server
from langgraph_agent import gate_calls
from scripted_agent import script

from reststroke.gate import server as gate


@pytest.mark.parametrize("program", [script, gate_calls], ids=["script", "gate_calls"])
def test_an_agent_program_uses_the_names_of_the_gate(program):
    assert program.ANSWER_TOOL == gate.ANSWER_TOOL
    assert program.META_PREFIX == gate.META_PREFIX


def test_the_tool_server_reads_the_requester_key_of_the_gate():
    assert tool_server.REQUESTER_KEY == gate.REQUESTER_KEY
