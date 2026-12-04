"""
Unit test suite for Person 1's server core (InMemoryStore + MessagingCore).

Proves deduplication, strict sequence ordering, offline reconnect replay,
graceful single-session disconnect, fault-isolated non-blocking delivery,
concurrent multi-client safety, sync/async callback support, and live stats.

Run from the repo root (no third-party packages required):
    python -m server.core.test_core
"""

import asyncio
import time
import uuid

from server.core import InMemoryStore, MessagingCore, TYPE_ACK, TYPE_MSG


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


async def test_deduplication_no_duplicates() -> None:
    """Rule 2: repeating the same UUID stores once, pushes once, returns same ack."""
    store = InMemoryStore()
    core = MessagingCore(store)
    try:
        bob_inbox: list[dict] = []
        delivered = asyncio.Event()

        async def bob_send(msg: dict) -> None:
            bob_inbox.append(msg)
            delivered.set()

        alice = core.connect("alice", lambda m: None)
        core.connect("bob", bob_send)

        shared_id = str(uuid.uuid4())
        ack1 = await core.submit(alice, make_msg(shared_id, "alice", "bob", "hi bob"))
        ack2 = await core.submit(alice, make_msg(shared_id, "alice", "bob", "hi bob"))

        await asyncio.wait_for(delivered.wait(), timeout=2.0)
        await asyncio.sleep(0.05)  # confirm no second delivery happens

        assert ack1["type"] == TYPE_ACK
        assert ack1["seq"] == ack2["seq"], f"expected same seq: {ack1} vs {ack2}"
        assert len(store) == 1, f"expected 1 stored msg, got {len(store)}"
        assert len(bob_inbox) == 1, f"expected 1 delivery, got {len(bob_inbox)}"
        assert core.stats()["total_messages"] == 1
    finally:
        core.close()
    print("[PASS] 1. Deduplication (no duplicate storage or delivery)")


async def test_strict_ordering() -> None:
    """Messages get strictly increasing seq (1..10) and arrive in exact order."""
    core = MessagingCore()
    try:
        count = 10
        bob_inbox: list[dict] = []
        all_done = asyncio.Event()

        async def bob_send(msg: dict) -> None:
            bob_inbox.append(msg)
            if len(bob_inbox) == count:
                all_done.set()

        alice = core.connect("alice", lambda m: None)
        core.connect("bob", bob_send)

        prev_seq = 0
        for i in range(1, count + 1):
            ack = await core.submit(alice, make_msg(f"ord-{i}", "alice", "bob", f"msg-{i}"))
            assert ack["seq"] > prev_seq
            prev_seq = ack["seq"]

        await asyncio.wait_for(all_done.wait(), timeout=2.0)
        assert [m["seq"] for m in bob_inbox] == list(range(1, count + 1))
        assert [m["body"] for m in bob_inbox] == [f"msg-{i}" for i in range(1, count + 1)]
    finally:
        core.close()
    print("[PASS] 2. Strict sequence ordering")


