"""Unit & integration tests for Person 2 adapters, network serving, and benchmarks."""

import asyncio
import inspect
import json
import os
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from typing import Any
from aiohttp import web, ClientSession
from server.net.network import create_app, get_local_ip
from server.protocols.base import CoreBackendInterface
from bench.load.load_test import run_benchmark


def p3_frame(ftype: str, sender: str, to: str | None = None, body: str = "", seq: int = 0, msg_id: str | None = None) -> dict:
    """Build a frame in Person 3's exact client format."""
    return {
        "v": 1, "type": ftype, "id": msg_id or str(uuid.uuid4()),
        "from": sender, "to": to, "seq": seq, "ts": int(time.time()), "body": body,
    }


@dataclass(eq=False)
class MockSession:
    user: str
    send_fn: Any
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __hash__(self) -> int:
        return hash(self.session_id)


class MockCore:
    """Minimal in-memory stub matching Person 1's Section 4 Core API."""

    def __init__(self):
        self.sessions: dict[str, MockSession] = {}
        self.by_user: dict[str, set[MockSession]] = {}
        self.messages: list[dict[str, Any]] = []
        self.seen_ids: dict[str, int] = {}
        self.seq = 0

    def connect(self, user: str, send_fn) -> MockSession:
        s = MockSession(user=user, send_fn=send_fn)
        self.sessions[s.session_id] = s
        self.by_user.setdefault(user, set()).add(s)
        return s

    def disconnect(self, session: MockSession | None) -> None:
        if session and session.session_id in self.sessions:
            del self.sessions[session.session_id]
            self.by_user.get(session.user, set()).discard(session)

    async def _push(self, session: MockSession, payload: dict[str, Any]) -> None:
        res = session.send_fn(payload)
        if inspect.isawaitable(res):
            await res

    def _ack(self, msg_id: str, seq: int) -> dict[str, Any]:
        return {"v": 1, "type": "ack", "id": msg_id, "from": "server", "to": None, "seq": seq, "ts": int(time.time()), "body": ""}

    async def submit(self, session: MockSession, msg: dict[str, Any]) -> dict[str, Any]:
        msg_id = msg["id"]
        if msg_id in self.seen_ids:
            return self._ack(msg_id, self.seen_ids[msg_id])

        self.seq += 1
        stored = {**msg, "seq": self.seq, "from": msg.get("from") or session.user}
        self.seen_ids[msg_id] = self.seq
        self.messages.append(stored)

        for target in list(self.by_user.get(stored["to"], ())):
            asyncio.create_task(self._push(target, dict(stored)))
        return self._ack(msg_id, self.seq)

    async def sync(self, session: MockSession, last_seq: int) -> list[dict[str, Any]]:
        missed = [dict(m) for m in self.messages if m["seq"] > last_seq and session.user in (m["to"], m["from"])]
        for m in missed:
            asyncio.create_task(self._push(session, dict(m)))
        return missed

    def stats(self) -> dict[str, Any]:
        return {"active_connections": len(self.sessions), "messages_per_sec": 0.0, "total_messages": len(self.messages), "total_bytes": 0, "avg_latency_ms": 0.0}


