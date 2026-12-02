/**
 * outbox.js - the list of messages I have sent that the server has not yet
 * confirmed with an ack.
 *
 * It is saved in localStorage, so it survives a page refresh or a closed tab.
 * After a reconnect, app.js resends everything in here. Resending is safe
 * because the server ignores a message id it has already stored.
 */
class Outbox {
  constructor(user) {
    this.key = 'outbox:' + user;       // each user gets their own saved outbox
    this.messages = this.load();
  }

  /** Reads the saved outbox (an empty list if nothing is saved or it is unreadable). */
  load() {
    try {
      return JSON.parse(localStorage.getItem(this.key)) || [];
    } catch (e) {
      return [];
    }
  }

  /** Writes the outbox to localStorage. */
  save() {
    try {
      localStorage.setItem(this.key, JSON.stringify(this.messages));
    } catch (e) {
      // Storage full or blocked: the outbox still works until the page closes.
    }
  }

  /** Adds a message that is waiting for its ack. */
  add(msg) {
    this.messages.push(msg);
    this.save();
  }

  /** Removes a message once its ack has arrived. */
  remove(id) {
    this.messages = this.messages.filter((m) => m.id !== id);
    this.save();
  }

  /** A copy of the waiting messages, oldest first. */
  all() {
    return this.messages.slice();
  }
}
