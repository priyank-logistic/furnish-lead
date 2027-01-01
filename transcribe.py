"""Transcribe call recordings to text, labelled by who is speaking.

  .venv/bin/python transcribe.py recordings/call.mp3 --names Henil,Priyank
  .venv/bin/python transcribe.py recordings/            # every file in the folder

How speakers are identified:
  * Stereo recording with one person per channel: the channel is the speaker.
  * Mono recording: speakers are separated by voice.
How speakers are named, in this order:
  1. voices/<name>.wav  - a sample of that person's voice (5-20 s, only them)
  2. --names A,B        - remaining speakers, in the order they first speak
  3. "Speaker 1", "Speaker 2", ...
"""
import argparse
import ctypes
import functools
import itertools
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
WHISPER = MODELS / "whisper-large-v3"            # English and other languages
WHISPER_INDIC = MODELS / "indic-whisper-turbo"  # trained on Hindi, Marathi and Gujarati
INDIC = {"gu": 8, "hi": 10, "mr": 8}  # language: seconds of audio per block, see transcribe()
EMBEDDING = MODELS / "speaker-embedding.onnx"
RATE = 16000
THREADS = max(1, (os.cpu_count() or 2) // 2)  # physical cores
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".amr", ".ogg", ".opus", ".aac", ".flac", ".3gp", ".mp4", ".webm"}
SENTENCE_END = (".", "?", "!", "\u0964")  # includes the Hindi full stop
REPLIES = set("""હા હાં હં હમ હમમ ઓકે બરાબર બરોબર અચ્છા જી ના ઠીક છે
हा हाँ हां हं हम हम्म ओके अच्छा जी ना नहीं ठीक है बिल्कुल सही""".split())
ENDINGS = set("""માં માંથી ને નું ની નો ના નાં થી એ ઓ વાળો વાળી વાળું વાળા
में को का की के से ने पर वाला वाली वाले""".split())  # may follow a word from words.txt
SWITCH_COST = 0.3  # higher = fewer, longer turns
GPU_BATCH = 16  # voice clips per step on the GPU; higher uses more memory
VOICE_MATCH = 0.4  # minimum cosine similarity; in tests same person 0.46-0.70, different 0.20-0.24


def load_audio(path):
    """Return float32 audio shaped (channels, samples) at 16 kHz."""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
         "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    if probe.returncode or not probe.stdout.strip():
        raise ValueError(f"not a readable audio file: {probe.stderr.strip()}")
    channels = min(int(probe.stdout.split()[0]), 2)
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "a:0", "-ac", str(channels),
         "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, channels).T.copy()


def one_person_per_channel(audio):
    """True when the two channels carry different voices rather than a copied mono mix."""
    if len(audio) != 2:
        return False
    left, right = audio
    if min(np.sqrt(np.mean(left**2)), np.sqrt(np.mean(right**2))) < 1e-4:
        return False  # one side is silent
    return abs(np.corrcoef(left, right)[0, 1]) < 0.5


@functools.lru_cache(maxsize=None)
def load_whisper(device, folder=WHISPER):
    # CTranslate2 finds the pip-installed CUDA libraries only if they are already loaded.
    if device != "cpu":
        for lib in sorted((Path(sys.prefix) / "lib").glob("python*/site-packages/nvidia/*/lib/*.so*")):
            try:
                ctypes.CDLL(str(lib), mode=ctypes.RTLD_GLOBAL)
            except OSError:
                pass
    from faster_whisper import WhisperModel
    if device != "cpu":
        try:
            model = WhisperModel(str(folder), device="cuda", compute_type="int8_float16")
            list(model.transcribe(np.zeros(RATE, np.float32), language="en")[0])
            return model
        except (RuntimeError, ValueError) as err:
            if device == "cuda":
                raise
            print(f"GPU unavailable ({err}); using CPU, which is slower.", file=sys.stderr)
    return WhisperModel(str(folder), device="cpu", compute_type="int8")


def detect_language(samples, device):
    """Choose between English, Hindi and Gujarati using clips from across the call.

    Whisper often mistakes Gujarati phone speech for Punjabi or Bengali, so anything that
    is not clearly English or Hindi is treated as Gujarati. Override with --language.
    """
    model, size = load_whisper(device), 30 * RATE
    starts = np.linspace(0, max(0, len(samples) - size), 5 if len(samples) > size else 1).astype(int)
    totals = {}
    for start in starts:
        for lang, prob in model.detect_language(samples[start:start + size])[2]:
            totals[lang] = totals.get(lang, 0) + prob / len(starts)
    # Spoken Hindi and Urdu are nearly the same, so Whisper splits its guess between them.
    totals["hi"] = totals.get("hi", 0) + totals.pop("ur", 0)
    for lang in ("en", "hi"):
        if totals.get(lang, 0) > 0.6:
            return lang
    return "gu"


