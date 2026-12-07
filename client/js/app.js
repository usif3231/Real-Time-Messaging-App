/**
 * app.js - connects the page (index.html) to the connection (connection.js),
 * the stored conversations (chatlog.js), the outbox (outbox.js) and the
 * round-trip timer (rtt.js).
 *
 * It asks for a username, draws the contact bar and the open conversation,
 * and sends a message when the Send button is pressed.
 *
 * Open the page like this to test without a server:
 *   index.html?mock=1&user=alice
 */

// ---- Settings, read from the page address ----
const params = new URLSearchParams(location.search);
const useMock = params.has('mock');
// TODO: confirm the real address and path with Person 2.
const serverUrl = params.get('server') || 'ws://' + location.hostname + ':8080/ws';
const httpBase = params.get('http') || 'http://' + location.hostname + ':8080';
// Which protocol to use: chosen in the menu, remembered, or ?protocol=http in the address.
let protocol = params.get('protocol') || localStorage.getItem('protocol') || 'ws';
if (protocol !== 'http') protocol = 'ws';

// ---- The parts of the page we change ----
const loginEl = document.getElementById('login');
const loginForm = document.getElementById('login-form');
const loginName = document.getElementById('login-name');
const statusEl = document.getElementById('status');
const statusTextEl = document.getElementById('status-text');
const rttEl = document.getElementById('rtt');
const protocolSelect = document.getElementById('protocol');
const devTools = document.getElementById('dev-tools');
const offlineButton = document.getElementById('dev-offline');
const bobButton = document.getElementById('dev-bob');
const contactsEl = document.getElementById('contacts');
const newChatForm = document.getElementById('new-chat-form');
const newNameInput = document.getElementById('new-name');
const logEl = document.getElementById('log');
const sendForm = document.getElementById('send-form');
const textInput = document.getElementById('text');
const sendButton = sendForm.querySelector('button');

// ---- State. These are filled in by start() once we know the username ----
let user = null;
let chatLog = null;      // all conversations
let outbox = null;       // my messages that are not confirmed yet
let connection = null;
let current = null;      // name of the person whose chat is open (null = none yet)
const rtt = new RttTracker();

// The words shown after each of my messages, depending on its status.
const STATUS_WORDS = {
  queued: ' (waiting for connection...)',
  sending: ' (sending...)',
  delivered: ' (delivered)',
};

/** Shows the connection state in the top bar. The colour comes from the state's CSS class. */
function showStatus(state, text) {
  statusEl.className = state;
  statusTextEl.textContent = user + ': ' + text;
}

/** Redraws the contact bar: one button per conversation. */
function renderContacts() {
  contactsEl.textContent = '';
  for (const peer of chatLog.peers()) {
    const button = document.createElement('button');
    const unread = chatLog.unread(peer);
    button.textContent = unread > 0 ? peer + ' (' + unread + ')' : peer;
    if (peer === current) button.classList.add('active');
    if (unread > 0) button.classList.add('unread');
    button.addEventListener('click', () => openChat(peer));
    contactsEl.appendChild(button);
  }
}

/** Redraws the message list for the open conversation. */
function renderLog() {
  logEl.textContent = '';
  if (current === null) {
    addLine('Type a name above and press Start to begin a chat.', 'hint');
    return;
  }
  for (const entry of chatLog.messages(current)) {
    if (entry.status === 'error') {
      addLine(entry.text, 'error');
    } else if (entry.mine) {
      // Messages not yet confirmed are shown faded, so you can see what is still waiting.
      addLine(entry.text + (STATUS_WORDS[entry.status] || ''),
              entry.status === 'delivered' ? 'mine' : 'mine pending');
    } else {
      addLine(entry.text, 'theirs');
    }
  }
  // A brand-new chat has no messages yet, so only scroll if there is a last one.
  if (logEl.lastElementChild) logEl.lastElementChild.scrollIntoView();
}

/** Adds one line to the message list. */
function addLine(text, className) {
  const li = document.createElement('li');
  li.className = className;
  li.textContent = text;       // textContent (not innerHTML) so a message can never inject HTML
  logEl.appendChild(li);
}

/** Opens the conversation with this person and shows it. */
function openChat(peer) {
  current = peer;
  chatLog.open(peer);
  chatLog.markRead(peer);
  textInput.disabled = false;
  sendButton.disabled = false;
  textInput.placeholder = 'Message ' + peer;
  renderContacts();
  renderLog();
}