async def test_offline_reconnect_and_sync_replay() -> None:
    """
    Mirrors the 1:30 Airplane-Mode demo:
    Bob sees seq 1, disconnects, misses 3 messages (+ 1 unrelated), reconnects,
    calls sync(last_seq=1) -> gets all 3 missed messages in order, zero loss.
    """
    core = MessagingCore()
    try:
        got_first = asyncio.Event()

        async def bob1_send(msg: dict) -> None:
            got_first.set()

        alice = core.connect("alice", lambda m: None)
        bob1 = core.connect("bob", bob1_send)

        ack1 = await core.submit(alice, make_msg("r-1", "alice", "bob", "before offline"))
        await asyncio.wait_for(got_first.wait(), timeout=2.0)
        last_seen_seq = ack1["seq"]

        # Bob turns on Airplane Mode (disconnects)
        core.disconnect(bob1)

        # Alice sends 3 messages to Bob + 1 unrelated message to Charlie
        await core.submit(alice, make_msg("r-2", "alice", "bob", "missed-1"))
        await core.submit(alice, make_msg("r-3", "alice", "charlie", "unrelated"))
        await core.submit(alice, make_msg("r-4", "alice", "bob", "missed-2"))
        await core.submit(alice, make_msg("r-5", "alice", "bob", "missed-3"))

        # Bob reconnects and syncs from last_seen_seq
        replayed: list[dict] = []
        got_all_missed = asyncio.Event()

        async def bob2_send(msg: dict) -> None:
            replayed.append(msg)
            if len(replayed) == 3:
                got_all_missed.set()

        bob2 = core.connect("bob", bob2_send)
        returned = await core.sync(bob2, last_seen_seq)
        await asyncio.wait_for(got_all_missed.wait(), timeout=2.0)

        assert len(returned) == 3
        assert [m["body"] for m in replayed] == ["missed-1", "missed-2", "missed-3"]
        assert replayed[0]["seq"] < replayed[1]["seq"] < replayed[2]["seq"]
    finally:
        core.close()
    print("[PASS] 3. Offline reconnect & ordered sync replay (no loss)")


async def test_graceful_disconnect_and_multi_device() -> None:
    """
    Mirrors the 2:30 Close-Tab demo + multi-device login:
    Closing one session drops active_connections by 1 while Bob's other device
    and Charlie continue receiving messages normally.
    """
    core = MessagingCore()
    try:
        bob_laptop_inbox: list[dict] = []
        charlie_inbox: list[dict] = []
        both_done = asyncio.Event()

        def check_done() -> None:
            if len(bob_laptop_inbox) == 1 and len(charlie_inbox) == 1:
                both_done.set()

        alice = core.connect("alice", lambda m: None)
        bob_phone = core.connect("bob", lambda m: None)
        bob_laptop = core.connect("bob", lambda m: (bob_laptop_inbox.append(m), check_done()))
        charlie = core.connect("charlie", lambda m: (charlie_inbox.append(m), check_done()))

        assert core.stats()["active_connections"] == 4

        # Close bob_phone (and confirm duplicate disconnect is a safe no-op)
        core.disconnect(bob_phone)
        core.disconnect(bob_phone)
        assert core.stats()["active_connections"] == 3

        await core.submit(alice, make_msg("gd-1", "alice", "bob", "still here?"))
        await core.submit(alice, make_msg("gd-2", "alice", "charlie", "hi charlie"))
        await asyncio.wait_for(both_done.wait(), timeout=2.0)

        assert bob_laptop_inbox[0]["body"] == "still here?"
        assert charlie_inbox[0]["body"] == "hi charlie"

        core.disconnect(bob_laptop)
        core.disconnect(charlie)
        core.disconnect(alice)
        assert core.stats()["active_connections"] == 0
    finally:
        core.close()
    print("[PASS] 4. Graceful single-session disconnect & multi-device safety")


async def test_fault_isolation_failed_send() -> None:
    """A broken socket throwing an exception never stops other clients."""
    core = MessagingCore()
    try:
        broken_hit = asyncio.Event()
        charlie_got = asyncio.Event()
        charlie_inbox: list[dict] = []

        async def broken_send(msg: dict) -> None:
            broken_hit.set()
            raise ConnectionResetError("Simulated broken WebSocket")

        async def healthy_send(msg: dict) -> None:
            charlie_inbox.append(msg)
            charlie_got.set()

        alice = core.connect("alice", lambda m: None)
        core.connect("bob", broken_send)
        core.connect("charlie", healthy_send)

        await core.submit(alice, make_msg("fi-1", "alice", "bob", "to broken"))
        await core.submit(alice, make_msg("fi-2", "alice", "charlie", "to healthy"))

        await asyncio.wait_for(broken_hit.wait(), timeout=2.0)
        await asyncio.wait_for(charlie_got.wait(), timeout=2.0)
        await asyncio.sleep(0.05)

        assert charlie_inbox[0]["body"] == "to healthy"
        assert core.stats()["active_connections"] == 2  # broken bob auto-removed
    finally:
        core.close()
    print("[PASS] 5. Fault isolation (failed send never stops other clients)")


