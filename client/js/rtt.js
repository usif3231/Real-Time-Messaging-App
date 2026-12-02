/**
 * rtt.js - measures round-trip time (RTT): how long it takes from sending a
 * message until the server's ack for it arrives.
 *
 * The numbers shown on screen are what we use for the latency result and for
 * the near-vs-far Wi-Fi test in the report.
 */
class RttTracker {
  constructor() {
    this.startTimes = {};   // message id -> the moment it was sent (in milliseconds)
    this.samples = [];      // every finished measurement, in milliseconds
  }

  /** Call when a message is sent over an open connection. */
  start(id) {
    this.startTimes[id] = performance.now();
  }

  /** Forget a message, for example one that is resent after being offline (its time would include the wait). */
  cancel(id) {
    delete this.startTimes[id];
  }

  /** Call when the ack arrives. Returns the round-trip time in ms, or null if we were not timing this message. */
  finish(id) {
    if (!(id in this.startTimes)) return null;
    const ms = performance.now() - this.startTimes[id];
    delete this.startTimes[id];
    this.samples.push(ms);
    return ms;
  }

  /** Average of all measurements so far, in ms (0 if there are none). */
  average() {
    if (this.samples.length === 0) return 0;
    return this.samples.reduce((sum, ms) => sum + ms, 0) / this.samples.length;
  }

  /** One line of text for the top bar. */
  summary() {
    if (this.samples.length === 0) return '';
    const last = this.samples[this.samples.length - 1];
    return 'RTT last ' + Math.round(last) + ' ms, avg ' + Math.round(this.average()) +
           ' ms (' + this.samples.length + ' msgs)';
  }

  /** Throws away all measurements, to start a fresh test run. */
  reset() {
    this.startTimes = {};
    this.samples = [];
  }
}
