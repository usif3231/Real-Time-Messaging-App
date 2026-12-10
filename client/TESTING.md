# Client testing

## Manual checklist

For the real server, register an account on the first device and log in with the same account on the second device. Run each test twice. With the fake server open `index.html?mock=1&user=alice`; with the real server use its address. The "Go offline" and "Bob says hi" buttons exist only in mock mode. With the real server, use airplane mode on the phone instead.

| # | What to do | Expected result | Tested with fake server | Tested with real server |
| --- | --- | --- | --- | --- |
| 1 | Register a new account, then log in; try an incorrect password | Registration and login succeed; an incorrect password is rejected with a visible error | | |
| 2 | Log in to the same account on a second device | Both devices connect; the second device restores the account's sent and received history in the correct chats | | |
| 3 | Start a chat with `bob`, send a message | Shows "sending", then "delivered"; the round-trip time appears in the top bar | yes | |
| 4 | Go offline, then send a message | Top bar turns red and counts down to the next try; the message shows faded "waiting for connection" | yes | |
| 5 | While offline, have the other person write to you | Nothing arrives yet | yes | |
| 6 | Go online | Top bar turns green; the waiting message becomes "delivered"; the missed message appears without refreshing; nothing is doubled | yes | |
| 7 | Send while offline, then refresh the page | The message is still there and is delivered once the page reconnects | yes | |
| 8 | Ask the server to replay everything (`sync` with seq 0) | No message appears twice | yes | |
| 9 | Close the tab and open it again | All chats are still there; only new messages arrive | yes | |
| 10 | Double-tap Send quickly | Two different messages, each delivered once (the server never sees one `id` twice) | | |
| 11 | Restart the server while the page is open, then log in again when prompted | The old in-memory token is rejected; after login, persisted history is restored and no accepted message is missing | | |
| 12 | Lock the phone for a minute, then unlock | Page reconnects at once and shows what was missed | | |
| 13 | Open the page on every phone type in the team | Layout fits, typing does not zoom the page, the keyboard does not hide the send bar | | |
| 14 | Pick "HTTP long-poll" in the top-bar menu and repeat tests 1 to 4 | Same results; the status bar says "connected via HTTP long-poll" | yes | |
| 15 | Switch between WebSocket and HTTP while chatting | Reconnects at once, no message lost or doubled, round-trip statistics start again | yes | |

## Exact message-content test

Send one message containing Arabic text, quotes, braces, a pipe, a backslash, the literal characters `\\n` and `\\t`, and multiple actual lines (use Shift+Enter between lines). The recipient must see the same characters and line breaks, with no message split or merge.

## Near-vs-far Wi-Fi test (needs the real server)

This gives the "network conditions" result for the report.

1. Connect the phone to the same Wi-Fi as the server laptop. Open the chat with one other person.
2. Stand about 2 m from the router. Send 20 messages one after another, waiting for each "delivered". Note the final average round-trip time shown in the top bar.
3. Repeat from the far edge of Wi-Fi range (where the signal bars drop but the page stays connected).
4. Reload the page between the two runs so the average starts again.
5. Write the numbers in the table below.

| Place | Distance from router | Messages | Average round-trip time (ms) |
| --- | --- | --- | --- |
| Near | | 20 | |
| Far | | 20 | |

Note which phone and which Wi-Fi network were used.

## WebSocket vs HTTP comparison (needs the real server)

Stay in one place. Pick WebSocket, send 20 messages, note the average. Pick HTTP long-poll (the average resets), send 20 more, note the average.

| Protocol | Messages | Average round-trip time (ms) |
| --- | --- | --- |
| WebSocket | 20 | |
| HTTP long-poll | 20 | |
