/**
 * connection.js - owns the connection to the server.
 *
 * It opens the WebSocket, says "hello", asks for missed messages ("sync"),
 * sends messages, and passes everything that arrives to the rest of the app.
 * If the connection drops it reconnects by itself, waiting a little longer
 * after each failed try (1 s, 2 s, 4 s ... at most 10 s).
 *
 * It knows nothing about the screen; app.js tells it what to do when
 * something happens.
 */
// Names shown in the status bar for each protocol.
const PROTOCOL_NAMES = { ws: 'WebSocket', http: 'HTTP long-poll' };

class Connection {
  /**
   * @param {object}   options
   * @param {string}   options.url       server address, e.g. ws://192.168.1.5:8080/ws
   * @param {string}   options.user      this user's name
   * @param {boolean}  options.useMock   true = use the fake in-page server
   * @param {function} options.onStatus  called with (state, text); state is 'connected', 'connecting' or 'disconnected'
   * @param {function} options.onMessage called with each message from the server
   * @param {function} options.onOpen    called each time the connection opens (app.js resends the outbox here)
   */
  constructor({ url, httpBase, protocol, user, token, useMock, onStatus, onMessage, onOpen, onAuthFail }) {
    this.url = url;
    this.httpBase = httpBase;   // e.g. http://192.168.1.5:8080, used by the HTTP protocol
    this.protocol = protocol;   // 'ws' (WebSocket) or 'http' (long-polling)
    this.user = user;
    this.token = token || null;
    this.useMock = useMock;
    this.onStatus = onStatus;
    this.onMessage = onMessage;
    this.onOpen = onOpen;
    this.onAuthFail = onAuthFail;
    this.stopped = false;

    this.socket = null;
    this.attempts = 0;          // failed tries in a row, used to lengthen the wait
    this.retryTimer = null;     // the pending "try again" timer, if any

    // The highest sequence number of a chat message we have received. It is
    // saved so that, even after a page refresh, we can ask for only what we missed.
    this.lastSeqKey = 'lastSeq:' + user;
    this.lastSeq = Number(localStorage.getItem(this.lastSeqKey)) || 0;

    // Reconnect immediately when the phone gets its network back or the screen wakes up,
    // instead of waiting for the retry timer.
    this.onlineHandler = () => this.reconnectNow(true);
    this.visibleHandler = () => {
      if (document.visibilityState === 'visible') this.reconnectNow(false);
    };
    window.addEventListener('online', this.onlineHandler);
    document.addEventListener('visibilitychange', this.visibleHandler);
  }

  /** True if the connection is open and ready to send. */
  isOpen() {
    return this.socket !== null && this.socket.readyState === 1;
  }

  /** Opens a fresh connection and wires up what happens on each event. */
  connect() {
    if (this.stopped) return;
    clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.dropSocket();
    this.onStatus('connecting', 'connecting...');

    const socket = this.makeSocket();
    this.socket = socket;

    // The connection is open: introduce ourselves, resend what is unconfirmed, ask for what we missed.
    socket.onopen = () => {
      if (this.socket !== socket) return;      // an old socket we already replaced
      this.attempts = 0;
      this.onStatus('connected', 'connected via ' + PROTOCOL_NAMES[this.protocol]);
      const hello = makeMessage('hello', this.user, null, '', this.lastSeq);
      if (this.token) hello.token = this.token;
      this.send(hello);
      this.onOpen();
      this.send(makeMessage('sync', this.user, null, '', this.lastSeq));
    };

    // Something arrived: turn the text back into an object and pass it on.
    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (e) {
        console.warn('Ignored a message that is not valid JSON:', event.data);
        return;
      }
      if (msg.type === 'error' && /authentication/i.test(String(msg.body || ''))) {
        this.authFailed();
        return;
      }
      this.onMessage(msg);
      // Only chat messages move lastSeq. An ack carries the seq of MY message, and
      // counting it could make us skip a message someone else sent me before it.
      if (msg.type === 'msg' && msg.seq > this.lastSeq) {
        this.lastSeq = msg.seq;
        localStorage.setItem(this.lastSeqKey, String(this.lastSeq));
      }
    };

    socket.onclose = (event) => {
      if (event && event.code === 4001) {
        if (this.socket === socket) this.authFailed();
        return;
      }
      this.connectionLost(socket);
    };
    socket.onerror = () => this.connectionLost(socket);   // a failed connection fires both; the second is ignored
  }

  /** Creates the right kind of socket for the chosen protocol (real or fake server). */
  makeSocket() {
    if (this.protocol === 'http') {
      const fetchFn = this.useMock ? MockServer.fetch.bind(MockServer) : fetch.bind(window);
      return new HttpSocket(this.httpBase, this.user, this.lastSeq, fetchFn, this.token);
    }
    return this.useMock ? new MockSocket(this.url) : new WebSocket(this.url);
  }

  /** Switches protocol (the user picked the other one in the menu) and reconnects at once. */
  setProtocol(protocol) {
    if (protocol === this.protocol) return;
    this.protocol = protocol;
    this.attempts = 0;
    this.connect();
  }

  /** The connection closed or failed: forget it and plan another try. */
  connectionLost(socket) {
    if (this.socket !== socket) return;       // already handled, or an old socket
    this.socket = null;
    this.scheduleReconnect();
  }

  /** Plans the next try, waiting longer after each failure (1, 2, 4, 8, then 10 seconds). */
  scheduleReconnect() {
    if (this.retryTimer !== null) return;     // a try is already planned
    const delay = Math.min(1000 * Math.pow(2, this.attempts), 10000);
    this.attempts += 1;
    this.onStatus('disconnected', 'offline, retrying in ' + Math.round(delay / 1000) + 's');
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, delay);
  }

  /**
   * Called when the network returns or the screen wakes up.
   * If we are not connected, try right now. If we look connected, ask for missed
   * messages anyway: a phone that slept may have missed some while the socket looked fine.
   */
  reconnectNow(force) {
    if (this.stopped) return;
    if (force) {
      this.attempts = 0;
      this.connect();
      return;
    }
    if (this.socket !== null && this.socket.readyState === 0) return;   // already connecting
    if (this.isOpen()) {
      this.send(makeMessage('sync', this.user, null, '', this.lastSeq));
      return;
    }
    this.attempts = 0;
    this.connect();
  }

  /** Stop reconnecting after logout or an expired/rejected session. */
  authFailed() {
    if (this.stopped) return;
    this.stop();
    if (this.onAuthFail) this.onAuthFail();
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.dropSocket();
    window.removeEventListener('online', this.onlineHandler);
    document.removeEventListener('visibilitychange', this.visibleHandler);
  }

  /** Detaches and closes the current socket so its late events cannot confuse us. */
  dropSocket() {
    const old = this.socket;
    if (!old) return;
    this.socket = null;
    old.onopen = old.onmessage = old.onclose = old.onerror = null;
    try { old.close(); } catch (e) { /* already closed */ }
  }

  /**
   * Sends a message object to the server as JSON text.
   * Returns true if it was sent, false if the connection is not open.
   */
  send(msg) {
    if (!this.isOpen()) return false;
    this.socket.send(JSON.stringify(msg));
    return true;
  }
}
