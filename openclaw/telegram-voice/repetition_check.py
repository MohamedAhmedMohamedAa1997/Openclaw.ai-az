#!/usr/bin/env python3
"""Repetition check for the gateway agent (port of the app bridge's
check_repetition — same normalization, Jaccard + phrase-run scoring,
same thresholds).

Usage: repetition_check.py "فكرة أو سكربت"
Prints: verdict (جديد / قريب / مكرر) + up to 3 matches with scores.
Sources: ideas bank + delivered scripts 1-90 + dostour titles.

Run this BEFORE promoting any new idea/script — never skip it.
No network, no model calls.
"""
import re
import sys
from pathlib import Path

WORKSPACE = Path("/home/hatch/workspace")
IDEAS_BANK_FILE = WORKSPACE / "tasak_future_ideas_bank.md"
TASAK_VIDEOS = WORKSPACE / "tasak_videos"
DOSTOUR_FILE = WORKSPACE / "dostour_alqanah.txt"

_AR_DIACRITICS = re.compile(r"[\u064b-\u0652\u0670\u0640]")


def _norm_ar(text):
    text = _AR_DIACRITICS.sub("", str(text or ""))
    text = (text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
            .replace("ة", "ه").replace("ى", "ي"))
    text = re.sub(r"[^\w\s]", " ", text)
    return set(w for w in text.split() if len(w) > 1)


def _norm_ar_list(text):
    text = _AR_DIACRITICS.sub("", str(text or ""))
    text = (text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
            .replace("ة", "ه").replace("ى", "ي"))
    text = re.sub(r"[^\w\s]", " ", text)
    return [w for w in text.split() if len(w) > 1]


def _max_phrase_run(idea_words, item_words):
    if not idea_words or not item_words:
        return 0
    best = 0
    item_joined = " " + " ".join(item_words) + " "
    for start in range(len(idea_words)):
        for end in range(start + 3, len(idea_words) + 1):
            phrase = " " + " ".join(idea_words[start:end]) + " "
            if phrase in item_joined:
                best = max(best, end - start)
            else:
                break
    return best


def check_repetition(idea):
    words = _norm_ar(idea)
    idea_list = _norm_ar_list(idea)
    if not words:
        return {"verdict": "empty", "matches": []}
    scored = []
    try:
        lines = [l.strip() for l in IDEAS_BANK_FILE.read_text(
            encoding="utf-8").splitlines() if l.strip()]
    except Exception:
        lines = []
    for line in lines:
        other = _norm_ar(line)
        if not other:
            continue
        inter = len(words & other)
        union = len(words | other)
        score = inter / union if union else 0.0
        if score >= 0.25:
            scored.append({"source": "بنك الأفكار", "text": line[:160],
                           "score": round(score, 2)})
    corpus = []
    try:
        for path in sorted(TASAK_VIDEOS.glob("video*_script.txt")):
            try:
                corpus.append({"file": path.name,
                               "text": path.read_text(encoding="utf-8")[:800]})
            except Exception:
                continue
    except Exception:
        pass
    try:
        for i, line in enumerate(DOSTOUR_FILE.read_text(
                encoding="utf-8").splitlines()):
            if line.strip():
                corpus.append({"file": f"الدستور:سطر {i + 1}",
                               "text": line[:20000]})
    except Exception:
        pass
    for item in corpus:
        other = _norm_ar(item["text"])
        if not other:
            continue
        inter = len(words & other)
        union = len(words | other)
        score = inter / union if union else 0.0
        run = _max_phrase_run(idea_list, _norm_ar_list(item["text"]))
        if run >= 4:
            score = max(score, 0.85)
        elif run == 3:
            score = max(score, 0.45)
        if score >= 0.25:
            scored.append({"source": item["file"],
                           "text": item["text"][:160].replace("\n", " "),
                           "score": round(score, 2)})
    scored.sort(key=lambda m: -m["score"])
    top = scored[:3]
    if top and top[0]["score"] >= 0.5:
        verdict = "مكرر"
    elif top and top[0]["score"] >= 0.32:
        verdict = "قريب"
    else:
        verdict = "جديد"
    return {"verdict": verdict, "matches": top}


def main():
    idea = " ".join(sys.argv[1:]).strip()
    if not idea:
        idea = sys.stdin.read().strip()
    if not idea:
        print("usage: repetition_check.py \"فكرة أو سكربت\"", file=sys.stderr)
        sys.exit(2)
    res = check_repetition(idea)
    print(f"الحكم: {res['verdict']}")
    for m in res["matches"]:
        print(f"- [{m['score']}] {m['source']}: {m['text']}")


if __name__ == "__main__":
    main()