async def run_all_tests():
    core = MockCore()
    assert isinstance(core, CoreBackendInterface)

    app = create_app(core)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()

    port = site._server.sockets[0].getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    ws_url = f"ws://127.0.0.1:{port}/ws"

    try:
        async with ClientSession() as session:
            # 1. WS hello ('from'), msg delivery, sender ack, and deduplication
            async with session.ws_connect(ws_url) as alice, session.ws_connect(ws_url) as bob:
                await alice.send_str(json.dumps(p3_frame("hello", "alice")))
                assert json.loads(await alice.receive_str())["type"] == "hello_ok"
                await bob.send_str(json.dumps(p3_frame("hello", "bob")))
                assert json.loads(await bob.receive_str())["type"] == "hello_ok"

                msg = p3_frame("msg", "alice", "bob", "hi bob")
                await alice.send_str(json.dumps(msg))

                ack = json.loads(await alice.receive_str())
                assert ack["type"] == "ack" and ack["id"] == msg["id"] and ack["seq"] == 1

                delivered = json.loads(await bob.receive_str())
                assert delivered["type"] == "msg" and delivered["id"] == msg["id"] and delivered["body"] == "hi bob"

                # Resending same id returns same seq (deduplicated)
                await alice.send_str(json.dumps(msg))
                dup_ack = json.loads(await alice.receive_str())
                assert dup_ack["type"] == "ack" and dup_ack["seq"] == 1
            print("[PASS] 1. Person 3 WS hello, msg delivery, sender ack & dedupe")

            # 2. Offline message via HTTP + WS reconnect sync ('seq') replays raw 'msg' frames
            offline = p3_frame("msg", "alice", "bob", "missed while offline")
            async with session.post(f"{base_url}/send", json=offline) as resp:
                assert resp.status == 200
                http_ack = await resp.json()
                assert http_ack["type"] == "ack" and http_ack["id"] == offline["id"] and http_ack["seq"] == 2

            async with session.ws_connect(ws_url) as bob2:
                await bob2.send_str(json.dumps(p3_frame("hello", "bob", seq=1)))
                assert json.loads(await bob2.receive_str())["type"] == "hello_ok"
                await bob2.send_str(json.dumps(p3_frame("sync", "bob", seq=1)))
                replayed = json.loads(await bob2.receive_str())
                assert replayed["type"] == "msg" and replayed["id"] == offline["id"] and replayed["seq"] == 2
            print("[PASS] 2. Person 3 WS sync ('seq') replays individual 'msg' frames")

            # 3. Validation error frames include 'body'
            async with session.ws_connect(ws_url) as bad:
                await bad.send_str("{broken_json")
                err1 = json.loads(await bad.receive_str())
                assert err1["type"] == "error" and err1["body"]

                await bad.send_str(json.dumps({"type": "msg", "to": "bob"}))
                err2 = json.loads(await bad.receive_str())
                assert err2["type"] == "error" and err2["body"]
            print("[PASS] 3. Protocol validation & error frame handling")

            # 4. HTTP POST /send (returns ack) & GET /poll (?since= and ?last_seq=)
            http_msg = p3_frame("msg", "alice", "charlie", "via http")

            async def delayed_send():
                await asyncio.sleep(0.15)
                async with session.post(f"{base_url}/send", json=http_msg) as resp:
                    assert resp.status == 200 and (await resp.json())["type"] == "ack"

            poll_task = asyncio.create_task(session.get(f"{base_url}/poll?user=charlie&since=0&timeout=3"))
            await delayed_send()
            poll_data = await (await poll_task).json()
            assert poll_data["type"] == "poll_res" and poll_data["messages"][0]["body"] == "via http"

            async with session.get(f"{base_url}/poll?user=charlie&last_seq=0&timeout=1") as alias_resp:
                assert (await alias_resp.json())["messages"][0]["id"] == http_msg["id"]
            print("[PASS] 4. HTTP POST /send (ack) & GET /poll (?since= and ?last_seq=)")

            # 5. Static client serving (QR code URL)
            for path in ("/", "/style.css", "/js/app.js", "/js/connection.js"):
                async with session.get(f"{base_url}{path}") as r:
                    assert r.status == 200
            print("[PASS] 5. Static client file serving (/, /style.css, /js/*)")

        # 6. Local IP detection
        ip = get_local_ip()
        assert isinstance(ip, str) and len(ip.split(".")) == 4
        print(f"[PASS] 6. Local IP detection ({ip})")

        # 7. Load benchmark (WS & HTTP) + CSV export
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "bench.csv")
            ws_stats = await run_benchmark(base_url, 5, 3, csv_path, protocol="ws")
            http_stats = await run_benchmark(base_url, 5, 3, csv_path, protocol="http")
            assert ws_stats["total_messages"] == 15 and http_stats["total_messages"] == 15
            assert os.path.exists(csv_path)
        print(f"[PASS] 7. Load test & CSV export (WS: {ws_stats['throughput_msg_s']} msg/s, HTTP: {http_stats['throughput_msg_s']} msg/s)")
        print("\nALL PERSON 2 TESTS PASSED!")

    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(run_all_tests())
