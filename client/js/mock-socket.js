/**
 * mock-socket.js - a FAKE server that lives inside the page, for testing
 * before Person 2's real server adapters exist.
 *
 * It behaves like the real server is supposed to:
 *   - it gives every new message a sequence number and replies with an ack
 *   - it ignores a message id it has already seen (but acks it again)
 *   - it keeps messages for the user while they are offline
 *   - when the client sends "sync", it replays everything after that seq
 *
 * It has the same methods as a real WebSocket (send, close, onopen, onmessage,
 * onclose), so connection.js can use either one without changing. For the HTTP
 * protocol, MockServer.fetch() plays the part of the server.
 *
 * Turn it on by adding ?mock=1 to the page address. It is meant for ONE user
 * per browser tab. Its memory is saved in localStorage so a page refresh does
 * not make the fake server forget everything.
 */
const MockServer = {
  offline: false,   // true = pretend the network is down
  nextSeq: 1,       // the next sequence number to hand out
  seen: {},         // message id -> seq it was given, so repeats are not stored twice
  mailbox: [],      // messages addressed to the user, kept even while they are offline
  sockets: [],      // fake connections that are open right now
  storageKey: null,

  /** Loads the saved memory for this user (call once, before connecting). */
  load(user) {
    this.storageKey = 'mockServer:' + user;
    try {
      const saved = JSON.parse(localStorage.getItem(this.storageKey));
      if (saved) {
        this.nextSeq = saved.nextSeq;
        this.seen = saved.seen;
        this.mailbox = saved.mailbox;
      }
    } catch (e) {
      // Unreadable: start with a fresh fake server.
    }
  },

  save() {
    if (!this.storageKey) return;
    localStorage.setItem(this.storageKey, JSON.stringify(
      { nextSeq: this.nextSeq, seen: this.seen, mailbox: this.mailbox }));
  },

  /** Pretend the network goes down (true) or comes back (false). */
  setOffline(flag) {
    this.offline = flag;
    if (flag) {
      for (const socket of this.sockets.slice()) socket.close();   // drop every open connection
    }
  },

  /** Stores a message for the user, and delivers it right away if a connection is open. */
  push(from, to, body) {
    const msg = {
      v: 1, type: 'msg', id: uuid(), from: from, to: to,
      seq: this.nextSeq++, ts: nowSeconds(), body: body
    };
    this.mailbox.push(msg);
    this.save();
    for (const socket of this.sockets) socket.deliver(msg);
  },

  /**
   * Stores a message from the client and returns its seq. A message id we have
   * already stored is not stored again: the old seq is returned instead.
   */
  store(msg) {
    if (msg.id in this.seen) return this.seen[msg.id];
    const seq = this.nextSeq++;
    this.seen[msg.id] = seq;
    this.save();
    // The "recipient" answers with an echo of what they were sent.
    setTimeout(() => this.push(msg.to, msg.from, 'echo: ' + msg.body), 600);
    return seq;
  },

  /**
   * A fake version of fetch() for the HTTP protocol (used by http-socket.js).
   * It understands POST /send and GET /poll, like the real server.
   */
  async fetch(url, options = {}) {
    const offlineError = () => new TypeError('Failed to fetch (the fake network is offline)');
    const aborted = () => new DOMException('The request was cancelled', 'AbortError');
    const answer = (body) => ({ ok: true, json: async () => body });

    if (this.offline) throw offlineError();
    const address = new URL(url, 'http://mock');

    if (address.pathname === '/send') {
      const msg = JSON.parse(options.body);
      const seq = this.store(msg);
      await sleep(100);
      if (this.offline) throw offlineError();
      return answer({ v: 1, type: 'ack', id: msg.id, from: 'server', to: null,
                      seq: seq, ts: nowSeconds(), body: '' });
    }

    if (address.pathname === '/poll') {
      const since = Number(address.searchParams.get('since'));
      const deadline = Date.now() + Math.min(Number(address.searchParams.get('timeout')), 20) * 1000;
      while (true) {
        if (this.offline) throw offlineError();
        if (options.signal && options.signal.aborted) throw aborted();
        const messages = this.mailbox.filter((m) => m.seq > since);
        if (messages.length > 0 || Date.now() >= deadline) {
          return answer({ v: 1, type: 'poll_res', messages: messages });
        }
        await sleep(50);   // hold the request open, checking for new mail
      }
    }

    return answer({ v: 1, type: 'error', id: uuid(), from: 'server', to: null, seq: 0,
                    ts: nowSeconds(), body: 'unknown path', reason: 'unknown path' });
  },
};

class MockSocket {
  constructor(url) {
    this.url = url;
    this.readyState = 0;     // 0 = connecting, 1 = open, 3 = closed (same numbers as a real WebSocket)
    setTimeout(() => {       // pretend it takes 200 ms to connect
      if (MockServer.offline) {
        this.readyState = 3;                       // the network is down: the connection fails
        if (this.onerror) this.onerror();
        if (this.onclose) this.onclose();
        return;
      }
      this.readyState = 1;
      MockServer.sockets.push(this);
      if (this.onopen) this.onopen();
    }, 200);
  }

  /** Called by connection.js when the client sends something. */
  send(text) {
    const msg = JSON.parse(text);

    if (msg.type === 'sync') {
      // Replay everything the client has not seen yet, oldest first.
      for (const stored of MockServer.mailbox) {
        if (stored.seq > msg.seq) this.deliver(stored);
      }
      return;
    }
    if (msg.type !== 'msg') return;   // "hello" needs no reply here

    // store() gives a new message the next seq, or its old seq if this id was already stored.
    this.ack(msg.id, MockServer.store(msg));
  }

  /** Sends an ack to the client after a short delay, like a real network would. */
  ack(id, seq) {
    setTimeout(() => this.deliver({
      v: 1, type: 'ack', id: id, from: 'server', to: null,
      seq: seq, ts: nowSeconds(), body: ''
    }), 100);
  }

  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    MockServer.sockets = MockServer.sockets.filter((s) => s !== this);
    if (this.onclose) this.onclose();
  }

  /** Hands a message to the client the way a real WebSocket would (only while open). */
  deliver(message) {
    if (this.readyState !== 1 || !this.onmessage) return;
    this.onmessage({ data: JSON.stringify(message) });
  }
}