async def test_non_blocking_slow_client() -> None:
    """A slow recipient (400ms delay) does not block delivery to a fast client."""
    core = MessagingCore()
    try:
        fast_delivered = asyncio.Event()

        async def slow_send(msg: dict) -> None:
            await asyncio.sleep(0.4)

        async def fast_send(msg: dict) -> None:
            fast_delivered.set()

        alice = core.connect("alice", lambda m: None)
        core.connect("slow_bob", slow_send)
        core.connect("fast_charlie", fast_send)

        t0 = time.perf_counter()
        await core.submit(alice, make_msg("nb-1", "alice", "slow_bob", "slow"))
        await core.submit(alice, make_msg("nb-2", "alice", "fast_charlie", "fast"))
        await asyncio.wait_for(fast_delivered.wait(), timeout=2.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        assert elapsed_ms < 200.0, f"fast client was blocked ({elapsed_ms:.1f} ms)"
    finally:
        core.close()
    print("[PASS] 6. Non-blocking delivery (slow client does not block fast client)")


async def test_concurrent_multi_client_delivery() -> None:
    """20 concurrent clients x 10 messages = 200 unique seqs, zero loss."""
    clients = 20
    msgs_per_client = 10
    expected_total = clients * msgs_per_client

    store = InMemoryStore()
    core = MessagingCore(store)
    try:
        received_seqs: list[int] = []
        hub_done = asyncio.Event()

        async def hub_send(msg: dict) -> None:
            received_seqs.append(msg["seq"])
            if len(received_seqs) == expected_total:
                hub_done.set()

        core.connect("hub", hub_send)

        async def client_worker(cid: int) -> list[int]:
            sender = core.connect(f"user_{cid}", lambda m: None)
            seqs: list[int] = []
            for i in range(msgs_per_client):
                ack = await core.submit(
                    sender,
                    make_msg(f"c{cid}-m{i}", f"user_{cid}", "hub", f"hello-{i}"),
                )
                seqs.append(ack["seq"])
            return seqs

        results = await asyncio.gather(*(client_worker(c) for c in range(clients)))
        await asyncio.wait_for(hub_done.wait(), timeout=5.0)

        acked_seqs = [seq for sublist in results for seq in sublist]
        assert len(store) == expected_total
        assert len(acked_seqs) == expected_total
        assert len(set(acked_seqs)) == expected_total
        assert len(received_seqs) == expected_total
    finally:
        core.close()
    print("[PASS] 7. Concurrent multi-client delivery (20 clients x 10 msgs = 200)")


async def test_live_stats_counters() -> None:
    """All 5 agreed stats keys update accurately on connect, submit, disconnect."""
    core = MessagingCore()
    try:
        alice = core.connect("alice", lambda m: None)
        bob = core.connect("bob", lambda m: None)

        await core.submit(alice, make_msg("st-1", "alice", "bob", "hello stats"))
        s = core.stats()

        assert s["active_connections"] == 2
        assert s["total_messages"] == 1
        assert s["total_bytes"] > 0
        assert s["messages_per_sec"] > 0.0
        assert s["avg_latency_ms"] >= 0.0

        core.disconnect(bob)
        assert core.stats()["active_connections"] == 1
    finally:
        core.close()
    print("[PASS] 8. Live stats() counters")


async def run_all_tests() -> None:
    await test_deduplication_no_duplicates()
    await test_strict_ordering()
    await test_offline_reconnect_and_sync_replay()
    await test_graceful_disconnect_and_multi_device()
    await test_fault_isolation_failed_send()
    await test_non_blocking_slow_client()
    await test_concurrent_multi_client_delivery()
    await test_live_stats_counters()
    print("\nALL PERSON 1 PYTHON CORE TESTS PASSED (8/8 suites)!")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
