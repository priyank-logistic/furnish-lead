# Call API

Two requests: one for each call, and one that combines all calls with a customer.

- **Address:** `http://192.168.0.254:8200` (same office network only)
- **Header on every request:** `X-API-Key: <key>`. Ask the backend developer for the key.
- **Try it in the browser:** http://192.168.0.254:8200/docs, then **Authorize**

## 1. One call: `POST /api/call`

Send as `multipart/form-data`.

| Field | Required | Value |
|---|---|---|
| `file` | Yes | The recording: MP3, WAV, M4A, AMR, OGG and others, up to 500 MB |
| `call_id` | Yes | Your id for the call, returned unchanged |
| `person1` | Yes | Name of the person who **speaks first** |
| `person2` | Yes | Name of the other person |
| `language` | No | Spoken language: `auto` (default), `gu`, `hi`, `en` |
| `summary_language` | No | `English` (default), `Gujarati`, `Hindi` |

Response:

```json
{
  "call_id": "CALL-1",
  "person1": "Henil",
  "person2": "Ravi",
  "language": "gu",
  "transcript": [
    { "speaker": "Henil", "start": 0.0, "end": 3.2, "text": "..." },
    { "speaker": "Ravi", "start": 3.4, "end": 8.1, "text": "..." }
  ],
  "summary": {
    "summary": "Ravi asked for a grey 3-seater sofa. Henil quoted 45,000 rupees.",
    "requests": [{ "who": "Ravi", "what": "Grey 3-seater sofa" }],
    "next_steps": [{ "who": "Henil", "what": "Send photos", "when": "today" }],
    "unclear": [],
    "language": "English"
  },
  "summary_error": null
}
```

`start` and `end` are seconds. If only the summary fails, `summary` is `null`,
`summary_error` says why, and the transcript is still there.

Save `call_id` and `summary`: the second request needs them.

## 2. All calls: `POST /api/main-summary`

Send as JSON, oldest call first. `summary` is the `summary` from request 1, unchanged. Plain
text also works. `language` is optional.

```json
{
  "calls": [
    { "call_id": "CALL-1", "summary": { "summary": "...", "requests": [], "next_steps": [], "unclear": [] } },
    { "call_id": "CALL-2", "summary": { "summary": "...", "requests": [], "next_steps": [], "unclear": [] } }
  ],
  "language": "English"
}
```

Response:

```json
{
  "call_ids": ["CALL-1", "CALL-2"],
  "main_summary": {
    "requirement": "Grey L-shape fabric sofa for a flat in Surat.",
    "quote": "62,000 rupees with free delivery.",
    "status": "Ravi will confirm after speaking to his wife.",
    "next": "Henil will call Ravi on Monday."
  }
}
```

A field is an empty string when the calls say nothing about it.

## JavaScript example

```js
const API = "http://192.168.0.254:8200";
const KEY = "...";

async function send(path, options) {
  const response = await fetch(API + path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(JSON.stringify(data.detail));
  return data;
}

const form = new FormData();
form.append("file", fileInput.files[0]);
form.append("call_id", "CALL-1");
form.append("person1", "Henil");
form.append("person2", "Ravi");
// Do not set Content-Type here; the browser does it.
const call = await send("/api/call", { method: "POST", headers: { "X-API-Key": KEY }, body: form });

const main = await send("/api/main-summary", {
  method: "POST",
  headers: { "X-API-Key": KEY, "Content-Type": "application/json" },
  body: JSON.stringify({ calls: [{ call_id: call.call_id, summary: call.summary }] }),
});
```

## Good to know

- Each request answers only when the work is finished, which can take minutes. Show a loading
  message and do not set a short timeout. Requests are handled one at a time.
- Skip calls whose `summary` is `null` when asking for the main summary.
- A page served over `https://` cannot call this `http://` address. Use `http://` while developing.
- The key is visible to anyone who can open the page's code. Keep this to the office network.

| Status | Meaning |
|---|---|
| 401 | The `X-API-Key` header is missing or wrong |
| 413 | The file is larger than 500 MB |
| 422 | A field is missing or wrong, the audio cannot be read, or processing failed. See `detail` |
