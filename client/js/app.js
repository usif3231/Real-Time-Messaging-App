/**
 * app.js - joins the login screen, registered-users sidebar, chat UI,
 * auto-reset local cache detection, local history and transport protocols.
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
const menuToggle = document.getElementById('menu-toggle');
const sidebarEl = document.getElementById('sidebar');
const sidebarClose = document.getElementById('sidebar-close');
const sidebarBackdrop = document.getElementById('sidebar-backdrop');
const userSearchInput = document.getElementById('user-search');
const usersListEl = document.getElementById('users-list');
const usersCountEl = document.getElementById('users-count');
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
let registeredUsers = [];
let usersTimer = null;
const SESSION_KEY = 'chatSession';
const DB_ID_KEY = 'serverDbId';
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

function setSidebarOpen(open) {
  sidebarEl.classList.toggle('open', open);
  sidebarBackdrop.hidden = !open;
  if (open && user && !useMock) refreshUsers();
}

function stopUsersPolling() {
  if (usersTimer !== null) {
    clearInterval(usersTimer);
    usersTimer = null;
  }
}

/**
 * Deletes all locally cached chats, outboxes, sync cursors, and session tokens
 * when the server reports a brand-new database instance ID (i.e. chat.db was reset).
 */
function clearAllLocalData(newDbId) {
  const keysToRemove = [];
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i);
    if (
      key === SESSION_KEY ||
      key === 'lastUser' ||
      (key && (key.startsWith('chat:') || key.startsWith('outbox:') || key.startsWith('lastSeq:')))
    ) {
      keysToRemove.push(key);
    }
  }
  for (const key of keysToRemove) localStorage.removeItem(key);
  if (newDbId) localStorage.setItem(DB_ID_KEY, newDbId);
}

function resetUiToLogin(message) {
  stopUsersPolling();
  if (connection) {
    connection.stop();
    connection = null;
  }
  user = null;
  token = null;
  current = null;
  chatLog = null;
  outbox = null;
  registeredUsers = [];
  rtt.reset();
  rttEl.textContent = '';
  contactsEl.textContent = '';
  usersListEl.textContent = '';
  usersCountEl.textContent = '0';
  userSearchInput.value = '';
  logEl.textContent = '';
  textInput.value = '';
  textInput.disabled = true;
  sendButton.disabled = true;
  setSidebarOpen(false);
  showNotice('');
  showStatus('disconnected', 'login required');
  showLogin(message || '');
}

/**
 * Compares the server's persistent db_id against what this browser last saw.
 * If the database was deleted/recreated, wipes localStorage automatically.
 * Returns true if a reset occurred.
 */
function syncServerDbId(remoteDbId) {
  if (!remoteDbId || typeof remoteDbId !== 'string') return false;
  const storedDbId = localStorage.getItem(DB_ID_KEY);
  if (storedDbId && storedDbId !== remoteDbId) {
    clearAllLocalData(remoteDbId);
    loginName.value = '';
    resetUiToLogin('Server data was reset — local cache cleared. Please register or log in.');
    return true;
  }
  if (!storedDbId) {
    localStorage.setItem(DB_ID_KEY, remoteDbId);
  }
  return false;
}

async function checkServerDbId() {
  if (useMock) return false;
  try {
    const response = await fetch(httpBase + '/meta', { cache: 'no-store' });
    if (!response.ok) return false;
    const data = await response.json();
    return syncServerDbId(data.db_id);
  } catch (e) {
    return false;
  }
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

function renderUsersList() {
  usersListEl.textContent = '';
  if (!user || !chatLog) {
    usersCountEl.textContent = '0';
    return;
  }

  let source;
  if (useMock) {
    const mockNames = new Set(['bob', ...chatLog.peers()]);
    mockNames.delete(user);
    source = Array.from(mockNames).sort().map((name) => ({ username: name, online: true }));
  } else {
    source = registeredUsers.filter((u) => u.username !== user);
  }

  usersCountEl.textContent = String(source.length);
  const query = userSearchInput.value.trim().toLowerCase();
  const filtered = query
    ? source.filter((u) => u.username.toLowerCase().includes(query))
    : source;

  if (filtered.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'users-empty';
    empty.textContent = query ? 'No matching users.' : 'No other registered users yet.';
    usersListEl.appendChild(empty);
    return;
  }

  for (const entry of filtered) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'user-item';
    const unread = chatLog.unread(entry.username);
    if (entry.username === current) btn.classList.add('active');
    if (unread > 0) btn.classList.add('unread');

    const dot = document.createElement('span');
    dot.className = 'dot ' + (entry.online ? 'online' : 'offline');
    dot.title = entry.online ? 'Online' : 'Offline';

    const nameSpan = document.createElement('span');
    nameSpan.className = 'user-name';
    nameSpan.textContent = entry.username;

    btn.appendChild(dot);
    btn.appendChild(nameSpan);

    if (unread > 0) {
      const badge = document.createElement('span');
      badge.className = 'unread-badge';
      badge.textContent = String(unread);
      btn.appendChild(badge);
    } else {
      const stateSpan = document.createElement('span');
      stateSpan.className = 'user-state';
      stateSpan.textContent = entry.online ? 'online' : 'offline';
      btn.appendChild(stateSpan);
    }

    btn.addEventListener('click', () => {
      showNotice('');
      openChat(entry.username);
      setSidebarOpen(false);
    });
    usersListEl.appendChild(btn);
  }
}

