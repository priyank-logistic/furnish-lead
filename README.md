# furnish_lead

Turns call recordings into text that shows who said what:

    [00:00:03] Henil: ...
    [00:00:07] Priyank: ...

Everything runs on this computer. Recordings are not uploaded anywhere.

To understand or change the code, read [HOW_IT_WORKS.md](HOW_IT_WORKS.md).

## Setup

    uv venv --python 3.12
    uv pip install -r requirements.txt --override overrides.txt

Use both files: without `overrides.txt`, a CPU-only package replaces the GPU one. ffmpeg and
the models are also needed, see [HOW_IT_WORKS.md](HOW_IT_WORKS.md). On a new computer the
first call takes about 40 seconds longer while the GPU prepares itself. This happens once.

## Test page

    .venv/bin/python server.py

Open http://localhost:8200, upload a recording and read the result. Uploads are kept
in `recordings/` and transcripts in `output/`. **Summarise call** needs Ollama with the
`gemma4:12b` model. Press Ctrl+C to stop it and free the GPU.

## API

Start `server.py`, then try it in the browser at http://localhost:8200/docs, or from code:

    # 1. send a recording; add ?wait=true to get the result in one request
    curl -F "file=@recordings/call.mp3" -F "language=auto" -F "speakers=2" \
         -F "names=Henil,Priyank" http://localhost:8200/api/transcribe

    # 2. ask until status is "done"
    curl http://localhost:8200/api/jobs/JOB_ID

    # 3. summarise it, in English, Gujarati or Hindi
    curl -H "Content-Type: application/json" -d '{"job_id": "JOB_ID", "language": "English"}' \
         "http://localhost:8200/api/summarize?wait=true"

These three are used by the test page. For a frontend, use `/api/call` and
`/api/main-summary`, described in [API.md](API.md).

Programs on this computer need no key. Other computers on the network must send the key in
`api_key.txt`, which is created the first time the server starts. To change the key, delete
that file and restart. The firewall must also allow port 8200:

    sudo ufw allow from 192.168.0.0/24 to any port 8200 proto tcp

Do not open this port to the internet: the connection is not encrypted.

## Use from the terminal

    # one call; names in the order they first speak
    .venv/bin/python transcribe.py recordings/call.mp3 --names Henil,Priyank

    # every file in the folder
    .venv/bin/python transcribe.py recordings/

Results go to `output/` as `.txt` (to read) and `.json` (for other programs).

The language is chosen automatically between English, Hindi and Gujarati; anything
unclear is treated as Gujarati. Use `--language gu`, `hi` or `en` to set it yourself.

Other options: `--speakers 3`
for a conference call, `--device cpu` if the GPU is busy.

## Automatic names

Put a clear 5-20 second clip of one person speaking in `voices/`, named after
them (`voices/Henil.wav`). They are then recognised in every call. Anyone not
recognised takes a name from `--names`, or becomes "Speaker 1", "Speaker 2".

## Models (in `models/`)

| Job | Model |
|---|---|
| Speech to text, English | Whisper large-v3 (faster-whisper) |
| Speech to text, Gujarati and Hindi | LekhNayak/indic-whisper-turbo |
| Telling voices apart | 3D-Speaker ERes2Net (onnxruntime-gpu) |

If a recording is stereo with one person on each side, the side identifies the
speaker, which is more reliable than separating voices in a mono recording.