/** Decides what to do with each message that arrives from the server. */
function handleIncoming(msg) {
  if (msg.type === 'ack') {
    // The server confirmed one of my messages: it no longer needs to wait in the outbox.
    outbox.remove(msg.id);
    const entry = chatLog.setStatus(msg.id, 'delivered');
    if (rtt.finish(msg.id) !== null) rttEl.textContent = rtt.summary();
    if (entry && entry.peer === current) renderLog();
  } else if (msg.type === 'msg') {
    if (chatLog.has(msg.id)) return;           // already seen this message: ignore the repeat
    const peer = msg.from;
    chatLog.add({ id: msg.id, peer: peer, mine: false, text: msg.body, status: 'received' });
    if (peer === current) {
      renderLog();
    } else {
      chatLog.addUnread(peer);                 // they wrote while another chat is open
    }
    renderContacts();
  } else if (msg.type === 'error') {
    if (current !== null) {
      chatLog.add({ id: uuid(), peer: current, mine: false, text: 'Error: ' + msg.body, status: 'error' });
      renderLog();
    }
  }
}

/** Called every time the connection opens: send again everything the server has not confirmed. */
function resendOutbox() {
  for (const msg of outbox.all()) {
    rtt.cancel(msg.id);                        // its time would include the wait, so do not measure it
    if (connection.send(msg)) chatLog.setStatus(msg.id, 'sending');
  }
  if (current !== null) renderLog();
}

/** Starts the app for this username: loads saved chats and outbox, then connects. */
function start(name) {
  user = name;
  loginEl.style.display = 'none';
  chatLog = new ChatLog('chat:' + user);
  outbox = new Outbox(user);
  if (useMock) MockServer.load(user);

  connection = new Connection({
    url: serverUrl,
    httpBase: httpBase,
    protocol: protocol,
    user: user,
    useMock: useMock,
    onStatus: showStatus,
    onMessage: handleIncoming,
    onOpen: resendOutbox,
  });

  renderContacts();
  renderLog();
  connection.connect();
}

// "Start" pressed: open a conversation with the name that was typed.
newChatForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const name = newNameInput.value.trim();
  if (!name || name === user) return;
  newNameInput.value = '';
  openChat(name);
});

// "Send" pressed: save the message in the outbox, show it, and send it if we are connected.
sendForm.addEventListener('submit', (event) => {
  event.preventDefault();      // stop the browser from reloading the page
  const body = textInput.value.trim();
  if (current === null || !body) return;

  const msg = makeMessage('msg', user, current, body);
  chatLog.add({ id: msg.id, peer: current, mine: true, text: body, status: 'queued' });
  outbox.add(msg);             // stays here until its ack arrives, even if the page is refreshed
  if (connection.send(msg)) {
    chatLog.setStatus(msg.id, 'sending');
    rtt.start(msg.id);
  }
  textInput.value = '';
  renderLog();
});

// Protocol menu: show the current choice, and switch when the user picks the other one.
protocolSelect.value = protocol;
protocolSelect.addEventListener('change', () => {
  protocol = protocolSelect.value;
  localStorage.setItem('protocol', protocol);
  rtt.reset();                       // times from the old protocol must not mix with the new ones
  rttEl.textContent = '';
  if (connection) connection.setProtocol(protocol);
});

// "Join" pressed on the username screen.
loginForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const name = loginName.value.trim();
  if (!name) return;
  localStorage.setItem('lastUser', name);
  start(name);
});

// Test buttons, only shown with ?mock=1: simulate the network dropping and a friend writing.
if (useMock) {
  devTools.hidden = false;
  offlineButton.addEventListener('click', () => {
    const goOffline = !MockServer.offline;
    MockServer.setOffline(goOffline);
    offlineButton.textContent = goOffline ? 'Go online' : 'Go offline';
    // Coming back online: fire the same event a phone's browser fires, so we reconnect right away.
    if (!goOffline) window.dispatchEvent(new Event('online'));
  });
  bobButton.addEventListener('click', () => {
    MockServer.push('bob', user, 'hi from bob at ' + new Date().toLocaleTimeString());
  });
}

// Begin: take the username from the address (?user=alice) or ask for it.
const userFromAddress = params.get('user');
if (userFromAddress) {
  start(userFromAddress);
} else {
  loginName.value = localStorage.getItem('lastUser') || '';
  loginName.focus();
}
