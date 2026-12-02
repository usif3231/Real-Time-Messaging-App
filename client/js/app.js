/**
 * app.js - connects the page (index.html) to the connection (connection.js).
 *
 * It reads the settings, shows messages on screen, and sends a message when
 * the Send button is pressed.
 *
 * Open the page like this to test without a server:
 *   index.html?mock=1&user=alice
 */

// ---- Settings, read from the page address ----
const params = new URLSearchParams(location.search);
const user = params.get('user') || prompt('Your username?') || 'guest';
const useMock = params.has('mock');
// TODO: confirm the real address and path with Person 2.
const serverUrl = params.get('server') || 'ws://' + location.hostname + ':8080/ws';

// ---- The parts of the page we change ----
const statusEl = document.getElementById('status');
const logEl = document.getElementById('log');
const form = document.getElementById('send-form');
const toInput = document.getElementById('to');
const textInput = document.getElementById('text');

// Messages we sent that the server has not confirmed yet, looked up by message id.
const pending = {};

/** Adds one line to the message list and scrolls to it. */
function addLine(text, className) {
  const li = document.createElement('li');
  li.className = className;
  li.textContent = text;       // textContent (not innerHTML) so a message can never inject HTML
  logEl.appendChild(li);
  li.scrollIntoView();
  return li;
}

/** Decides what to do with each message that arrives from the server. */
function handleIncoming(msg) {
  if (msg.type === 'ack') {
    // The server confirmed one of our messages: change "sending" to "delivered".
    const item = pending[msg.id];
    if (item) {
      item.li.textContent = item.text + ' (delivered)';
      delete pending[msg.id];
    }
  } else if (msg.type === 'msg') {
    addLine(msg.from + ': ' + msg.body, 'theirs');
  } else if (msg.type === 'error') {
    addLine('Error: ' + msg.body, 'error');
  }
}

const connection = new Connection({
  url: serverUrl,
  user: user,
  useMock: useMock,
  onStatus: (state) => { statusEl.textContent = user + ': ' + state; },
  onMessage: handleIncoming,
});

// When Send is pressed: build the message, show it as "sending", and send it.
form.addEventListener('submit', (event) => {
  event.preventDefault();      // stop the browser from reloading the page
  const to = toInput.value.trim();
  const body = textInput.value.trim();
  if (!to || !body) return;

  const msg = makeMessage('msg', user, to, body);
  const text = 'me to ' + to + ': ' + body;
  const li = addLine(text + ' (sending...)', 'mine');
  pending[msg.id] = { li: li, text: text };

  if (!connection.send(msg)) {
    // Not connected. Later this will go into the outbox and be resent automatically.
    li.textContent = text + ' (not sent: offline)';
    delete pending[msg.id];
  }
  textInput.value = '';
});

connection.connect();
