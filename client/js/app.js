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
const passwordField = document.getElementById('password-field');
const loginError = document.getElementById('login-error');
const loginTitle = document.getElementById('login-title');
const loginSubtitle = document.getElementById('login-subtitle');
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
const noticeTextEl = document.getElementById('notice-text');
const noticeClose = document.getElementById('notice-close');
const statusEl = document.getElementById('status');
const statusTextEl = document.getElementById('status-text');
const rttEl = document.getElementById('rtt');
const protocolSelect = document.getElementById('protocol');
const devTools = document.getElementById('dev-tools');
const offlineButton = document.getElementById('dev-offline');
const bobButton = document.getElementById('dev-bob');
const chatHeaderEl = document.getElementById('chat-header');
const chatHeaderAvatarEl = document.getElementById('chat-header-avatar');
const chatHeaderNameEl = document.getElementById('chat-header-name');
const chatHeaderStatusEl = document.getElementById('chat-header-status');
const contactsBarEl = document.getElementById('contacts-bar');
const contactsEl = document.getElementById('contacts');
const newChatForm = document.getElementById('new-chat-form');
const newNameInput = document.getElementById('new-name');
const logEl = document.getElementById('log');
const sendForm = document.getElementById('send-form');
const textInput = document.getElementById('text');
const sendButton = document.getElementById('send-button');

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

const AVATAR_PALETTES = [
  { bg: '#e0f2fe', fg: '#075985' },
  { bg: '#dcfce7', fg: '#166534' },
  { bg: '#fef3c7', fg: '#92400e' },
  { bg: '#fce7f3', fg: '#9d174d' },
  { bg: '#ede9fe', fg: '#5b21b6' },
  { bg: '#ffedd5', fg: '#9a3412' },
  { bg: '#e6f4f1', fg: '#0f766e' },
  { bg: '#f1f5f9', fg: '#334155' },
];

function avatarPalette(name) {
  let hash = 0;
  for (let i = 0; i < name.length; i++) hash = ((hash << 5) - hash + name.charCodeAt(i)) | 0;
  return AVATAR_PALETTES[Math.abs(hash) % AVATAR_PALETTES.length];
}

function initialsFor(name) {
  const parts = String(name || '').trim().split(/[\s._-]+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return String(name || '?').slice(0, 2).toUpperCase();
}

function normalizeTs(raw) {
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw <= 0) return Date.now();
  return raw < 1e12 ? raw * 1000 : raw;
}

function formatTime(ts) {
  if (!ts) return '';
  return new Date(normalizeTs(ts)).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function isPeerOnline(username) {
  if (useMock) return true;
  const entry = registeredUsers.find((u) => u.username === username);
  return Boolean(entry && entry.online);
}

function autoResizeInput() {
  textInput.style.height = 'auto';
  textInput.style.height = Math.min(textInput.scrollHeight, 120) + 'px';
}

function showStatus(state, text) {
  statusEl.className = state;
  statusTextEl.textContent = (user ? user + ' · ' : '') + text;
}

function showNotice(message) {
  noticeTextEl.textContent = message || '';
  noticeEl.hidden = !message;
}

function setSidebarOpen(open) {
  sidebarEl.classList.toggle('open', open);
  if (open) {
    sidebarBackdrop.hidden = false;
    requestAnimationFrame(() => sidebarBackdrop.classList.add('visible'));
    if (user && !useMock) refreshUsers();
  } else {
    sidebarBackdrop.classList.remove('visible');
    sidebarBackdrop.hidden = true;
  }
}

function stopUsersPolling() {
  if (usersTimer !== null) {
    clearInterval(usersTimer);
    usersTimer = null;
  }
}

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
  contactsBarEl.hidden = true;
  chatHeaderEl.hidden = true;
  usersListEl.textContent = '';
  usersCountEl.textContent = '0';
  userSearchInput.value = '';
  logEl.textContent = '';
  textInput.value = '';
  autoResizeInput();
  textInput.disabled = true;
  sendButton.disabled = true;
  setSidebarOpen(false);
  showNotice('');
  showStatus('disconnected', 'Sign in required');
  showLogin(message || '');
}

