/**
 * chatlog.js - stores the conversations: one separate chat log per other person.
 *
 * This file only holds data. app.js decides how to show it on the screen.
 * Everything is also saved in localStorage, so the chats are still there after
 * a page refresh.
 *
 * A message entry looks like this:
 *   { id, peer, mine, text, status }
 *   - id:     the message's UUID
 *   - peer:   the other person in the conversation
 *   - mine:   true if I sent it, false if they did
 *   - text:   what the message says
 *   - status: 'queued' (waiting for a connection), 'sending', 'delivered',
 *             'received' (from them) or 'error'
 */
class ChatLog {
  /** @param {string} storageKey the localStorage key this user's chats are saved under */
  constructor(storageKey) {
    this.storageKey = storageKey;
    this.conversations = {};   // person's name -> { messages: [...], unread: number }
    this.byId = {};            // message id -> entry, so an ack can find the message it confirms
    this.load();
  }

  /** Reads the saved conversations, if there are any. */
  load() {
    try {
      const saved = JSON.parse(localStorage.getItem(this.storageKey));
      if (!saved) return;
      this.conversations = saved;
      for (const peer of Object.keys(saved)) {
        for (const entry of saved[peer].messages) this.byId[entry.id] = entry;
      }
    } catch (e) {
      // Saved data unreadable: start with empty chats.
    }
  }

  /** Writes all conversations to localStorage. */
  save() {
    try {
      localStorage.setItem(this.storageKey, JSON.stringify(this.conversations));
    } catch (e) {
      // Storage full or blocked: chats still work until the page closes.
    }
  }

  /** Makes sure a conversation with this person exists, and returns it. */
  open(peer) {
    if (!this.conversations[peer]) {
      this.conversations[peer] = { messages: [], unread: 0 };
    }
    return this.conversations[peer];
  }

  /** Adds a message entry to the conversation with its peer. */
  add(entry) {
    this.open(entry.peer).messages.push(entry);
    this.byId[entry.id] = entry;
    this.save();
  }

  /** Changes a message's status (for example to 'delivered'). Returns the entry, or undefined if unknown. */
  setStatus(id, status) {
    const entry = this.byId[id];
    if (!entry) return undefined;
    entry.status = status;
    this.save();
    return entry;
  }

  /** True if we already have a message with this id. Used to ignore duplicates. */
  has(id) {
    return id in this.byId;
  }

  /** The names of everyone we have a conversation with. */
  peers() {
    return Object.keys(this.conversations);
  }

  /** The messages in one conversation, oldest first. */
  messages(peer) {
    return this.open(peer).messages;
  }

  /** Counts one more unread message from this person. */
  addUnread(peer) {
    this.open(peer).unread += 1;
    this.save();
  }

  /** Clears the unread count when the conversation is opened. */
  markRead(peer) {
    this.open(peer).unread = 0;
    this.save();
  }

  /** How many unread messages this person has sent us. */
  unread(peer) {
    return this.open(peer).unread;
  }
}
