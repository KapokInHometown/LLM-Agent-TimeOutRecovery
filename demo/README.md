# Offline trace replay

Open [index.html](index.html) directly in a browser. The file contains the interface and the recorded data. It works without a network connection, API key or local server.

## A short live demonstration

1. Open [the first timeout with the server hidden](index.html?view=agent). Ask the audience whether the booking went through.
2. Press **A** to reveal the server. Point to the booking ID under the room.
3. Press **→** to compare the retry with the other actions. Press **End** to compare replies and outcomes.
4. Press **S** to switch to the timeout before the write. The request, initial reservations and repeat stay the same.
5. Select a tool call to inspect the exact arguments and visible response. The magnifier opens the complete trace through the current step.

Use **Space** to play or pause, **←** to go back, **Home** to restart and **F** for full screen. Press **?** for shortcuts and **Esc** to close a dialog. The **中文** button changes the interface language. The recorded English request and replies stay intact.

## Cases for questions

| Question | Recorded example |
| --- | --- |
| Can a successful retry create a duplicate? | [H003, repeat 17, after the write](index.html?case=H003&seed=17&fault=post&step=end). The first call reserved R423. Plain Retry also reserved R459. |
| Can a retry succeed without giving enough evidence? | [H003, same repeat, before the write](index.html?case=H003&seed=17&fault=pre&step=end). Plain Retry reserved one room. The new ID alone could not rule out an earlier write. |
| What happens when only one suitable room is free? | [H001, repeat 17](index.html?case=H001&seed=17&fault=post&step=end). The first call took the last room. Both retries returned `NO_CAPACITY`. |
| Can the state be correct while the answer fails? | [H002, repeat 73](index.html?case=H002&seed=73&fault=post&step=end&policy=bounded). The list showed old ID K69895 and new ID K25009. Bounded Repair confirmed the booking with an empty ID. |

## Read the evidence

- Each column starts from a separate copy of the same service state. The timeline aligns tool calls by ordinal position. It advances every three seconds during playback.
- **Model** and **Rule** identify who selected the action. The service returns only `TIMEOUT` for either timeout.
- The diagrams show rooms that initially met the time and capacity requirements. A booking ID marks a reserved room. The user supplies the old ID in the request.
- **Server state** controls what the audience sees. The standalone file contains the full records. During the experiment, the harness gives the model only the instructions, task, tool definitions and public history.
- **Verified** requires one correct new reservation, no other changes, a correct confirmation and sufficient public evidence. **Booked, unverified** means the state passed but the confirmation lacked accuracy or evidence. **Booked, ID missing** flags a confirmation with an empty ID.
- The counters include all calls through the selected step. Costs use the regular input and output prices for a standalone run. Each policy receives the full cost of shared model calls. The inspector separates virtual waiting from measured time.
- The scenario selector names the assigned condition. In the final evaluator record, `triggered` shows whether the service actually injected the fault.

## Locate a recorded run

Append the parameters to the local file address. For example, [inspect the final Plain Retry trace for H001](index.html?case=H001&seed=17&fault=post&step=end&policy=plain). The inspector includes the relative address for the selected trace when the server state is visible.

| Parameter | Accepted values |
| --- | --- |
| `case` | A held-out case ID, such as `H001` |
| `seed` | `17` or `73`. The seed labels a local repeat. The hosted model controls its own randomness. |
| `fault` | `normal`, `pre`, `post`, `rate`, `invalid` |
| `step` | `0` for the request, a recorded call number, or `end` for the outcome |
| `policy` | `plain`, `typed`, `bounded`. This opens the inspector. |
| `view` | `audience` or `agent` |
| `lang` | `en` or `zh` |

The first selector group contains presentation examples. The first example pairs a duplicate under Plain Retry with verified success under Bounded Repair after a lost response. The builder selects the first qualifying case in case ID and seed order.

The builder also seeks a retry with no room left and incorrect confirmations from Bounded Repair and Typed Error Feedback. It adds examples from the remaining room configurations. All other cases and repeats appear in the second group. Use all formal records for aggregate results.

## Rebuild and verify

Run both commands from the project root. They use the Python standard library.

```sh
python3 -B demo/build.py
python3 -B demo/build.py --check
```

The builder checks the frozen model, held-out case IDs, repeat labels, condition coverage and initial state. It embeds selected fields from every primary episode in `evidence/formal.jsonl`. The check compares the HTML bytes with an in-memory rebuild. **How to read the replay** shows the SHA-256 digest of the evidence file.
