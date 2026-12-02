/**
 * mock-socket.js - a FAKE server that lives inside the page, for testing
 * before Person 2's real server adapters exist.
 *
 * It has the same methods as a real WebSocket (send, close, onopen, onmessage,
 * onclose), so connection.js can use either one without changing.
 * What it does: when you send a "msg", it replies with an "ack", then sends
 * back an echo as if the recipient had answered.
 *
 * Turn it on by adding ?mock=1 to the page address.
 */
class MockSocket {
  constructor(url) {
    this.url = url;
    this.readyState = 0;     // 0 = connecting, 1 = open, 3 = closed (same numbers as a real WebSocket)
    this.nextSeq = 1;        // the fake server's counter for sequence numbers
    setTimeout(() => {       // pretend it takes 200 ms to connect
      this.readyState = 1;
      if (this.onopen) this.onopen();
    }, 200);
  }

  /** Called by connection.js when the client sends something. */
  send(text) {
    const msg = JSON.parse(text);
    if (msg.type !== 'msg') return;   // ignore "hello" for now

    // The server confirms receipt: an ack with the same id and a new seq.
    setTimeout(() => this.deliver({
      v: 1, type: 'ack', id: msg.id, from: 'server', to: null,
      seq: this.nextSeq++, ts: nowSeconds(), body: ''
    }), 100);

    // The "recipient" answers with an echo of what they were sent.
    setTimeout(() => this.deliver({
      v: 1, type: 'msg', id: uuid(), from: msg.to, to: msg.from,
      seq: this.nextSeq++, ts: nowSeconds(), body: 'echo: ' + msg.body
    }), 600);
  }

  close() {
    this.readyState = 3;
    if (this.onclose) this.onclose();
  }

  /** Hands a message to the client the way a real WebSocket would. */
  deliver(message) {
    if (this.onmessage) this.onmessage({ data: JSON.stringify(message) });
  }
}
