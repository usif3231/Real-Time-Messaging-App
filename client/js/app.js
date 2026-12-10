/**
 * app.js - joins the login screen, chat UI, local history and transport protocols.
 */
const params = new URLSearchParams(location.search);
const useMock = params.has('mock');
const serverUrl = params.get('server') || ('ws://' + location.host + '/ws');
const httpBase = (params.get('http') || location.origin).replace(/\/+$/, '');
let protocol = params.get('protocol') || localStorage.getItem('protocol') || 'ws';
if (protocol !== 'http') protocol = 'ws';

const loginEl = document.getElementById('login');
const loginForm = document.getElementById('login-form');
const loginName = document.getElementById('login-name');
const loginPassword = document.getElementById('login-password');
const loginError = document.getElementById('login-error');
const loginTitle = document.getElementById('login-title');
const loginSubmit = document.getElementById('login-submit');
const registerButton = document.getElementById('register-button');
const logoutButton = document.getElementById('logout');
const noticeEl = document.getElementById('notice');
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

let user = null;
let token = null;
let chatLog = null;
let outbox = null;
let connection = null;
let current = null;
let authMode = 'login';
const SESSION_KEY = 'chatSession';
const rtt = new RttTracker();

const STATUS_WORDS = {
  queued: ' (waiting for connection...)',
  sending: ' (sending...)',
  delivered: ' (delivered)',
};

function showStatus(state, text) {
  statusEl.className = state;
  statusTextEl.textContent = (user ? user + ': ' : '') + text;
}

function showNotice(message) {
  noticeEl.textContent = message || '';
  noticeEl.hidden = !message;
}

function showLogin(message) {
  authMode = 'login';
  loginTitle.textContent = 'Welcome to the chat';
  loginSubmit.textContent = 'Log in';
  registerButton.textContent = 'Create account';
  loginPassword.autocomplete = 'current-password';
  loginEl.style.display = 'flex';
  logoutButton.hidden = true;
  loginError.textContent = message || '';
  loginPassword.value = '';
  loginPassword.focus();
}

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
      addLine(entry.text + (STATUS_WORDS[entry.status] || ''),
        entry.status === 'delivered' ? 'mine' : 'mine pending');
    } else {
      addLine(entry.text, 'theirs');
    }
  }
  if (logEl.lastElementChild) logEl.lastElementChild.scrollIntoView();
}

function addLine(text, className) {
  const li = document.createElement('li');
  li.className = className;
  li.textContent = text;
  logEl.appendChild(li);
}

function openChat(peer) {
  current = peer;
  chatLog.open(peer);
  chatLog.markRead(peer);
  textInput.disabled = false;
  sendButton.disabled = false;
  textInput.placeholder = 'Message ' + peer + ' (Enter to send, Shift+Enter for a new line)';
  renderContacts();
  renderLog();
}

function handleIncoming(msg) {
  if (msg.type === 'ack') {
    outbox.remove(msg.id);
    const entry = chatLog.setStatus(msg.id, 'delivered');
    if (rtt.finish(msg.id) !== null) rttEl.textContent = rtt.summary();
    if (entry && entry.peer === current) renderLog();
  } else if (msg.type === 'msg') {
    if (chatLog.has(msg.id)) return;
    // The server replays a user's own messages to their other devices.
    // Such a message belongs in the conversation with its recipient, not a chat with yourself.
    const mine = msg.from === user;
    const peer = mine ? msg.to : msg.from;
    if (typeof peer !== 'string' || !peer || peer === user) return;
    chatLog.add({
      id: msg.id,
      peer: peer,
      mine: mine,
      text: msg.body,
      status: mine ? 'delivered' : 'received',
    });
    if (peer === current) {
      renderLog();
      if (!mine) chatLog.markRead(peer);
    } else if (!mine) {
      chatLog.addUnread(peer);
    }
    renderContacts();
  } else if (msg.type === 'error') {
    const message = String(msg.body || 'The server returned an error.');
    if (/authentication/i.test(message)) {
      if (connection) connection.authFailed();
      return;
    }
    showNotice(message);
    if (current !== null) {
      chatLog.add({ id: uuid(), peer: current, mine: false, text: 'Error: ' + message, status: 'error' });
      renderLog();
    }
  }
}

function resendOutbox() {
  for (const msg of outbox.all()) {
    rtt.cancel(msg.id);
    if (connection.send(msg)) chatLog.setStatus(msg.id, 'sending');
  }
  if (current !== null) renderLog();
}

function start(name, sessionToken) {
  user = name;
  token = sessionToken || null;
  loginEl.style.display = 'none';
  logoutButton.hidden = useMock;
  showNotice('');
  chatLog = new ChatLog('chat:' + user);
  outbox = new Outbox(user);
  if (useMock) MockServer.load(user);

  connection = new Connection({
    url: serverUrl,
    httpBase: httpBase,
    protocol: protocol,
    user: user,
    token: token,
    useMock: useMock,
    onStatus: showStatus,
    onMessage: handleIncoming,
    onOpen: resendOutbox,
    onAuthFail: () => {
      localStorage.removeItem(SESSION_KEY);
      connection = null;
      user = null;
      token = null;
      current = null;
      showNotice('');
      showLogin('Your session expired or was rejected. Please log in again.');
      showStatus('disconnected', 'login required');
    },
  });

  renderContacts();
  renderLog();
  connection.connect();
}

