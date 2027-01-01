# How furnish_lead works

This project turns a call recording into text that shows who said what. Everything runs
on this computer. For the commands to run it, see [README.md](README.md).

## The big picture

    index.html  --upload-->  server.py  -->  transcribe.py  -->  output/*.txt and *.json
     (page)                  (receives)      (all the real work)

Two things happen to each recording, and then they are joined:

1. **Whisper** (speech to text) writes the words, with the time of each word.
2. A **voice model** works out who was speaking at each moment.
3. The code matches the two by time: this word was said at 0:22, Person 2 was speaking
   at 0:22, so this word belongs to Person 2.

## Files and folders

| Path | What it is |
|---|---|
| `transcribe.py` | The main program. Also works alone from the terminal |
| `summarize.py` | Writes the summaries with a local model |
| `prompts/summary.txt` | The instructions for the summary. Edit this freely |
| `prompts/main_summary.txt` | The instructions for the main summary of all calls. Edit this freely |
| `API.md` | How to use the API from a frontend on another computer |
| `TRANSCRIPTION_RND.md` | Research on other speech-to-text models |
| `api_key.txt` | The key other computers must send. Created by the server, never commit it |
| `server.py` | The API and the test page, on port 8200 |
| `index.html` | The test page: upload form, animation and result |
| `words.txt` | Business words that are often misspelled, and their correct form. Edit this freely |
| `requirements.txt`, `overrides.txt` | Python packages needed. Install with the command in README.md |
| `models/` | The AI models (about 4.5 GB) |
| `recordings/` | Call recordings, including uploads from the page |
| `voices/` | Optional voice samples, such as `Henil.wav`, for automatic names |
| `output/` | Finished transcripts |
| `.venv/` | Installed Python packages |

## The prompt file

`prompts/summary.txt` holds the instructions for the **summary**. Edit it to change what the
summary contains; the next summary uses it, with no restart. Keep `{language}` and
`{transcript}`, which the program fills in. To add a new section, also change `SHAPE` in
`summarize.py` and `showSummary` in `index.html`.

The speech models have no prompt. They turn sound into text or a voice fingerprint and do not
follow instructions. They are controlled by the settings below and by `words.txt`. Whisper's
own word hints (`hotwords`) were tested on a Gujarati call and made it worse.

## Summaries: summarize.py

1. The page sends the transcript's job id and the chosen language to `/api/summarize`.
2. `summarize` puts the transcript into the prompt and sends it to `gemma4:12b`, a
   model running in Ollama on this computer. The call text does not leave the computer.
3. The model must answer in a fixed form (`SHAPE`): summary, requests, next steps, unclear.
4. The result is shown on the page and saved as `output/<recording>.summary.json`.

The model's `think` option is off in `summarize.py`. With it on, the summary of an 8-minute
call took about 4 minutes instead of 42 seconds, and was similar. ComfyUI also slows summaries:
when it holds most of the GPU memory, the model runs mostly on the CPU.

Mistakes in the transcript can carry over into the summary. Very long calls are refused,
because they would not fit on the GPU. To use another Ollama model, change `MODEL`.

## Step by step: transcribe.py

`process()` runs these steps for each recording.

| Step | Function | What it does |
|---|---|---|
| 1. Read audio | `load_audio` | Uses ffmpeg to convert any format to 16 kHz sound |
| 2. Check stereo | `one_person_per_channel` | If each person is on their own side, the side identifies the speaker and step 5 is skipped |
| 3. Find language | `detect_language` | Listens to up to 5 parts of the call. Not clearly English or Hindi means Gujarati |
| 4. Write words | `transcribe` | Whisper gives each word with its start and end time |
| 5. Separate voices | `diarize`, `spectral_groups` | Works out who is speaking when |
| 6. Join | `speaker_of` | Gives each word to whoever was speaking at that time |
| 7. Tidy up | `fix_sentence_edges`, `join_fragments` | Fixes stray words given to the wrong person |
| 8. Correct words | `correct_words` | Gujarati and Hindi only: fixes misspellings listed in `words.txt` |
| 9. Add names | `match_voices` | Uses `voices/` samples first, then typed names, then "Speaker 1" |
| 10. Save | `process` | Writes the `.txt` and `.json` files |

Steps 4 and 5 run at the same time, both on the GPU. If the GPU is full or missing, they use
the CPU instead, which is slower. Only one Whisper model is loaded at a time, and it is
removed before the summary, because the summary model needs the memory. Finding speech and preparing the sound
are small jobs that always use the CPU.

### Step 4 in detail: writing the words

- English uses Whisper large-v3. Gujarati and Hindi use indic-whisper-turbo.
- Gujarati is processed in 8-second blocks and Hindi in 10-second blocks. Indian scripts use
  many tokens, and Whisper can write only about 440 per block, so long blocks lose speech.
  `max_length = 880` is what allows 440; the default allows only 224.
- Whisper sometimes invents text during silence ("Thank you for watching") or repeats one
  word again and again. The code detects and removes most of this.

### Step 5 in detail: separating the voices

1. Find the parts of the recording that contain speech.
2. About every 0.3 seconds, turn a 1.2-second piece of sound into a **voice fingerprint**, a
   list of numbers that is similar for the same person (`fingerprints`).
3. Group similar fingerprints. Each group is one person (`spectral_groups`).
4. Smooth the result, so the speaker does not jump back and forth too quickly.

## The API and page: server.py and index.html

| Address | What it does |
|---|---|
| `POST /api/call` | Send a recording, `call_id` and two names, get the transcript and summary together |
| `POST /api/main-summary` | Send the summaries of several calls, get requirement, quote, status and next |
| `POST /api/transcribe` | Send a recording, get a `job_id` |
| `POST /api/summarize` | Send a transcription `job_id`, or the conversation as `lines`, get a new `job_id` |
| `GET /api/jobs/{job_id}` | Check a job. `status` is `queued`, `processing`, `done` or `error` |
| `/docs` | Try all of these in the browser |

1. `transcribe_call` saves the recording in `recordings/` and starts a job.
2. `start` runs one job at a time, so the GPU does not run out of memory.
3. The page checks the job every 0.3 seconds and moves the animation.
4. When the job is done, `render` in `index.html` shows the conversation.

Jobs are kept in memory, so a `job_id` stops working when the server restarts. The saved files
in `output/` stay. See [README.md](README.md) for examples.

The page works only on this computer. Other computers can use the API with the key in
`api_key.txt`; `check_access` in `server.py` checks it. Do not open the page with VS Code
Live Server: it cannot process audio, and it can share this folder, including the
recordings, on your network.

## Models and where they came from

| Model | Used for | Folder in `models/` | Source |
|---|---|---|---|
| Whisper large-v3 (2.9 GB, MIT licence) | English text, finding the language | `whisper-large-v3/` | <https://huggingface.co/Systran/faster-whisper-large-v3> |
| indic-whisper-turbo (1.6 GB, MIT licence) | Gujarati and Hindi text | `indic-whisper-turbo/` | <https://huggingface.co/LekhNayak/indic-whisper-turbo> |
| 3D-Speaker ERes2Net (38 MB, licence not checked) | Voice fingerprints | `speaker-embedding.onnx` | <https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models> |
| gemma4:12b (8 GB, licence not checked) | Call summaries | in Ollama, not `models/` | `ollama pull gemma4:12b` |

The ERes2Net file is called `3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx` on
that page. Check its licence before commercial use. A small speech detector (Silero) comes
inside the `faster-whisper` package.

### Recreating indic-whisper-turbo

This model was converted after downloading, so a plain download will not work. In a
separate Python environment with `ctranslate2 transformers torch safetensors` installed:

    ct2-transformers-converter --model <downloaded folder> \
      --output_dir models/indic-whisper-turbo \
      --copy_files tokenizer.json preprocessor_config.json --quantization float16

### Main packages

| Package | Version in use | Job |
|---|---|---|
| faster-whisper | 1.2.1 | Runs the Whisper models |
| ctranslate2 | 4.9.5 | Fast engine used by faster-whisper |
| onnxruntime-gpu | 1.26.0 | Runs the voice fingerprint model on the GPU |
| kaldi-native-fbank | 1.24.0 | Prepares sound for the voice fingerprint model |
| numpy | 2.6.0 | Calculations |

ffmpeg must also be installed on the computer.

## Settings you can change

All of these are in `transcribe.py`, near the top unless noted.

| Setting | Now | Effect |
|---|---|---|
| `SWITCH_COST` | 0.3 | Higher gives fewer, longer turns. At 0.6 a short "Yes, ma'am" went to the wrong person |
| `GPU_BATCH` | 16 | Voice clips handled together on the GPU. Higher uses more GPU memory |
| `VOICE_MATCH` | 0.4 | Higher makes matching with `voices/` stricter |
| `REPLIES` | list of words | Short replies, such as "હા", that stay with the person who said them |
| `WHISPER_INDIC` | model folder | The model used for Gujarati and Hindi |
| `INDIC` | gu 8, hi 10 | Seconds per block for each language. See the test results below |
| `0.6` in `detect_language()` | 0.6 | How sure it must be before choosing English or Hindi |

## Test results for Gujarati and Hindi

Measured on 40 clips per language from the public FLEURS dataset, changed to sound like a
phone call. These clips were not used to choose the settings. Lower is better.

| Wrong words / wrong letters | 6 s blocks, 224 tokens | Current settings |
|---|---|---|
| Gujarati | 39.1% / 14.3% | 37.3% / 12.8% |
| Hindi | 33.5% / 18.4% | 29.0% / 15.8% |

A word counts as wrong even for a small spelling difference. Real calls can score differently.
Tried and rejected because they were worse: cutting blocks at pauses, word hints, and a
repetition penalty. Higher precision (`float16`) and a wider search made little difference.

## Known limits

- Short replies said while the other person is talking can go to the wrong person.
- Gujarati text still has wrong or misspelled words. Check names and numbers in the audio.
- "Not sure" for the number of people counted 3 on a 2-person call. Choose the number.
- Stereo recordings with one person per side give the most reliable speaker labels.

## Making changes safely

1. Change one thing at a time.
2. Restart `server.py` after changing a `.py` file. For `index.html`, refresh the page.
3. Test the Gujarati, Hindi and English recordings every time. A fix for one language can
   break another.
4. Compare the new text in `output/` with the old text before keeping the change. Running
   the same file again overwrites its transcript, so copy the old one first.