function syncServerDbId(remoteDbId) {
  if (!remoteDbId || typeof remoteDbId !== 'string') return false;
  const storedDbId = localStorage.getItem(DB_ID_KEY);
  if (storedDbId && storedDbId !== remoteDbId) {
    clearAllLocalData(remoteDbId);
    loginName.value = '';
    resetUiToLogin('Server data was reset — local cache cleared. Please register or log in.');
    return true;
  }
  if (!storedDbId) localStorage.setItem(DB_ID_KEY, remoteDbId);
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
  loginTitle.textContent = 'Sign in to Pulse';
  loginSubtitle.textContent = 'Enter your account details to join the local chat network.';
  loginSubmit.textContent = 'Log in';
  registerButton.textContent = 'Create account';
  loginPassword.autocomplete = 'current-password';
  loginEl.style.display = 'flex';
  logoutButton.hidden = true;
  loginError.textContent = message || '';
  loginPassword.value = '';
  if (loginName.value) loginPassword.focus();
  else loginName.focus();
}

function renderChatHeader() {
  if (!current) {
    chatHeaderEl.hidden = true;
    return;
  }
  chatHeaderEl.hidden = false;
  const palette = avatarPalette(current);
  chatHeaderAvatarEl.style.background = palette.bg;
  chatHeaderAvatarEl.style.color = palette.fg;
  chatHeaderAvatarEl.textContent = initialsFor(current);

  const online = isPeerOnline(current);
  const dot = document.createElement('span');
  dot.className = 'avatar-dot ' + (online ? 'online' : 'offline');
  chatHeaderAvatarEl.appendChild(dot);

  chatHeaderNameEl.textContent = current;
  chatHeaderStatusEl.textContent = online ? 'Online' : 'Offline';
  chatHeaderStatusEl.className = online ? 'online' : '';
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
  const filtered = query ? source.filter((u) => u.username.toLowerCase().includes(query)) : source;

  if (filtered.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'users-empty';
    empty.textContent = query ? 'No users match "' + userSearchInput.value.trim() + '".' : 'No other registered users yet.';
    usersListEl.appendChild(empty);
    return;
  }

  for (const entry of filtered) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'user-item';
    btn.setAttribute('role', 'listitem');
    const unread = chatLog.unread(entry.username);
    if (entry.username === current) btn.classList.add('active');
    if (unread > 0) btn.classList.add('unread');

    const avatar = document.createElement('span');
    avatar.className = 'avatar';
    const palette = avatarPalette(entry.username);
    avatar.style.background = palette.bg;
    avatar.style.color = palette.fg;
    avatar.textContent = initialsFor(entry.username);
    const dot = document.createElement('span');
    dot.className = 'avatar-dot ' + (entry.online ? 'online' : 'offline');
    dot.title = entry.online ? 'Online' : 'Offline';
    avatar.appendChild(dot);

    const meta = document.createElement('span');
    meta.className = 'user-meta';

    const rowTop = document.createElement('span');
    rowTop.className = 'user-row-top';
    const nameSpan = document.createElement('span');
    nameSpan.className = 'user-name';
    nameSpan.textContent = entry.username;
    rowTop.appendChild(nameSpan);

    const history = chatLog.conversations[entry.username] ? chatLog.conversations[entry.username].messages : [];
    const lastMsg = history.length > 0 ? history[history.length - 1] : null;
    if (lastMsg && lastMsg.ts) {
      const timeSpan = document.createElement('span');
      timeSpan.className = 'user-time';
      timeSpan.textContent = formatTime(lastMsg.ts);
      rowTop.appendChild(timeSpan);
    }

    const rowBottom = document.createElement('span');
    rowBottom.className = 'user-row-bottom';
    const subSpan = document.createElement('span');
    subSpan.className = 'user-sub';
    subSpan.textContent = lastMsg ? (lastMsg.mine ? 'You: ' : '') + lastMsg.text : (entry.online ? 'Online' : 'Offline');
    rowBottom.appendChild(subSpan);

    if (unread > 0) {
      const badge = document.createElement('span');
      badge.className = 'unread-badge';
      badge.textContent = String(unread);
      rowBottom.appendChild(badge);
    }

    meta.appendChild(rowTop);
    meta.appendChild(rowBottom);
    btn.appendChild(avatar);
    btn.appendChild(meta);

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
      renderChatHeader();
    }
  } catch (e) {}
}