async function authenticate(mode) {
  const name = loginName.value.trim();
  const password = loginPassword.value;
  if (!name || !password) {
    loginError.textContent = 'Enter both a username and password.';
    return;
  }
  loginSubmit.disabled = true;
  registerButton.disabled = true;
  loginError.textContent = '';
  try {
    const response = await fetch(httpBase + (mode === 'register' ? '/register' : '/login'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: name, password: password }),
    });
    const data = await response.json();
    if (!response.ok || !data.ok || !data.token || !data.user) {
      loginError.textContent = data.body || data.message || 'Unable to authenticate.';
      return;
    }
    const session = { user: data.user, token: data.token };
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    localStorage.setItem('lastUser', data.user);
    start(session.user, session.token);
  } catch (error) {
    loginError.textContent = 'Could not reach the server. Check the Wi-Fi connection and try again.';
  } finally {
    loginSubmit.disabled = false;
    registerButton.disabled = false;
  }
}

loginForm.addEventListener('submit', (event) => {
  event.preventDefault();
  if (useMock) {
    const name = loginName.value.trim();
    if (!name) return;
    localStorage.setItem('lastUser', name);
    start(name, null);
  } else {
    authenticate(authMode);
  }
});

registerButton.addEventListener('click', () => {
  authMode = authMode === 'login' ? 'register' : 'login';
  loginTitle.textContent = authMode === 'register' ? 'Create an account' : 'Welcome to the chat';
  loginSubmit.textContent = authMode === 'register' ? 'Register' : 'Log in';
  registerButton.textContent = authMode === 'register' ? 'Back to log in' : 'Create account';
  loginPassword.autocomplete = authMode === 'register' ? 'new-password' : 'current-password';
  loginError.textContent = '';
});

logoutButton.addEventListener('click', () => {
  if (connection) connection.stop();
  connection = null;
  localStorage.removeItem(SESSION_KEY);
  user = null;
  token = null;
  current = null;
  chatLog = null;
  outbox = null;
  contactsEl.textContent = '';
  logEl.textContent = '';
  textInput.value = '';
  textInput.disabled = true;
  sendButton.disabled = true;
  showStatus('disconnected', 'logged out');
  showLogin('');
});

newChatForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const name = newNameInput.value.trim();
  if (!name || name === user) return;
  newNameInput.value = '';
  openChat(name);
});

sendForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const body = textInput.value; // Do not trim: whitespace and line breaks are message content.
  if (current === null || body.length === 0) return;

  const msg = makeMessage('msg', user, current, body);
  chatLog.add({ id: msg.id, peer: current, mine: true, text: body, status: 'queued' });
  outbox.add(msg);
  if (connection.send(msg)) {
    chatLog.setStatus(msg.id, 'sending');
    rtt.start(msg.id);
  }
  textInput.value = '';
  renderLog();
});

textInput.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    sendForm.requestSubmit();
  }
});

protocolSelect.value = protocol;
protocolSelect.addEventListener('change', () => {
  protocol = protocolSelect.value;
  localStorage.setItem('protocol', protocol);
  rtt.reset();
  rttEl.textContent = '';
  if (connection) connection.setProtocol(protocol);
});

if (useMock) {
  devTools.hidden = false;
  loginPassword.hidden = true;
  loginPassword.required = false;
  loginPassword.placeholder = 'Password not needed in mock mode';
  registerButton.hidden = true;
  offlineButton.addEventListener('click', () => {
    const goOffline = !MockServer.offline;
    MockServer.setOffline(goOffline);
    offlineButton.textContent = goOffline ? 'Go online' : 'Go offline';
    if (!goOffline) window.dispatchEvent(new Event('online'));
  });
  bobButton.addEventListener('click', () => {
    if (user) MockServer.push('bob', user, 'hi from bob at ' + new Date().toLocaleTimeString());
  });
}

protocolSelect.value = protocol;

// Restore a valid-looking session; the server will reject it if it was restarted.
if (useMock) {
  const userFromAddress = params.get('user') || localStorage.getItem('lastUser');
  if (userFromAddress) start(userFromAddress, null);
} else {
  try {
    const saved = JSON.parse(localStorage.getItem(SESSION_KEY) || 'null');
    if (saved && typeof saved.user === 'string' && typeof saved.token === 'string') {
      start(saved.user, saved.token);
    } else {
      loginName.value = localStorage.getItem('lastUser') || '';
      showLogin('');
    }
  } catch (error) {
    localStorage.removeItem(SESSION_KEY);
    loginName.value = localStorage.getItem('lastUser') || '';
    showLogin('');
  }
}
