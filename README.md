# furnish_lead

Turns call recordings into text that shows who said what:

    [00:00:03] Henil: ...
    [00:00:07] Priyank: ...

Everything runs on this computer. Recordings are not uploaded anywhere.

To understand or change the code, read [HOW_IT_WORKS.md](HOW_IT_WORKS.md).

## Test page

    .venv/bin/python server.py

Open http://localhost:8200, upload a recording and read the result. Uploads are kept
in `recordings/` and transcripts in `output/`. Press Ctrl+C to stop it and free the GPU.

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
| Telling voices apart | 3D-Speaker ERes2Net (sherpa-onnx) |

If a recording is stereo with one person on each side, the side identifies the
speaker, which is more reliable than separating voices in a mono recording.
