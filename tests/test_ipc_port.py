"""The Settings port moves the live listener, or says why it could not."""

import socket

import pytest


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture()
def agent(tmp_path):
    from app.database.db import Database
    from app.service import AgentService

    first = free_port()
    seed = Database(tmp_path / "tm.db").connect()
    seed.set_setting("ipc_port", first)
    seed.close()
    svc = AgentService(tmp_path / "tm.db", concurrency_guard=False)
    assert svc.start()
    yield svc, first
    svc.stop(backup=False)


def test_changing_the_port_moves_the_listener_now(agent):
    svc, first = agent
    assert svc.ipc_listening_port() == first
    assert listening(first)

    second = free_port()
    moved, why = svc.set_ipc_port(second)
    assert moved, why
    assert svc.ipc_listening_port() == second
    assert listening(second)
    assert not listening(first)  # the old port is closed, not left half-open
    assert svc.db.get_setting("ipc_port") == second
    assert "IPC_PORT_CHANGED" in [row["kind"] for row in svc.db.list_audit(limit=20)]


def test_a_port_someone_else_holds_leaves_the_link_working(agent):
    svc, first = agent
    taken = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    taken.bind(("127.0.0.1", 0))
    taken.listen(1)
    busy = taken.getsockname()[1]
    try:
        moved, why = svc.set_ipc_port(busy)
        assert moved is False
        assert why
        assert svc.ipc_listening_port() == first  # still serving where it was
        assert listening(first)
        assert svc.db.get_setting("ipc_port") == first  # the setting did not lie
    finally:
        taken.close()


def test_a_nonsense_port_is_refused(agent):
    svc, first = agent
    assert svc.set_ipc_port(80)[0] is False
    assert svc.set_ipc_port(70000)[0] is False
    assert svc.ipc_listening_port() == first
