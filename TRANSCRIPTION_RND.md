# R&D: one speech-to-text model for English, Hindi and Gujarati

Researched on 1 January 2027. Nothing here has been tested on our own recordings yet.

## Decision so far

Test **Indic-Transcribe-core** first. It is one model for all three languages, handles mixed
speech, and runs on our own computer. Setup is postponed.

## What we use now

- Whisper large-v3 for English, and indic-whisper-turbo for Hindi and Gujarati.
- One language is chosen for the whole call, so a wrong choice or a change of language
  during the call can hurt the result.
- Our own test: 37.3% of Gujarati words and 29.0% of Hindi words were wrong.

## Options that cover all three languages

| Model | Runs on | Languages | Speaker labels | Price |
|---|---|---|---|---|
| [Indic-Transcribe-core](https://huggingface.co/bodhan-ai/indic-transcribe-core) | Our PC | 25: Indian languages and Indian English | No | No API fee |
| [Omnilingual ASR](https://github.com/facebookresearch/omnilingual-asr) (Meta) | Our PC | 1,600+ | None found | No API fee |
| [Sarvam Saaras v4](https://docs.sarvam.ai/api-reference-docs/getting-started/models/saaras) | Cloud | 22 Indian and English | Yes | [About ₹35/hour](https://www.sarvam.ai/api-pricing) with speakers |
| [ElevenLabs Scribe v3](https://elevenlabs.io/docs/overview/capabilities/speech-to-text) | Cloud | 90+ | Yes, up to 32 | [$0.20/hour](https://elevenlabs.io/pricing/api) |
| [Soniox](https://docs.soniox.com/stt/concepts/supported-languages) | Cloud | 60+ | Yes | [About $0.10/hour](https://soniox.com/pricing) |

[Deepgram Nova-3](https://developers.deepgram.com/docs/models-languages-overview) also lists all three.

Not suitable: [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) has no Gujarati, and
[IndicConformer](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual) has no English.

## Published accuracy (word error, lower is better)

| Model | Gujarati | Hindi |
|---|---|---|
| Indic-Transcribe-core | 9.2 | 3.5 |
| Sarvam Saaras v3 (older version) | 9.7 | 3.8 |
| Gemini 3 Pro | 18.1 | 9.3 |
| Omnilingual 7B | 32.0 | 9.6 |

These come from the makers of Indic-Transcribe, with a score that forgives spelling
differences. Do not compare them with our 37.3% and 29.0%. No English score is given there.

## Which to choose

- Calls must stay on our computer: Indic-Transcribe-core.
- Cloud, Indian calls: Sarvam. It can also keep English words in English letters.
- Languages from around the world: ElevenLabs Scribe v3.

## Before switching to Indic-Transcribe-core

- English words inside Hindi or Gujarati speech are written in the Indian script.
- Audio must be split into pieces of 30 seconds or less. It gives word times, which our
  speaker step needs. It does not separate speakers, so that step stays.
- It has its own licence. Commercial use is allowed, but offering it to others as an API can
  need written permission. Read the licence first.
- The download needs a Hugging Face login and accepting the terms.
- Free GPU memory first: ComfyUI was using about 10.7 of 16 GB.

## Next step

Run it on our Gujarati, Hindi and English recordings and compare with the current text. Keep
Whisper for English until the test shows the new model is as good.
