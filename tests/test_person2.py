import asyncio
import json
import os
import tempfile
from aiohttp import web, ClientSession
from server.net.network import create_app, get_local_ip
from bench.load.load_test import run_benchmark


class MockCore:
    """In-memory stub simulating Person 1/3's Core engine for isolated testing."""

    def __init__(self):
        self.ws_clients: dict[str, web.WebSocketResponse] = {}
        self.inboxes: dict[str, list[dict]] = {}
        self.events: dict[str, asyncio.Event] = {}
        self.seq = 0

    async def register_ws(self, user: str, ws: web.WebSocketResponse) -> None:
        self.ws_clients[user] = ws

    async def unregister_ws(self, user: str, ws: web.WebSocketResponse) -> None:
        if self.ws_clients.get(user) is ws:
            del self.ws_clients[user]

    async def handle_message(self, sender: str, recipient: str, text: str) -> None:
        self.seq += 1
        record = {
            "seq": self.seq,
            "msg_id": f"m-{self.seq}",
            "from": sender,
            "to": recipient,
            "text": text,
        }
        self.inboxes.setdefault(recipient, []).append(record)

        # Push live over WebSocket if recipient is connected
        ws = self.ws_clients.get(recipient)
        if ws and not ws.closed:
            await ws.send_str(json.dumps({"type": "deliver", "message": record}))

        # Wake up any HTTP long-polling request waiting for this recipient
        ev = self.events.get(recipient)
        if ev:
            ev.set()

    async def handle_ack(self, user: str, msg_id: str) -> None:
        pass

    async def handle_sync(self, user: str, last_seq: int) -> list[dict]:
        return [m for m in self.inboxes.get(user, []) if m["seq"] > last_seq]

    async def wait_for_message(self, user: str) -> None:
        ev = asyncio.Event()
        self.events[user] = ev
        await ev.wait()


async def run_all_tests():
    core = MockCore()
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
            # 1. Test WebSocket hello + message delivery
            async with session.ws_connect(ws_url) as alice, session.ws_connect(ws_url) as bob:
                await alice.send_str(json.dumps({"type": "hello", "user": "alice"}))
                assert json.loads(await alice.receive_str())["type"] == "hello_ok"

                await bob.send_str(json.dumps({"type": "hello", "user": "bob"}))
                assert json.loads(await bob.receive_str())["type"] == "hello_ok"

                await alice.send_str(json.dumps({"type": "msg", "to": "bob", "text": "hi bob"}))
                delivered = json.loads(await bob.receive_str())
                assert delivered["type"] == "deliver"
                assert delivered["message"]["text"] == "hi bob"
            print("[PASS] 1. WebSocket hello & message delivery")

            # 2. Test Validation Error Frame on bad JSON / missing fields
            async with session.ws_connect(ws_url) as bad_client:
                await bad_client.send_str("{broken_json")
                err1 = json.loads(await bad_client.receive_str())
                assert err1["type"] == "error"

                await bad_client.send_str(json.dumps({"type": "msg", "to": "bob"}))
                err2 = json.loads(await bad_client.receive_str())
                assert err2["type"] == "error"
            print("[PASS] 2. Protocol validation & error frame handling")

            # 3. Test HTTP Long-Polling (/poll waits until /send arrives)
            async def delayed_send():
                await asyncio.sleep(0.15)
                async with session.post(
                    f"{base_url}/send",
                    data=json.dumps({"type": "msg", "from": "alice", "to": "charlie", "text": "via http"}),
                ) as resp:
                    assert resp.status == 200

            poll_task = asyncio.create_task(
                session.get(f"{base_url}/poll?user=charlie&last_seq=0&timeout=3")
            )
            await delayed_send()
            poll_resp = await poll_task
            poll_data = await poll_resp.json()
            assert poll_data["messages"][0]["text"] == "via http"
            print("[PASS] 3. HTTP POST /send & GET /poll long-polling")

        # 4. Test Network IP discovery
        ip = get_local_ip()
        assert isinstance(ip, str) and len(ip.split(".")) == 4
        print(f"[PASS] 4. Local IP detection ({ip})")

        # 5. Test Load Benchmark & CSV output
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "bench.csv")
            stats = await run_benchmark(
                base_url=base_url,
                num_clients=5,
                messages_per_client=3,
                output_csv=csv_path,
            )
            assert stats["total_messages"] == 15
            assert os.path.exists(csv_path)
        print(f"[PASS] 5. Load test & CSV export ({stats['throughput_msg_s']} msg/s)")

        print("\nALL PERSON 2 TESTS PASSED!")

    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(run_all_tests())