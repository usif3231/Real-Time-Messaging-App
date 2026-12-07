/**
 * util.js - small helper functions used by the other files.
 */

/**
 * Makes a random unique ID like "9f1c2e7a-4b1d-4c8e-9a3f-2d7e5b6c1a40".
 * Every message gets one so the server can tell if it sees the same message twice.
 *
 * We do not use crypto.randomUUID() because browsers block it on plain http
 * pages, and our phones open the page over http on the local Wi-Fi.
 */
function uuid() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;   // mark it as a version 4 UUID
  bytes[8] = (bytes[8] & 0x3f) | 0x80;   // mark the variant bits
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return hex.slice(0, 8) + '-' + hex.slice(8, 12) + '-' + hex.slice(12, 16) + '-' +
         hex.slice(16, 20) + '-' + hex.slice(20);
}

/** Current time as Unix seconds (the "ts" field uses seconds, not milliseconds). */
function nowSeconds() {
  return Math.floor(Date.now() / 1000);
}

/**
 * Builds a message in the agreed format (see client/README.md).
 * seq is 0 because the server assigns the real sequence number.
 */
function makeMessage(type, from, to, body, seq = 0) {
  return { v: 1, type: type, id: uuid(), from: from, to: to, seq: seq, ts: nowSeconds(), body: body };
}

/** Pauses for the given number of milliseconds (use with "await" inside an async function). */
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
