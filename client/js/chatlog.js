/**
 * chatlog.js - stores the conversations: one separate chat log per other person.
 *
 * This file only holds data. app.js decides how to show it on the screen.
 *
 * A message entry looks like this:
 *   { id, peer, mine, text, status }
 *   - id:     the message's UUID
 *   - peer:   the other person in the conversation
 *   - mine:   true if I sent it, false if they did
 *   - text:   what the message says
 *   - status: 'sending', 'delivered', 'offline', 'received' or 'error'
 */
class ChatLog {
  constructor() {
    this.conversations = {};   // person's name -> { messages: [...], unread: number }
    this.byId = {};            // message id -> entry, so an ack can find the message it confirms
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
  }

  /** Finds a message entry by its id (undefined if we have never seen it). */
  find(id) {
    return this.byId[id];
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
  }

  /** Clears the unread count when the conversation is opened. */
  markRead(peer) {
    this.open(peer).unread = 0;
  }

  /** How many unread messages this person has sent us. */
  unread(peer) {
    return this.open(peer).unread;
  }
}
