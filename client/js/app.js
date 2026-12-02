/**
 * app.js - connects the page (index.html) to the connection (connection.js)
 * and the stored conversations (chatlog.js).
 *
 * It reads the settings, draws the contact bar and the open conversation,
 * and sends a message when the Send button is pressed.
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
const contactsEl = document.getElementById('contacts');
const newChatForm = document.getElementById('new-chat-form');
const newNameInput = document.getElementById('new-name');
const logEl = document.getElementById('log');
const sendForm = document.getElementById('send-form');
const textInput = document.getElementById('text');
const sendButton = sendForm.querySelector('button');

const chatLog = new ChatLog();   // all conversations
let current = null;              // name of the person whose chat is open (null = none yet)

// The words shown after each of my messages, depending on its status.
const STATUS_WORDS = {
  sending: ' (sending...)',
  delivered: ' (delivered)',
  offline: ' (not sent: offline)',
};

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
      addLine(entry.text + (STATUS_WORDS[entry.status] || ''), 'mine');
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
    // The server confirmed one of my messages: mark it delivered.
    const entry = chatLog.find(msg.id);
    if (entry) {
      entry.status = 'delivered';
      if (entry.peer === current) renderLog();
    }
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

const connection = new Connection({
  url: serverUrl,
  user: user,
  useMock: useMock,
  onStatus: (state) => { statusEl.textContent = user + ': ' + state; },
  onMessage: handleIncoming,
});

// "Start" pressed: open a conversation with the name that was typed.
newChatForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const name = newNameInput.value.trim();
  if (!name || name === user) return;
  newNameInput.value = '';
  openChat(name);
});

// "Send" pressed: build the message, show it as "sending", and send it.
sendForm.addEventListener('submit', (event) => {
  event.preventDefault();      // stop the browser from reloading the page
  const body = textInput.value.trim();
  if (current === null || !body) return;

  const msg = makeMessage('msg', user, current, body);
  const entry = { id: msg.id, peer: current, mine: true, text: body, status: 'sending' };
  chatLog.add(entry);
  if (!connection.send(msg)) {
    entry.status = 'offline';  // not connected. Later this will go into an outbox and be resent.
  }
  textInput.value = '';
  renderLog();
});

renderContacts();
renderLog();
connection.connect();