async function refreshUsers() {
  if (useMock || !user || !token) return;
  try {
    const response = await fetch(httpBase + '/users', {
      headers: { Authorization: 'Bearer ' + token },
      cache: 'no-store',
    });
    if (response.status === 401) {
      const wasReset = await checkServerDbId();
      if (!wasReset && connection) connection.authFailed();
      return;
    }
    if (!response.ok) return;
    const data = await response.json();
    if (data.db_id && syncServerDbId(data.db_id)) return;
    if (Array.isArray(data.users)) {
      registeredUsers = data.users;
      renderUsersList();
    }
  } catch (e) {
    // Offline: keep showing the last known list cleanly.
  }
}

function renderContacts() {
  contactsEl.textContent = '';
  if (!chatLog) return;
  for (const peer of chatLog.peers()) {
    const button = document.createElement('button');
    const unread = chatLog.unread(peer);
    button.textContent = unread > 0 ? peer + ' (' + unread + ')' : peer;
    if (peer === current) button.classList.add('active');
    if (unread > 0) button.classList.add('unread');
    button.addEventListener('click', () => openChat(peer));
    contactsEl.appendChild(button);
  }
  renderUsersList();
}

function renderLog() {
  logEl.textContent = '';
  if (current === null) {
    addLine('Select a registered user from the side menu (or type a username above) to begin a chat.', 'hint');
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
  if (msg.type === 'hello_ok') {
    if (msg.db_id) syncServerDbId(msg.db_id);
    return;
  }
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
    let updatedExisting = false;
    if (msg.id) {
      outbox.remove(msg.id);
      rtt.cancel(msg.id);
      const failed = chatLog.setStatus(msg.id, 'error');
      if (failed) {
        failed.text = failed.text + ' (not sent: ' + message + ')';
        chatLog.save();
        updatedExisting = true;
      }
    }
    showNotice(message);
    if (current !== null) {
      if (!updatedExisting) {
        chatLog.add({ id: uuid(), peer: current, mine: false, text: 'Error: ' + message, status: 'error' });
      }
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
  refreshUsers();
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
    onAuthFail: async () => {
      const wasReset = await checkServerDbId();
      if (wasReset) return;
      localStorage.removeItem(SESSION_KEY);
      resetUiToLogin('Your session expired or was rejected. Please log in again.');
    },
  });

  renderContacts();
  renderLog();
  connection.connect();

  stopUsersPolling();
  if (!useMock) {
    refreshUsers();
    usersTimer = setInterval(refreshUsers, 3000);
  }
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
    if (data.db_id) {
      const storedDbId = localStorage.getItem(DB_ID_KEY);
      if (storedDbId && storedDbId !== data.db_id) {
        clearAllLocalData(data.db_id);
      } else {
        localStorage.setItem(DB_ID_KEY, data.db_id);
      }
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
  localStorage.removeItem(SESSION_KEY);
  resetUiToLogin('');
  showStatus('disconnected', 'logged out');
});

menuToggle.addEventListener('click', () => {
  setSidebarOpen(!sidebarEl.classList.contains('open'));
});
sidebarClose.addEventListener('click', () => setSidebarOpen(false));
sidebarBackdrop.addEventListener('click', () => setSidebarOpen(false));
userSearchInput.addEventListener('input', renderUsersList);

newChatForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const name = newNameInput.value.trim();
  if (!name) return;
  if (name === user) {
    showNotice('You cannot start a chat with yourself.');
    return;
  }
  if (!useMock) {
    try {
      const headers = token ? { Authorization: 'Bearer ' + token } : {};
      const response = await fetch(
        httpBase + '/users/exists?username=' + encodeURIComponent(name),
        { headers: headers },
      );
      if (response.status === 401) {
        if (connection) connection.authFailed();
        return;
      }
      if (response.ok) {
        const data = await response.json();
        if (!data.exists) {
          showNotice("User '" + name + "' does not exist.");
          return;
        }
      }
    } catch (error) {
      showNotice("Cannot verify user '" + name + "' while offline.");
      return;
    }
  }
  showNotice('');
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

// On startup: verify server db_id first so deleting/resetting chat.db wipes stale browser data automatically.
async function boot() {
  if (useMock) {
    const userFromAddress = params.get('user') || localStorage.getItem('lastUser');
    if (userFromAddress) start(userFromAddress, null);
    return;
  }

  const wasReset = await checkServerDbId();
  if (wasReset) return;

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

boot();