function renderContacts() {
  contactsEl.textContent = '';
  if (!chatLog) {
    contactsBarEl.hidden = true;
    return;
  }
  const peers = chatLog.peers();
  contactsBarEl.hidden = peers.length === 0;
  for (const peer of peers) {
    const button = document.createElement('button');
    button.type = 'button';
    const unread = chatLog.unread(peer);
    button.textContent = unread > 0 ? peer + ' (' + unread + ')' : peer;
    if (peer === current) button.classList.add('active');
    if (unread > 0) button.classList.add('unread');
    button.addEventListener('click', () => openChat(peer));
    contactsEl.appendChild(button);
  }
  renderUsersList();
}

function renderEmptyState() {
  const li = document.createElement('li');
  li.className = 'empty-state';

  const icon = document.createElement('div');
  icon.className = 'empty-icon';
  icon.innerHTML =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';

  const title = document.createElement('h3');
  title.className = 'empty-title';
  title.textContent = current ? 'No messages with ' + current + ' yet' : 'Start a conversation';

  const desc = document.createElement('p');
  desc.className = 'empty-desc';
  desc.textContent = current
    ? 'Send a message below. Messages queue automatically if your connection drops.'
    : 'Pick someone from the People sidebar to begin messaging in real time.';

  li.appendChild(icon);
  li.appendChild(title);
  li.appendChild(desc);

  if (!current) {
    const cta = document.createElement('button');
    cta.type = 'button';
    cta.className = 'empty-cta';
    cta.textContent = 'Browse registered people';
    cta.addEventListener('click', () => setSidebarOpen(true));
    li.appendChild(cta);
  }
  logEl.appendChild(li);
}

function statusMetaFor(status) {
  if (status === 'queued') return { symbol: '◷', label: 'Waiting for connection', cls: '' };
  if (status === 'sending') return { symbol: '✓', label: 'Sending', cls: '' };
  if (status === 'delivered') return { symbol: '✓✓', label: 'Delivered', cls: 'delivered' };
  return null;
}

function renderLog() {
  logEl.textContent = '';
  if (current === null) {
    renderEmptyState();
    return;
  }
  const messages = chatLog.messages(current);
  if (messages.length === 0) {
    renderEmptyState();
    return;
  }
  for (const entry of messages) {
    const li = document.createElement('li');
    if (entry.status === 'error') {
      li.className = 'error';
      li.textContent = entry.text;
    } else {
      li.className = 'msg-item ' + (entry.mine ? (entry.status === 'delivered' ? 'mine' : 'mine pending') : 'theirs');

      const bodyDiv = document.createElement('div');
      bodyDiv.className = 'msg-body';
      bodyDiv.textContent = entry.text;
      li.appendChild(bodyDiv);

      const metaDiv = document.createElement('div');
      metaDiv.className = 'msg-meta';
      if (entry.ts) {
        const timeSpan = document.createElement('span');
        timeSpan.textContent = formatTime(entry.ts);
        metaDiv.appendChild(timeSpan);
      }
      if (entry.mine) {
        const st = statusMetaFor(entry.status);
        if (st) {
          const tick = document.createElement('span');
          tick.className = 'msg-tick ' + st.cls;
          tick.textContent = st.symbol;
          tick.title = st.label;
          tick.setAttribute('aria-label', st.label);
          metaDiv.appendChild(tick);
        }
      }
      if (metaDiv.childNodes.length > 0) li.appendChild(metaDiv);
    }
    logEl.appendChild(li);
  }
  if (logEl.lastElementChild) logEl.lastElementChild.scrollIntoView({ block: 'end' });
}

