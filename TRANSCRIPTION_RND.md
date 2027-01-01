# R&D: one speech-to-text model for English, Hindi and Gujarati

Researched and tested on 1 January 2027.

## Result

Use **Indic-Transcribe-core** for all three languages, as one model. It makes about half as many
mistakes as our current Gujarati and Hindi model. Whisper large-v3 is slightly better in
English, so it stays an option if English calls matter most. This is not in the live code yet.

## Our test

Percent of words wrong, lower is better. 50 clips per language from the public FLEURS
recordings, changed to sound like a phone call. The range in brackets shows the uncertainty.

| Model | Gujarati | Hindi | English |
|---|---|---|---|
| In use now | 36.2 (32-41) | 25.3 (21-30) | **4.9** (3-7) |
| Indic-Transcribe-core | **16.1** (13-19) | **12.5** (10-16) | 8.0 (6-10) |
| Indic-Transcribe-flex | 16.2 (13-19) | 12.8 (10-17) | 9.2 (7-12) |

- These are people reading aloud, not real calls. The new models may also have seen these
  public recordings in training, so the gain on real calls can be smaller.
- Part of the English gap is only style, such as "fifty" for "50". On the 38 clips without
  numbers it is 4.1 for Whisper, 5.3 for core and 6.7 for flex.
- Finding the language, limited to these three: core 150 of 150 clips, Whisper 147 of 150.

On two real Gujarati calls there is no correct text to score against, so these were only read:

- Both new models got words right that the current model garbled, such as "screenshot",
  "bookmark", "install" and "Let Me Furnish" (core).
- Flex in mixed mode writes English words in English letters, such as "WhatsApp", "logo", "sofa".
- Flex left out some speech that core wrote: 1,408 words against 1,479 on one call.
- Names and unclear parts are still wrong in places with both.

| For a 7 min 47 s call | Core | Flex |
|---|---|---|
| Writing the text | 20.5 s | 18.1 s |
| Text with a time for each word | 23.9 s | 21.6 s |
| GPU memory | 2.8 GB | 2.8 GB |

The test scripts and results are in `../asr_test`, outside this repository.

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

## Accuracy on real Indian phone calls

From [Voice of India](https://voiceofindia.ai/stt), by IIT Madras and Josh Talks. Word error,
lower is better. AI4Bharat, which helped make Indic-Transcribe, is also part of IIT Madras, so
this is not fully independent. It has no English scores.

Hindi, live board on 1 January 2027 (44 models):

| Place | Model | Word error |
|---|---|---|
| 1 | Indic-Transcribe-core | 2.37 |
| 2 | Microsoft MAI-Transcribe-2.5 | 2.47 |
| 4 | Sarvam Saaras v3 | 2.78 |
| 6 | Indic-Transcribe-flex | 3.00 |
| 11 | Gemini 3.5 Transcribe | 3.74 |
| 14 | ElevenLabs Scribe v3 | 4.88 |

Gujarati, from the [2026 paper](https://arxiv.org/html/2604.19151v4). It is older and does not
include Indic-Transcribe. The live Gujarati board could not be read; look at it in a browser.

| Model | Gujarati | Hindi |
|---|---|---|
| Sarvam Audio | 12.8 | 5.0 |
| Gemini 3 Pro | 15.8 | 6.0 |
| Amazon Transcribe | 17.7 | 6.8 |
| IndicConformer (older AI4Bharat model) | 18.0 | 8.2 |
| ElevenLabs Scribe v2 | 21.2 | 7.7 |
| Omnilingual 7B | 34.1 | 13.7 |
| GPT-4o Transcribe | 98.2 | 33.9 |

Do not compare numbers between these tables: the tests are different.

## Which to choose

- Calls must stay on our computer: Indic-Transcribe, core or flex.
- Cloud, Indian calls: Sarvam. It can also keep English words in English letters.
- Languages from around the world: ElevenLabs Scribe v3, but v2 was weak on Gujarati calls.

## Know before switching

- Core writes English words inside Hindi or Gujarati speech in the Indian script.
  [Flex](https://huggingface.co/bodhan-ai/indic-transcribe-flex) has a mixed mode that keeps them in English letters.
- Its own language detection is uneven, so keep our language step.
- Audio must be split into pieces of 30 seconds or less. It gives word times, which our
  speaker step needs. It does not separate speakers, so that step stays.
- Its licence allows use inside our company for free. Offering it to other companies as an API
  needs written permission. The licence of its base model, canary-1b-v2, was not checked.
- The download needs a Hugging Face login and accepting the terms.
- Free GPU memory first: ComfyUI was using about 10.7 of 16 GB.

## Next step

The change is planned for later. The steps are in [INDIC_TRANSCRIBE_PLAN.md](INDIC_TRANSCRIBE_PLAN.md).
