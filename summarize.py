"""Summarise a finished transcript with a local reasoning model in Ollama.

  .venv/bin/python summarize.py "output/call.mp3.json" --language English

The instructions given to the model are in prompts/summary.txt.
"""
import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OLLAMA = "http://127.0.0.1:11434/api/chat"
MODEL = "gemma4:12b"
LANGUAGES = ("English", "Gujarati", "Hindi")
MOST_CONTEXT = 32768  # tokens; more would not fit on the GPU next to Whisper
ANSWER_TOKENS = 6000  # room for the model's reasoning and its answer


def table(**fields):
    return {"type": "array", "items": {"type": "object", "properties": {k: {"type": "string"} for k in fields},
                                       "required": list(fields)}}


SHAPE = {"type": "object", "required": ["summary", "requests", "next_steps", "unclear"], "properties": {
    "summary": {"type": "string"}, "requests": table(who=1, what=1), "next_steps": table(who=1, what=1, when=1),
    "unclear": {"type": "array", "items": {"type": "string"}}}}


def summarize(result, language="English"):
    """Return {"summary", "requests", "next_steps", "unclear"} for a transcript from transcribe.py."""
    if language not in LANGUAGES:
        raise ValueError(f"Choose one of: {', '.join(LANGUAGES)}.")
    transcript = "\n".join(f"{line['speaker']}: {line['text']}" for line in result["lines"])
    if not transcript.strip():
        raise ValueError("There is no speech to summarise.")
    # Indian scripts use about one token for every two characters; one for one is a safe limit.
    context = -(-(len(transcript) + 1000 + ANSWER_TOKENS) // 4096) * 4096
    if context > MOST_CONTEXT:
        raise ValueError("This call is too long to summarise in one go.")
    prompt = (ROOT / "prompts" / "summary.txt").read_text(encoding="utf-8")
    prompt = prompt.replace("{language}", language).replace("{transcript}", transcript)
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}], "think": True, "format": SHAPE,
            "stream": False, "keep_alive": "1m",
            "options": {"temperature": 0.2, "num_ctx": context, "num_predict": ANSWER_TOKENS}}
    request = urllib.request.Request(OLLAMA, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as err:
        detail = json.loads(err.read() or b"{}").get("error", err.reason)
        raise ValueError(f"The summary model reported a problem: {detail}") from err
    except OSError as err:
        raise ValueError("Cannot reach Ollama. Check that it is running.") from err
    try:
        summary = json.loads(answer["message"]["content"])
    except (KeyError, json.JSONDecodeError) as err:
        raise ValueError("The summary was not finished. Please try again.") from err
    summary["language"] = language
    path = ROOT / "output" / f"{result['file']}.summary.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("transcript", type=Path, help="a .json file from output/")
    p.add_argument("--language", choices=LANGUAGES, default="English")
    a = p.parse_args()
    print(json.dumps(summarize(json.loads(a.transcript.read_text(encoding="utf-8")), a.language),
                     ensure_ascii=False, indent=2))