def transcribe(samples, language, device, report=lambda stage, done=0: None):
    """Return the words as (start, end, text). Uses the CPU if the GPU runs out of memory."""
    try:
        return write_words(samples, language, device, report)
    except RuntimeError as err:
        if device != "auto" or "out of memory" not in str(err):
            raise
        print("GPU memory is full; writing the text on the CPU, which is slower.", file=sys.stderr)
    load_whisper.cache_clear()
    return write_words(samples, language, "cpu", report)


def write_words(samples, language, device, report):
    indic = language in INDIC
    model = load_whisper(device, WHISPER_INDIC if indic else WHISPER)
    # Indian scripts need so many tokens that Whisper's limit cuts blocks short and loses speech.
    # CTranslate2 allows only half of max_length for the text, so 880 gives 440 tokens, which
    # with the 4 start tokens just fits the model's 448. Short blocks then stay under it.
    if indic:
        model.max_length = 880
    segments, _ = model.transcribe(
        samples, language=language, word_timestamps=True, vad_filter=True,
        condition_on_previous_text=False, chunk_length=INDIC.get(language),
        # Retrying with randomness makes the Indic model write nonsense; loops are dropped below.
        temperature=0 if indic else [0, 0.2, 0.4, 0.6, 0.8, 1.0])
    words = []
    for s in segments:
        report("text", min(1, s.end * RATE / len(samples)))
        # Whisper invents stock phrases ("Thank you for watching.") on silence.
        # The Indic model instead loops ("છું છું છું ..."): real speech scores 1-2.5 here, loops 7+.
        if (s.no_speech_prob > 0.9 and s.avg_logprob < -0.5) or (indic and s.compression_ratio > 4):
            print(f"Skipped likely non-speech at {clock(s.start)}: {s.text.strip()[:60]}", file=sys.stderr)
            continue
        # A word cut by the block limit ends in U+FFFD; the next block repeats it.
        found = [(float(w.start), float(w.end), w.word) for w in s.words if "\ufffd" not in w.word]
        if found and not found[0][2].startswith(" "):
            found[0] = (*found[0][:2], " " + found[0][2])
        # A word placed before a long pause mid-sentence belongs after the pause.
        # Compare original times only, so earlier words are not dragged along.
        original = list(found)
        for i, (start, end, text) in enumerate(original[:-1]):
            following = original[i + 1][0]
            if following - end > 1.5 and not text.rstrip().endswith(SENTENCE_END):
                found[i] = (max(end, following - min(end - start, 0.4)), following, text)
        words += found
    # Shorter loops: the same word six or more times in a row is kept once.
    runs = [list(run) for _, run in itertools.groupby(words, key=lambda w: w[2].strip())]
    return [w for run in runs for w in (run[:1] if len(run) >= 6 else run)]


def load_corrections():
    """Read words.txt as {wrong spelling: correct word}."""
    file, fixes = ROOT / "words.txt", {}
    for line in file.read_text(encoding="utf-8").splitlines() if file.exists() else []:
        right, equals, wrong = line.partition("=")
        if equals and not line.lstrip().startswith("#"):
            fixes.update({w.strip(): right.strip() for w in wrong.split(",") if w.strip()})
    return fixes


def correct_words(words, fixes):
    """Replace listed misspellings, keeping punctuation and endings such as "માં"."""
    def fix(text):
        core = text.strip(" .,?!\u0964")
        for cut in range(len(core), 0, -1):
            if core[:cut] in fixes and (cut == len(core) or core[cut:] in ENDINGS):
                return text.replace(core, fixes[core[:cut]] + core[cut:], 1)
        return text
    return [(start, end, fix(text), *rest) for start, end, text, *rest in words]


def fix_sentence_edges(words):
    """Give a stray first or last word of a sentence to whoever says the rest of it."""
    words, start = list(words), 0
    for i, word in enumerate(words):
        if not word[2].rstrip().endswith(SENTENCE_END) and i != len(words) - 1:
            continue
        if i - start >= 2:
            for edge, near, beyond in ((start, start + 1, start + 2), (i, i - 1, i - 2)):
                if words[edge][3] != words[near][3] == words[beyond][3]:
                    words[edge] = (*words[edge][:3], words[near][3])
        start = i + 1
    return words


