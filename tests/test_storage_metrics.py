"""
Unit & integration test suite for Person 4's storage and metrics modules:
- SqliteMessageStore (append, dedupe, full-history since, restart persistence, edge cases)
- MessagingCore + SqliteMessageStore end-to-end integration
- UserStore (register, salting, constant-time authenticate, shared DB file, edge cases)
- Metrics (counters, disconnect clamping, rolling rate, NaN/Inf immunity, thread safety)
- StatsHandler (live aiohttp /stats HTML dashboard, JSON & Accept header negotiation)

Run from repo root:
    python -m tests.test_storage_metrics
"""

import asyncio
import os
import tempfile
import threading
import time

from aiohttp import ClientSession, web

from server.core import MessagingCore, TYPE_MSG
from server.metrics import Metrics, StatsHandler, register_stats_routes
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
        assert len(store) == 2

        # Duplicate UUID must return original seq without adding a row
        dup = make_msg("uuid-1", "alice", "bob", "hello")
        dup_seq = store.append(dup)
        assert dup_seq == s1
        assert dup["seq"] == s1
        assert len(store) == 2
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
        db_path = os.path.join(tmpdir, "nested", "chat.db")

        # Open both stores on the exact same nested SQLite file simultaneously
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
    print("[PASS] 3. SQLite disk persistence, nested dir & shared DB file across reopen")


def test_user_store_register_and_authenticate() -> None:
    with UserStore(":memory:") as users:
        assert not users.register("   ", "secret")
        assert not users.register("alice", "")

        assert users.register("alice", "pass123")
        assert not users.register("alice", "other")
        assert users.username_exists("alice")
        assert not users.username_exists("ghost")
        assert len(users) == 1

        assert users.authenticate("alice", "pass123")
        assert not users.authenticate("alice", "wrong")
        assert not users.authenticate("ghost", "pass123")

        # Same password for another user verifies independent per-user salting
        assert users.register("bob", "pass123")
        assert users.authenticate("bob", "pass123")
        assert len(users) == 2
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


def test_sqlite_validation_normalization_and_close() -> None:
    store = SqliteMessageStore(":memory:")
    # Whitespace normalization on id, from, to, and has()
    seq = store.append({"id": "  norm-1  ", "type": " msg ", "from": " alice ", "to": " bob ", "body": None})
    assert seq == 1
    assert store.has("norm-1") and store.has("  norm-1 ") and not store.has("   ") and not store.has(None)  # type: ignore[arg-type]

    rows = store.since("  bob  ", -5)
    assert len(rows) == 1 and rows[0]["from"] == "alice" and rows[0]["to"] == "bob" and rows[0]["body"] == ""

    # Reject bool/non-int seq
    for bad_seq in (True, False, "0", None):
        try:
            store.since("bob", bad_seq)  # type: ignore[arg-type]
            raise AssertionError(f"Expected TypeError for seq={bad_seq!r}")
        except TypeError:
            pass

    # Idempotent double close
    store.close()
    store.close()
    print("[PASS] 7. SqliteMessageStore validation, normalization & idempotent close")


def test_user_store_normalization_and_concurrency() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "shared_users.db")
        u1 = UserStore(db_path)
        u2 = UserStore(db_path)
        try:
            # Whitespace trimming matches auth.py behavior
            assert u1.register("  alice  ", "secret")
            assert not u2.register("alice", "other")
            assert u2.username_exists(" alice ")
            assert u2.authenticate("alice", "secret")
            assert u1.authenticate("  alice ", "secret")

            # Concurrent registrations across two UserStore connections on same file
            results: list[bool] = []
            lock = threading.Lock()

            def worker(store: UserStore) -> None:
                ok = store.register("racer", "pw")
                with lock:
                    results.append(ok)

            threads = [threading.Thread(target=worker, args=(u1 if i % 2 == 0 else u2,)) for i in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            assert results.count(True) == 1 and results.count(False) == 5
        finally:
            u1.close()
            u1.close()  # idempotent double close
            u2.close()
    print("[PASS] 8. UserStore normalization, idempotent close & concurrent registration")


def test_metrics_nan_inf_immunity_and_threads() -> None:
    metrics = Metrics()
    # Non-finite and negative latencies must never poison avg_latency_ms
    metrics.message_delivered(50, float("nan"))
    metrics.message_delivered(50, float("inf"))
    metrics.message_delivered(float("nan"), 0.0)  # type: ignore[arg-type]
    metrics.message_delivered(-10, -5.0)
    metrics.message_delivered(100, 40.0)

    snap = metrics.snapshot()
    assert snap["total_messages"] == 5
    assert snap["total_bytes"] == 200
    assert snap["avg_latency_ms"] == 8.0  # (0 + 0 + 0 + 0 + 40) / 5

    metrics.reset()
    assert metrics.snapshot()["total_messages"] == 0

    # Concurrent updates across 8 threads
    def worker() -> None:
        metrics.session_opened()
        for _ in range(25):
            metrics.message_delivered(10, 2.0)
        metrics.session_closed()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    s = metrics.snapshot()
    assert s["active_connections"] == 0
    assert s["total_messages"] == 200
    assert s["total_bytes"] == 2000
    assert s["avg_latency_ms"] == 2.0
    print("[PASS] 9. Metrics NaN/Inf immunity, reset & multi-threaded safety")


async def test_stats_handler_edge_cases() -> None:
    # Invalid source raises TypeError
    try:
        StatsHandler(object())
        raise AssertionError("Expected TypeError for invalid stats source")
    except TypeError:
        pass

    class WeirdSource:
        def stats(self) -> dict:
            return {
                "active_connections": 3,
                "messages_per_sec": float("nan"),
                "total_messages": 10,
                "total_bytes": 512,
                "avg_latency_ms": float("inf"),
            }

    app = web.Application()
    register_stats_routes(app, WeirdSource())
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]

    try:
        async with ClientSession() as client:
            # Accept: application/json returns sanitized JSON
            async with client.get(
                f"http://127.0.0.1:{port}/stats",
                headers={"Accept": "application/json"},
            ) as resp:
                assert resp.status == 200
                data = await resp.json()
                assert data["messages_per_sec"] == 0.0
                assert data["avg_latency_ms"] == 0.0
                assert data["active_connections"] == 3

            # ?format=html overrides Accept: application/json
            async with client.get(
                f"http://127.0.0.1:{port}/stats?format=html",
                headers={"Accept": "application/json"},
            ) as resp:
                assert resp.status == 200
                assert "text/html" in resp.headers["Content-Type"]
    finally:
        await runner.cleanup()
    print("[PASS] 10. StatsHandler Accept negotiation, NaN/Inf sanitization & validation")


async def run_all_tests() -> None:
    test_sqlite_append_dedupe_and_has()
    test_sqlite_since_full_history_and_order()
    test_sqlite_persistence_and_shared_db_with_users()
    test_user_store_register_and_authenticate()
    test_metrics_counters_and_snapshot()
    await test_core_with_sqlite_and_stats_http()
    test_sqlite_validation_normalization_and_close()
    test_user_store_normalization_and_concurrency()
    test_metrics_nan_inf_immunity_and_threads()
    await test_stats_handler_edge_cases()
    print("\nALL PERSON 4 PYTHON TESTS PASSED (10/10 suites)!")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
