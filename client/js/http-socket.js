/**
 * http-socket.js - the second protocol: HTTP long-polling.
 *
 * It looks like a WebSocket from the outside (send, close, readyState, onopen,
 * onmessage, onclose, onerror), so connection.js can use it without changing.
 * Inside, it talks to the server with plain HTTP requests:
 *
 *   sending:   POST /send                          body: a "msg" frame      answer: an "ack" frame
 *   receiving: GET  /poll?user=..&since=..&timeout=..   answer: { type: "poll_res", messages: [...] }
 *
 * "Long-polling" means the server holds a /poll request open until a message
 * arrives (or the timeout runs out), then answers. The client immediately asks
 * again, so it always has one request waiting. Compared with a WebSocket there
 * is no permanent connection, so every message costs a whole HTTP request.
 */
const POLL_SECONDS = 20;   // how long the server may hold one /poll request open

class HttpSocket {
  /**
   * @param {string}   base     server address without a path, e.g. http://192.168.1.5:8080
   * @param {string}   user     this user's name
   * @param {number}   since    highest seq already received (we only ask for newer messages)
   * @param {function} fetchFn  the function that makes HTTP requests (the real fetch, or the fake server's)
   * @param {string} token      bearer token issued by /login or /register
   */
  constructor(base, user, since, fetchFn, token) {
    this.base = base;
    this.user = user;
    this.since = since;
    this.fetchFn = fetchFn;
    this.token = token || null;
    this.readyState = 0;           // 0 = connecting, 1 = open, 3 = closed (same numbers as a WebSocket)
    this.pollController = null;    // lets us cancel the /poll request that is waiting
    this.open();
  }

  /** Adds the bearer token to authenticated HTTP requests. */
  authHeaders(extra = {}) {
    return this.token
      ? Object.assign({}, extra, { Authorization: 'Bearer ' + this.token })
      : extra;
  }

  /** The address of one /poll request. */
  pollUrl(timeoutSeconds) {
    return this.base + '/poll?user=' + encodeURIComponent(this.user) +
           '&since=' + this.since + '&timeout=' + timeoutSeconds;
  }

  /**
   * "Connects": there is no real connection, so we check that the server answers
   * with one quick /poll (timeout 0). That also fetches anything we missed.
   */
  async open() {
    try {
      const response = await this.fetchFn(this.pollUrl(0), {
        headers: this.authHeaders(),
      });
      const data = await response.json();
      if (this.readyState === 3) return;
      if (!response.ok || data.type === 'error') {
        this.deliverAll([data]);
        this.fail();
        return;
      }
      this.readyState = 1;
      if (this.onopen) this.onopen();
      this.deliverAll(data.messages || []);
      this.loop();
    } catch (e) {
      this.fail();
    }
  }

  /** Keeps one long /poll request waiting at all times, and hands over what it brings back. */
  async loop() {
    while (this.readyState === 1) {
      const controller = new AbortController();
      this.pollController = controller;
      const startedAt = Date.now();
      try {
        const response = await this.fetchFn(this.pollUrl(POLL_SECONDS), {
          signal: controller.signal,
          headers: this.authHeaders(),
        });
        const data = await response.json();
        if (this.readyState !== 1) return;
        if (!response.ok || data.type === 'error') {
          this.deliverAll([data]);
          this.fail();
          return;
        }
        this.deliverAll(data.messages || []);   // do not hammer a server that says no
        // A server that answers at once with nothing would make this loop spin: slow it down.
        if (Date.now() - startedAt < 200) await sleep(200);
      } catch (e) {
        if (controller.signal.aborted && this.readyState === 1) continue;   // we cancelled it ourselves: ask again
        this.close();                                                       // network failure: Connection will reconnect
        return;
      }
    }
  }

  /** Called by connection.js with a JSON text, like WebSocket.send. */
  send(text) {
    const msg = JSON.parse(text);
    if (msg.type === 'msg') {
      this.post(msg);
    } else if (msg.type === 'sync') {
      // Ask for everything after msg.seq. If that differs from where we are, restart the waiting /poll.
      if (msg.seq !== this.since) {
        this.since = msg.seq;
        if (this.pollController) this.pollController.abort();
      }
    }
    // "hello" is not needed: every HTTP request names the user itself.
  }

  /** Sends one chat message with POST /send and hands over the server's answer (the ack). */
  async post(msg) {
    try {
      const response = await this.fetchFn(this.base + '/send', {
        method: 'POST',
        headers: this.authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(msg),
      });
      const reply = await response.json();
      if (this.readyState === 1) {
        this.deliverAll([reply]);
        if (response.status === 401 || response.status >= 500) this.fail();
      }
    } catch (e) {
      this.close();    // could not reach the server: Connection reconnects and resends the outbox
    }
  }

  /** Passes each message to onmessage, and moves "since" forward past chat messages. */
  deliverAll(messages) {
    for (const message of messages) {
      if (message.type === 'msg' && message.seq > this.since) this.since = message.seq;
      if (this.onmessage) this.onmessage({ data: JSON.stringify(message) });
    }
  }

  /** The server could not be reached. */
  fail() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    if (this.onerror) this.onerror();
    if (this.onclose) this.onclose();
  }

  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    if (this.pollController) this.pollController.abort();
    if (this.onclose) this.onclose();
  }
}
