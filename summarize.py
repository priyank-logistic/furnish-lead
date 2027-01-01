"""Summarise a finished transcript with a local model in Ollama.

  .venv/bin/python summarize.py "output/call.mp3.json" --language English

The instructions given to the model are in prompts/summary.txt (one call) and
prompts/main_summary.txt (all calls with one customer).
"""
import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OLLAMA = "http://127.0.0.1:11434/api/chat"
MODEL = "gemma4:12b"  # its "think" option is off: it took most of the time for a similar summary
LANGUAGES = ("English", "Gujarati", "Hindi")
MOST_CONTEXT = 32768  # tokens; more would not fit on the GPU next to Whisper
ANSWER_TOKENS = 3000  # room for the answer


def table(**fields):
    return {"type": "array", "items": {"type": "object", "properties": {k: {"type": "string"} for k in fields},
                                       "required": list(fields)}}


SHAPE = {"type": "object", "required": ["summary", "requests", "next_steps", "unclear"], "properties": {
    "summary": {"type": "string"}, "requests": table(who=1, what=1), "next_steps": table(who=1, what=1, when=1),
    "unclear": {"type": "array", "items": {"type": "string"}}}}

MAIN_FIELDS = ("requirement", "quote", "status", "next")
MAIN_SHAPE = {"type": "object", "required": list(MAIN_FIELDS),
              "properties": {k: {"type": "string"} for k in MAIN_FIELDS}}


def ask(prompt_file, shape, language, **content):
    """Fill one piece of content into a prompt and return the model's answer in the given shape."""
    if language not in LANGUAGES:
        raise ValueError(f"Choose one of: {', '.join(LANGUAGES)}.")
    (name, material), = content.items()
    # Indian scripts use about one token for every two characters; one for one is a safe limit.
    context = -(-(len(material) + 1000 + ANSWER_TOKENS) // 4096) * 4096
    if context > MOST_CONTEXT:
        raise ValueError("This is too long to summarise in one go.")
    prompt = (ROOT / "prompts" / prompt_file).read_text(encoding="utf-8").replace("{language}", language)
    prompt = prompt.replace("{%s}" % name, material)
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}], "think": False, "format": shape,
            "stream": False, "keep_alive": 0,  # free the GPU for the next transcription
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
        return json.loads(answer["message"]["content"])
    except (KeyError, json.JSONDecodeError) as err:
        raise ValueError("The summary was not finished. Please try again.") from err


def show(title, answer):
    """Print a summary in the terminal in a readable form."""
    print(f"\n== {title}")
    for name, value in answer.items():
        label = name.replace("_", " ").capitalize()
        if isinstance(value, list):
            print(f"{label}:" if value else f"{label}: -")
            for item in value:
                if isinstance(item, dict):
                    when = f" ({item['when']})" if item.get("when") else ""
                    item = f"{item['who']}: {item['what']}{when}"
                print(f"  - {item}")
        else:
            print(f"{label}: {value or '-'}")
    print(flush=True)


def summarize(result, language="English"):
    """Return {"summary", "requests", "next_steps", "unclear"} for a transcript from transcribe.py."""
    transcript = "\n".join(f"{line['speaker']}: {line['text']}" for line in result["lines"])
    if not transcript.strip():
        raise ValueError("There is no speech to summarise.")
    summary = ask("summary.txt", SHAPE, language, transcript=transcript)
    summary["language"] = language
    path = ROOT / "output" / f"{result['file']}.summary.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    show(f"Summary of {result['file']}", summary)
    return summary


def main_summary(calls, language="English"):
    """Combine call summaries, oldest first, into {"requirement", "quote", "status", "next"}.

    Each call is {"call_id", "summary"}, where summary is text or the result of summarize().
    """
    parts = []
    for number, call in enumerate(calls, 1):
        text = call["summary"]
        if not isinstance(text, str):
            text = json.dumps(text, ensure_ascii=False, indent=1)
        parts.append(f"Call {number} (id {call['call_id']}):\n{text}")
    answer = ask("main_summary.txt", MAIN_SHAPE, language, calls="\n\n".join(parts))
    show(f"Main summary of {len(calls)} call(s)", answer)
    return answer


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("transcript", type=Path, help="a .json file from output/")
    p.add_argument("--language", choices=LANGUAGES, default="English")
    a = p.parse_args()
    summarize(json.loads(a.transcript.read_text(encoding="utf-8")), a.language)
