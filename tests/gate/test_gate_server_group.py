from gate_helpers import DOCS_KEY, WEB_KEY
from gate_servers import FakeToolServer, ServerGroup


def test_a_group_of_tool_servers_leaves_no_thread_alive_when_it_stops():
    group = ServerGroup()
    docs = group.start(FakeToolServer("docs", DOCS_KEY))
    web = group.start(FakeToolServer("web", WEB_KEY))
    assert docs.thread.is_alive()
    assert web.thread.is_alive()

    group.stop_all()

    assert not docs.thread.is_alive()
    assert not web.thread.is_alive()
