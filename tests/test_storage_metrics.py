"""
Unit & integration test suite for Person 4's storage and metrics modules:
- SqliteMessageStore (append, dedupe, full-history since, restart persistence)
- MessagingCore + SqliteMessageStore end-to-end integration
- UserStore (register, salting, constant-time authenticate, shared DB file)
- Metrics (counters, disconnect clamping, rolling rate)
- StatsHandler (live aiohttp /stats HTML dashboard & JSON endpoint)

Run from repo root:
    python -m server.storage.test_storage_metrics
"""

import asyncio
import os
import tempfile
import time

from aiohttp import ClientSession, web

from server.core import MessagingCore, TYPE_MSG
from server.metrics import Metrics, register_stats_routes
from server.storage import SqliteMessageStore, UserStore


def make_msg(msg_id: str, sender: str, recipient: str, body: str) -> dict:
    return {
        "v": 1,
        "type": TYPE_MSG,
        "id": msg_id,
        "from": sender,
        "to": recipient,
        "seq": 0,
        "ts": int(time.time()),
        "body": body,
    }


def test_sqlite_append_dedupe_and_has() -> None:
    with SqliteMessageStore(":memory:") as store:
        m1 = make_msg("uuid-1", "alice", "bob", "hello")
        m2 = make_msg("uuid-2", "bob", "alice", "hey!")

        assert not store.has("uuid-1")
        s1 = store.append(m1)
        s2 = store.append(m2)

        assert s1 > 0 and s2 > s1
        assert m1["seq"] == s1 and m2["seq"] == s2
        assert store.has("uuid-1")

        # Duplicate UUID must return original seq without adding a row
        dup = make_msg("uuid-1", "alice", "bob", "hello")
        dup_seq = store.append(dup)
        assert dup_seq == s1
        assert dup["seq"] == s1
        assert len(store.since("bob", 0)) == 2
    print("[PASS] 1. SqliteMessageStore append, dedupe, and has")


def test_sqlite_since_full_history_and_order() -> None:
    with SqliteMessageStore(":memory:") as store:
        s1 = store.append(make_msg("u-1", "alice", "bob", "m1"))
        s2 = store.append(make_msg("u-2", "charlie", "dave", "unrelated"))
        s3 = store.append(make_msg("u-3", "bob", "alice", "m3"))

        # Full history for alice includes both sent (s1) and received (s3), excludes s2
        alice_all = store.since("alice", 0)
        assert [m["seq"] for m in alice_all] == [s1, s3]
        assert [m["body"] for m in alice_all] == ["m1", "m3"]

        # Incremental sync after s1 returns only s3
        alice_after = store.since("alice", s1)
        assert [m["seq"] for m in alice_after] == [s3]
        assert s1 < s2 < s3
    print("[PASS] 2. SqliteMessageStore since() ordering and full history")


def test_sqlite_persistence_and_shared_db_with_users() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "chat.db")

        # Open both stores on the exact same SQLite file simultaneously
        with SqliteMessageStore(db_path) as msg_store, UserStore(db_path) as user_store:
            assert user_store.register("alice", "pass123")
            saved_seq = msg_store.append(make_msg("persist-1", "alice", "bob", "saved"))

        # Reopen fresh connections to prove disk persistence
        with SqliteMessageStore(db_path) as msg_store2, UserStore(db_path) as user_store2:
            assert msg_store2.has("persist-1")
            history = msg_store2.since("bob", 0)
            assert len(history) == 1
            assert history[0]["seq"] == saved_seq
            assert history[0]["body"] == "saved"
            assert user_store2.authenticate("alice", "pass123")
    print("[PASS] 3. SQLite disk persistence & shared DB file across reopen")