def diarize(samples, speakers, device):
    """Find who speaks when, as (start, end, speaker) turns.

    Every 0.3 s of speech gets a voice fingerprint. Fingerprints are grouped by spectral
    clustering, which copes with one person doing most of the talking, and then smoothed
    so the speaker does not flicker between neighbouring moments.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    speech = get_speech_timestamps(samples, VadOptions(min_silence_duration_ms=250, speech_pad_ms=60,
                                                       min_speech_duration_ms=150))
    window, hop = int(1.2 * RATE), int(0.3 * RATE)
    spots = []  # (centre, region) of each step
    for region, part in enumerate(speech):
        steps = max(1, round((part["end"] - part["start"]) / hop))
        width = (part["end"] - part["start"]) / steps
        spots += [(part["start"] + (i + 0.5) * width, region, width) for i in range(steps)]
    if not spots:
        return []

    def clip(spot):
        # Stay inside the stretch of speech so a pause or the next person is not mixed in.
        centre, region, _ = spot
        low, high = speech[region]["start"], speech[region]["end"]
        start = int(max(low, min(centre - window / 2, high - window)))
        return samples[start:min(high, start + window)]

    prints = fingerprints([clip(s) for s in spots], device)
    # Very short clips give poor fingerprints: label them, but do not let them shape the groups.
    solid = np.array([len(clip(s)) >= 0.8 * window for s in spots])
    if speakers == 1 or solid.sum() < 8:
        groups = np.zeros((1, prints.shape[1])) + prints.mean(axis=0)
    else:
        labels = spectral_groups(prints[solid], speakers)
        groups = np.array([prints[solid][labels == k].mean(axis=0) for k in np.unique(labels)])
    groups /= np.linalg.norm(groups, axis=1, keepdims=True)
    scores = prints @ groups.T

    # Best path through the call, with a cost for changing speaker that is lower after a pause.
    total, back = scores[0].copy(), []
    for i in range(1, len(spots)):
        gap = (speech[spots[i][1]]["start"] - speech[spots[i - 1][1]]["end"]) / RATE \
            if spots[i][1] != spots[i - 1][1] else 0
        cost = SWITCH_COST * (0.3 if gap > 0.25 else 1)
        stay, best = total, int(total.argmax())
        change = total[best] - cost
        back.append(np.where(stay >= change, np.arange(len(groups)), best))
        total = np.maximum(stay, change) + scores[i]
    path = [int(total.argmax())]
    for step in reversed(back):
        path.append(int(step[path[-1]]))
    path.reverse()

    turns = []
    for (centre, region, width), spk in zip(spots, path):
        start, end = (centre - width / 2) / RATE, (centre + width / 2) / RATE
        if turns and turns[-1][2] == spk and start - turns[-1][1] < 0.05:
            turns[-1] = (turns[-1][0], end, spk)
        else:
            turns.append((start, end, spk))
    return turns


def spectral_groups(prints, count, most=6):
    """Group voice fingerprints into `count` speakers (0 = work out how many)."""
    alike = prints @ prints.T
    keep = max(8, len(alike) // 10)  # connect each clip only to those most like it
    links = np.where(alike >= np.partition(alike, -keep, axis=1)[:, [-keep]], np.maximum(alike, 0), 0)
    links = (links + links.T) / 2
    degree = np.sqrt(links.sum(axis=1))
    values, vectors = np.linalg.eigh(links / np.outer(degree, degree))
    values, vectors = values[::-1], vectors[:, ::-1]
    if not count:
        count = int(np.argmax(values[:most] - values[1:most + 1])) + 1
    if count == 1:
        return np.zeros(len(prints), int)
    points = vectors[:, :count]
    points = points / np.maximum(np.linalg.norm(points, axis=1, keepdims=True), 1e-9)
    centres = [points[0]]
    while len(centres) < count:  # start from the points furthest from each other
        centres.append(points[np.argmax(np.min([((points - c) ** 2).sum(1) for c in centres], axis=0))])
    centres = np.array(centres)
    for _ in range(50):
        labels = ((points[:, None] - centres) ** 2).sum(-1).argmin(1)
        centres = np.array([points[labels == k].mean(axis=0) if (labels == k).any() else centres[k]
                            for k in range(count)])
    return labels


def join_fragments(words):
    """Return 1-3 word fragments to the speaker they interrupt, unless they are real replies.

    Indian-language output has no punctuation, so sentence edges cannot be used for this.
    """
    runs = []
    for word in words:
        if runs and runs[-1][-1][3] == word[3]:
            runs[-1].append(word)
        else:
            runs.append([word])
    for before, run, after in zip(runs, runs[1:], runs[2:]):
        unbroken = run[0][0] - before[-1][1] < 0.3 and after[0][0] - run[-1][1] < 0.3
        reply = all(w[2].strip(" .,?!\u0964") in REPLIES for w in run)
        if len(run) <= 3 and unbroken and not reply and before[-1][3] == after[0][3]:
            run[:] = [(*w[:3], before[-1][3]) for w in run]
    return [w for run in runs for w in run]


def speaker_of(start, end, turns):
    """The speaker of a word: the shortest turn covering most of it, else the nearest turn.

    Preferring the shortest keeps brief replies made while the other person is talking.
    """
    def overlap(turn):  # negative values measure the gap
        return min(end, turn[1]) - max(start, turn[0])
    covering = [t for t in turns if overlap(t) > 0.6 * (end - start)]
    if covering:
        return min(covering, key=lambda t: t[1] - t[0])[2]
    return max(turns, key=overlap)[2]


@functools.lru_cache(maxsize=None)
def load_embedder(device):
    """Return (voice fingerprint model, whether it runs on the GPU)."""
    import onnxruntime as ort
    ort.set_default_logger_severity(3)  # errors only
    options = ort.SessionOptions()
    options.log_severity_level = 3
    options.intra_op_num_threads = 1  # fingerprints() runs several clips side by side instead
    if device != "cpu":
        ort.preload_dlls(directory="")  # the pip-installed CUDA libraries
        # DEFAULT avoids long tuning for each new clip length.
        gpu = {"cudnn_conv_algo_search": "DEFAULT", "arena_extend_strategy": "kSameAsRequested"}
        model = ort.InferenceSession(str(EMBEDDING), options, providers=[("CUDAExecutionProvider", gpu),
                                                                         "CPUExecutionProvider"])
        if "CUDAExecutionProvider" in model.get_providers():
            return model, True
        if device == "cuda":
            raise RuntimeError("speaker separation could not start on the GPU; see Setup in README.md")
        print("GPU unavailable for speaker separation; using CPU, which is slower.", file=sys.stderr)
    return ort.InferenceSession(str(EMBEDDING), options, providers=["CPUExecutionProvider"]), False


def voice_features(samples):
    """The sound picture the fingerprint model was trained on: 80 mel bands every 10 ms."""
    import kaldi_native_fbank as knf
    options = knf.FbankOptions()
    options.frame_opts.samp_freq = RATE
    options.frame_opts.dither = 0
    options.frame_opts.snip_edges = False
    options.mel_opts.num_bins = 80
    options.mel_opts.low_freq = 20
    options.mel_opts.high_freq = -400
    options.energy_floor = 0
    bank = knf.OnlineFbank(options)
    bank.accept_waveform(RATE, samples)
    bank.input_finished()
    frames = np.array([bank.get_frame(i) for i in range(bank.num_frames_ready)], np.float32)
    return frames - frames.mean(axis=0)


def fingerprints(clips, device):
    """One voice fingerprint per clip, as rows of length 1."""
    model, on_gpu = load_embedder(device)
    with ThreadPoolExecutor(THREADS) as pool:
        features = list(pool.map(voice_features, clips))
        prints = None
        if on_gpu:
            try:
                prints = gpu_prints(model, features)
            except Exception as err:  # most often another program has filled the GPU memory
                if device == "cuda":
                    raise
                print(f"GPU failed during speaker separation ({err}); using CPU.", file=sys.stderr)
                model, _ = load_embedder("cpu")
        if prints is None:
            prints = np.array(list(pool.map(lambda f: model.run(None, {"x": f[None]})[0][0], features)))
    return prints / np.linalg.norm(prints, axis=1, keepdims=True)


def gpu_prints(model, features):
    import onnxruntime as ort
    batches = []  # only clips of equal length can share a batch
    order = sorted(range(len(features)), key=lambda i: len(features[i]))
    for _, same in itertools.groupby(order, key=lambda i: len(features[i])):
        same = list(same)
        batches += [same[i:i + GPU_BATCH] for i in range(0, len(same), GPU_BATCH)]
    release = ort.RunOptions()
    release.add_run_config_entry("memory.enable_memory_arena_shrinkage", "gpu:0")
    prints = [None] * len(features)
    for batch in batches:
        # The last batch hands spare GPU memory back for the text and summary models.
        found = model.run(None, {"x": np.stack([features[i] for i in batch])},
                          release if batch is batches[-1] else None)[0]
        for i, vector in zip(batch, found):
            prints[i] = vector
    return np.array(prints)


def match_voices(clips, device):
    """Map speaker id -> saved name, best matches first, each name used once."""
    files = [f for f in sorted((ROOT / "voices").iterdir()) if f.suffix.lower() in AUDIO_EXT]
    if not files:
        return {}
    clips = {spk: clip for spk, clip in clips.items() if len(clip) >= RATE}
    prints = fingerprints([load_audio(f).mean(axis=0) for f in files] + list(clips.values()), device)
    saved = dict(zip([f.stem for f in files], prints))
    scores = sorted(((float(vector @ vec), spk, name)
                     for spk, vector in zip(clips, prints[len(files):])
                     for name, vec in saved.items()), reverse=True)
    names = {}
    for score, spk, name in scores:
        if score >= VOICE_MATCH and spk not in names and name not in names.values():
            names[spk] = name
    return names


def clock(seconds):
    s = int(seconds)
    return f"{s // 3600:02}:{s % 3600 // 60:02}:{s % 60:02}"


def process(path, args, report=lambda stage, done=0: None):
    """Transcribe one file, save it in output/ and return the result.

    report(stage, fraction) is called as work moves through language, text and speakers.
    """
    audio = load_audio(path)
    report("language")
    language = args.language or detect_language(audio.mean(axis=0), args.device)
    if language in INDIC:
        load_whisper.cache_clear()  # the language model is finished; keep one model on the GPU
    report("text")
    if one_person_per_channel(audio):
        method = "stereo channels"
        words, clips = [], {}
        for spk, channel in enumerate(audio):
            found = transcribe(channel, language, args.device, report)
            words += [(*w, spk) for w in found]
            if found:
                clips[spk] = np.concatenate([channel[int(a * RATE):int(b * RATE)] for a, b, _ in found])
    else:
        method = "voice separation"
        mono = audio.mean(axis=0)
        with ThreadPoolExecutor(1) as pool:  # find speakers while the text is written
            pending = pool.submit(diarize, mono, args.speakers, args.device)
            found = transcribe(mono, language, args.device, report)
            report("speakers")
            turns = pending.result()
        turns = turns or [(0, len(mono) / RATE, 0)]
        words = fix_sentence_edges([(*w, speaker_of(w[0], w[1], turns)) for w in found])
        if language in INDIC:
            words = join_fragments(words)
        clips = {spk: np.concatenate([mono[int(a * RATE):int(b * RATE)] for a, b, s in turns if s == spk])
                 for spk in {t[2] for t in turns}}

    load_whisper.cache_clear()  # leave the GPU to the summary model
    words.sort(key=lambda w: w[0])
    if language in INDIC:
        words = correct_words(words, load_corrections())
    names = match_voices(clips, args.device)
    spare = [n for n in args.names if n not in names.values()]
    for spk in dict.fromkeys(w[3] for w in words):
        if spk not in names:
            names[spk] = spare.pop(0) if spare else f"Speaker {len(names) + 1}"

    lines = []
    for start, end, text, spk in words:
        if lines and lines[-1]["speaker"] == names[spk] and start - lines[-1]["end"] < 2:
            lines[-1]["text"] += text
            lines[-1]["end"] = round(end, 2)
        else:
            lines.append({"speaker": names[spk], "start": round(start, 2), "end": round(end, 2), "text": text})
    for line in lines:
        line["text"] = line["text"].strip()

    out = ROOT / "output" / path.name
    text = "\n".join(f"[{clock(l['start'])}] {l['speaker']}: {l['text']}" for l in lines)
    Path(f"{out}.txt").write_text(text + "\n", encoding="utf-8")
    result = {"file": path.name, "language": language, "speaker_method": method, "lines": lines}
    Path(f"{out}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n== {path.name} | language: {language} | speakers by: {method}\n{text}\n-> {out}.txt")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", type=Path, help="audio file or folder")
    p.add_argument("--names", default="", help="comma-separated, in the order they first speak")
    p.add_argument("--language", help="gu, hi, en ... (default: choose between these three)")
    p.add_argument("--speakers", type=int, default=2, help="people on the call; 0 = detect (default: 2)")
    p.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    args = p.parse_args()
    args.names = [n.strip() for n in args.names.split(",") if n.strip()]

    files = sorted(f for f in args.input.iterdir() if f.suffix.lower() in AUDIO_EXT) \
        if args.input.is_dir() else [args.input]
    if not files or not files[0].exists():
        sys.exit(f"No audio found at {args.input}")
    failed = 0
    for f in files:
        try:
            process(f, args)
        except (ValueError, subprocess.CalledProcessError) as err:
            failed += 1
            print(f"FAILED {f.name}: {err}", file=sys.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
