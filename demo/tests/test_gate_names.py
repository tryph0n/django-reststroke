"""The tool server uses the names of the gate.

It keeps its own copy of the requester key of the gate, and the demo runs alone
after 0.1.0: this test is the link to the gate that no import makes.
"""

from demo_tools import server as tool_server

from reststroke.gate import server as gate


def test_the_tool_server_reads_the_requester_key_of_the_gate():
    assert tool_server.REQUESTER_KEY == gate.REQUESTER_KEY