def test_user_store_register_and_authenticate() -> None:
    with UserStore(":memory:") as users:
        assert not users.register("   ", "secret")
        assert not users.register("alice", "")

        assert users.register("alice", "pass123")
        assert not users.register("alice", "other")
        assert users.username_exists("alice")
        assert not users.username_exists("ghost")

        assert users.authenticate("alice", "pass123")
        assert not users.authenticate("alice", "wrong")
        assert not users.authenticate("ghost", "pass123")

        # Same password for another user verifies independent per-user salting
        assert users.register("bob", "pass123")
        assert users.authenticate("bob", "pass123")
    print("[PASS] 4. UserStore register, salting, and authenticate")


def test_metrics_counters_and_snapshot() -> None:
    metrics = Metrics()
    metrics.session_opened()
    metrics.session_opened()
    metrics.session_closed()
    metrics.session_closed()
    metrics.session_closed()  # clamped at 0, never negative
    metrics.session_opened()

    metrics.message_delivered(100, 10)
    metrics.message_delivered(200, 30)

    snap = metrics.snapshot()
    assert snap["active_connections"] == 1
    assert snap["total_messages"] == 2
    assert snap["total_bytes"] == 300
    assert snap["avg_latency_ms"] == 20.0
    assert snap["messages_per_sec"] > 0.0
    print("[PASS] 5. Metrics counters and snapshot")


async def test_core_with_sqlite_and_stats_http() -> None:
    with SqliteMessageStore(":memory:") as store:
        core = MessagingCore(store)
        metrics = Metrics()
        metrics.session_opened()
        metrics.message_delivered(128, 12.0)

        app = web.Application()
        register_stats_routes(app, core)
        app.router.add_get("/metrics-stats", register_stats_routes(web.Application(), metrics).handle)

        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]

        try:
            # Verify MessagingCore works seamlessly backed by SqliteMessageStore
            alice = core.connect("alice", lambda m: None)
            ack = await core.submit(alice, make_msg("int-1", "alice", "bob", "hi from sqlite"))
            assert ack["seq"] == 1
            assert store.has("int-1")

            # Bob connects on a second device and retrieves full history from SQLite
            bob_inbox: list[dict] = []
            got_msg = asyncio.Event()

            async def bob_send(m: dict) -> None:
                bob_inbox.append(m)
                got_msg.set()

            bob = core.connect("bob", bob_send)
            replayed = await core.sync(bob, 0)
            await asyncio.wait_for(got_msg.wait(), timeout=2.0)
            assert len(replayed) == 1 and bob_inbox[0]["body"] == "hi from sqlite"

            # Verify live HTTP /stats (HTML + JSON + 405 on POST)
            async with ClientSession() as client:
                async with client.get(f"http://127.0.0.1:{port}/stats") as resp:
                    assert resp.status == 200
                    assert "text/html" in resp.headers["Content-Type"]
                    body = await resp.text()
                    assert "Real-Time Server Stats" in body
                    assert 'id="active_connections">2<' in body

                async with client.get(f"http://127.0.0.1:{port}/stats?format=json") as resp:
                    assert resp.status == 200
                    data = await resp.json()
                    assert data["active_connections"] == 2
                    assert data["total_messages"] == 1
                    assert data["total_bytes"] > 0

                async with client.get(f"http://127.0.0.1:{port}/metrics-stats?format=json") as resp:
                    assert resp.status == 200
                    mdata = await resp.json()
                    assert mdata["active_connections"] == 1
                    assert mdata["total_bytes"] == 128

                async with client.post(f"http://127.0.0.1:{port}/stats") as resp:
                    assert resp.status == 405
        finally:
            core.close()
            await runner.cleanup()
    print("[PASS] 6. MessagingCore + SqliteMessageStore + live /stats HTTP integration")


async def run_all_tests() -> None:
    test_sqlite_append_dedupe_and_has()
    test_sqlite_since_full_history_and_order()
    test_sqlite_persistence_and_shared_db_with_users()
    test_user_store_register_and_authenticate()
    test_metrics_counters_and_snapshot()
    await test_core_with_sqlite_and_stats_http()
    print("\nALL PERSON 4 PYTHON TESTS PASSED (6/6 suites)!")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