function openChat(peer) {
  current = peer;
  chatLog.open(peer);
  chatLog.markRead(peer);
  textInput.disabled = false;
  sendButton.disabled = false;
  textInput.placeholder = 'Message ' + peer + '...';
  renderChatHeader();
  renderContacts();
  renderLog();
  textInput.focus();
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
    const mine = msg.from === user;
    const peer = mine ? msg.to : msg.from;
    if (typeof peer !== 'string' || !peer || peer === user) return;
    chatLog.add({
      id: msg.id,
      peer: peer,
      mine: mine,
      text: msg.body,
      status: mine ? 'delivered' : 'received',
      ts: normalizeTs(msg.ts),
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
        chatLog.add({ id: uuid(), peer: current, mine: false, text: 'Error: ' + message, status: 'error', ts: Date.now() });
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

  renderChatHeader();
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
      if (storedDbId && storedDbId !== data.db_id) clearAllLocalData(data.db_id);
      else localStorage.setItem(DB_ID_KEY, data.db_id);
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
  loginTitle.textContent = authMode === 'register' ? 'Create your account' : 'Sign in to Pulse';
  loginSubtitle.textContent = authMode === 'register'
    ? 'Pick a username and password to register on this server.'
    : 'Enter your account details to join the local chat network.';
  loginSubmit.textContent = authMode === 'register' ? 'Register' : 'Log in';
  registerButton.textContent = authMode === 'register' ? 'Back to log in' : 'Create account';
  loginPassword.autocomplete = authMode === 'register' ? 'new-password' : 'current-password';
  loginError.textContent = '';
});

logoutButton.addEventListener('click', () => {
  localStorage.removeItem(SESSION_KEY);
  resetUiToLogin('');
  showStatus('disconnected', 'Logged out');
});

noticeClose.addEventListener('click', () => showNotice(''));
menuToggle.addEventListener('click', () => setSidebarOpen(!sidebarEl.classList.contains('open')));
sidebarClose.addEventListener('click', () => setSidebarOpen(false));
sidebarBackdrop.addEventListener('click', () => setSidebarOpen(false));
userSearchInput.addEventListener('input', renderUsersList);
window.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && sidebarEl.classList.contains('open')) setSidebarOpen(false);
});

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
      const response = await fetch(httpBase + '/users/exists?username=' + encodeURIComponent(name), { headers: headers });
      if (response.status === 401) {
        const wasReset = await checkServerDbId();
        if (!wasReset && connection) connection.authFailed();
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
  setSidebarOpen(false);
});

sendForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const body = textInput.value;
  if (current === null || body.length === 0) return;

  const msg = makeMessage('msg', user, current, body);
  chatLog.add({ id: msg.id, peer: current, mine: true, text: body, status: 'queued', ts: Date.now() });
  outbox.add(msg);
  if (connection.send(msg)) {
    chatLog.setStatus(msg.id, 'sending');
    rtt.start(msg.id);
  }
  textInput.value = '';
  autoResizeInput();
  renderContacts();
  renderLog();
});

textInput.addEventListener('input', autoResizeInput);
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
  passwordField.hidden = true;
  loginPassword.required = false;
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

async function boot() {
  if (useMock) {
    const userFromAddress = params.get('user') || localStorage.getItem('lastUser');
    if (userFromAddress) start(userFromAddress, null);
    else showLogin('');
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
