/**
 * connection.js - owns the connection to the server.
 *
 * It opens the WebSocket, says "hello", sends messages, and passes everything
 * that arrives to the rest of the app. It knows nothing about the screen;
 * app.js tells it what to do when something happens.
 */
class Connection {
  /**
   * @param {object}   options
   * @param {string}   options.url       server address, e.g. ws://192.168.1.5:8080/ws
   * @param {string}   options.user      this user's name
   * @param {boolean}  options.useMock   true = use the fake in-page server
   * @param {function} options.onStatus  called with a word like "connected"
   * @param {function} options.onMessage called with each message from the server
   */
  constructor({ url, user, useMock, onStatus, onMessage }) {
    this.url = url;
    this.user = user;
    this.useMock = useMock;
    this.onStatus = onStatus;
    this.onMessage = onMessage;
    this.socket = null;
    this.lastSeq = 0;    // highest seq number seen so far (used later to ask for missed messages)
  }

  /** Opens the connection and wires up what happens on each event. */
  connect() {
    this.onStatus('connecting...');
    this.socket = this.useMock ? new MockSocket(this.url) : new WebSocket(this.url);

    // The connection is open: introduce ourselves to the server.
    this.socket.onopen = () => {
      this.onStatus('connected');
      this.send(makeMessage('hello', this.user, null, '', this.lastSeq));
    };

    // Something arrived: turn the text back into an object and pass it on.
    this.socket.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.seq > this.lastSeq) this.lastSeq = msg.seq;
      this.onMessage(msg);
    };

    this.socket.onclose = () => this.onStatus('disconnected');
    this.socket.onerror = () => this.onStatus('connection error');
  }

  /**
   * Sends a message object to the server as JSON text.
   * Returns true if it was sent, false if the connection is not open.
   */
  send(msg) {
    if (!this.socket || this.socket.readyState !== 1) return false;
    this.socket.send(JSON.stringify(msg));
    return true;
  }
}
