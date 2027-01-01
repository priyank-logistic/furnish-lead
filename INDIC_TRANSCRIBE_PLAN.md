# Plan: one speech-to-text model, Indic-Transcribe-core

**Status:** planned for later, not started. Written on 1 January 2027.
**Why:** one model for Gujarati, Hindi and English. In our test it made about half as many
mistakes in Gujarati and Hindi, and slightly more in English. See [TRANSCRIPTION_RND.md](TRANSCRIPTION_RND.md).

## What changes

| Part | Now | After |
|---|---|---|
| Gujarati and Hindi text | indic-whisper-turbo | **Indic-Transcribe-core** |
| English text, finding the language | Whisper large-v3 | **Indic-Transcribe-core** |
| Telling speakers apart | 3D-Speaker ERes2Net | No change |
| Summaries | gemma4:12b | No change |
| API addresses and JSON | | No change, so the frontend is not affected |

**Finding the language:** always limit the model to `gu`, `hi` and `en`
(`allowed_langs=["gu", "hi", "en"]`). Limited like this it was right on all 150 test clips and
4 calls; Whisper was right on 147 of the 150. Without the limit, its makers report only about
26% correct for Hindi.

**English costs:** 8.0% of words wrong against 4.9% for Whisper, or 5.3% against 4.1% on clips
without numbers. Core writes numbers as words ("one nine four oh six", not "19406") and
sometimes drops the apostrophe ("what s").

## Decide before starting

1. **Core or flex?** The plan uses core, which wrote more of the conversation. Flex can write
   English words in English letters ("WhatsApp", "sofa") but left out some speech. The steps
   are the same for both. Flex can also write numbers as digits, which helps with prices.
2. **Licence.** Read the licence of the base model, NVIDIA `canary-1b-v2`. Use inside the company
   is free under the Indic-Transcribe licence; offering it to other companies as an API needs
   written permission.
3. **Correct text for a real score.** Ask someone to type out 2 to 3 minutes of one Gujarati
   and one Hindi call. Without it we can only judge real calls by reading them.

## Already done

- Both models are downloaded to `../asr_test/models/core` and `../asr_test/models/flex`, 4.6 GB each.
- `../asr_test` has a working Python setup, the test clips, and scripts to run and score a model:
  `indic.py`, `base.py` and `score.py`.

**Do not delete `../asr_test` before this plan is finished.**

## Steps

### 1. Prepare
- Work on a new git branch. Leave the live server running on port 8200.
- Save the current output of the Gujarati, Hindi and English test calls for comparison.
- Copy `../asr_test/models/core` to `models/indic-transcribe-core`. Git already ignores `models/`.

### 2. Check that the packages work together (main risk)
- The new model needs `torch`, which came with CUDA 13 in the test. Our current packages use
  CUDA 12. They may not work in the same program.
- Try it in a **copy** of `.venv`, never in the live one: transcribe an English call, then a
  Gujarati call, in the same run, both on the GPU.
- If they clash, run the new model as a separate small program with its own `.venv`, and let
  `transcribe.py` call it.

### 3. Change `transcribe.py`
- In `write_words`, send all three languages to the new model, and use it in `detect_language`. Use its `AttentionAligner`, which
  gives each word a start and end time and handles long calls.
- Return words in the same form as now, `(start, end, " word")`, so the speaker steps still work.
- Free the GPU before the summary, as now.
- Keep the switch to the CPU when the GPU is full.
- Add one setting near the top to choose the old or new model, so going back is easy.
- Keep the old block-length and loop-removal code only for the old model.

### 4. Check `words.txt`
- It was written for the old model's mistakes. Compare results with and without it, and remove
  lines that now do harm.

### 5. Test on another port
Run `server.py --port 8201` and check each item:

| Check | Pass when |
|---|---|
| Test clips, scored with `score.py` | Words wrong: Gujarati about 16%, Hindi about 13% |
| Real Gujarati and Hindi calls | Text reads better than the saved output, with no missing parts |
| English call | Names, item numbers and prices are correct. If not, keep Whisper for English |
| Speaker names | No more mistakes than before |
| Silence, music and very short calls | No invented or repeated text |
| Stereo call, one person per side | Works |
| Summary and main summary | Products, prices (now written as words) and next steps are correct |
| Long call, ComfyUI memory free | About 35 seconds for a 7 min 47 s call, as now |
| Long call, ComfyUI holding memory | Finishes without an error |

### 6. Go live
- Update `requirements.txt`, `README.md` and `HOW_IT_WORKS.md`, then commit.
- Install the new packages in the live `.venv`, or switch to the tested copy.
- Restart the server when no call is being processed, and check the first few real calls.

### 7. Clean up after about a week without problems
- Delete `models/indic-whisper-turbo` (1.6 GB), `models/whisper-large-v3` (2.9 GB) and `../asr_test` (17 GB).

## Going back

Change the setting from step 3 to the old model and restart the server. Keep the old models and
the old `.venv` until step 7.
