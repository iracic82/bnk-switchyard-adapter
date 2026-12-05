"""A small workload with answers that can be checked exactly, for real models.

Each task is one request. Easy tasks are the kind of step an agent sends most often (extract,
classify, convert). Hard tasks need several steps of reasoning and have one right answer, so a
wrong one is counted without a grader model. The expected values were computed, not judged.

The model is asked to end with a line `ANSWER: <value>`; only that line is graded. Numbers are
compared as numbers, text without case, accents or punctuation.

The split between easy and hard is this file's own label. It is used to report where each run
lost answers, never to decide routing: Switchyard's judge sees the prompt and nothing else.
"""

import re
import unicodedata

SUFFIX = ("\n\nWork it out briefly, in plain text, then finish with one line in the form "
          "`ANSWER: <value>` and nothing after it.")

EASY = [
    ("Extract the order number from: 'Hi, my order 88231 arrived damaged.'", "88231"),
    ("Which HTTP status code means not found?", "404"),
    ("Convert 72 degrees Fahrenheit to Celsius, rounded to the nearest whole number.", "22"),
    ("Translate 'good morning' into Spanish.", "buenos dias"),
    ("Classify this message as billing, technical or other: 'I was charged twice.'", "billing"),
    ('How many items are in this JSON list? ["apple", "pear", "plum"]', "3"),
    ("Spell the word 'debug' backwards.", "gubed"),
    ("What is 17 + 26?", "43"),
    ("Which number is larger, 0.7 or 0.65?", "0.7"),
    ("What is the default TCP port for HTTPS?", "443"),
    ("Which day of the week comes after Tuesday?", "wednesday"),
    ("What is the file extension of 'report.final.pdf'? Give it without the dot.", "pdf"),
    ("What is the capital of France?", "paris"),
    ("How many minutes are there in three hours?", "180"),
]

HARD = [
    ("A token bucket holds 100 tokens, starts full and refills at 10 tokens per second. Requests "
     "arrive at a steady 25 per second and each needs one token; a request with no token is "
     "dropped. How many requests are served in the first 20 seconds?", "300"),
    ("Five jobs take 7, 3, 8, 2 and 5 minutes. They are handed out in that order to two workers: "
     "each job goes to the worker that becomes free first, and worker 1 takes the first job. "
     "At what minute does the last job finish?", "14"),
    ("Three invoice lines are 1.004, 2.004 and 3.004. Report A rounds each line to two decimals "
     "and then adds them. Report B adds them and then rounds to two decimals. By how many cents "
     "do the two totals differ?", "1"),
    ("A recursive scheduler costs T(n) = 2*T(n/2) + n with T(1) = 1. What is T(16)?", "80"),
    ("What is 7 to the power 222, modulo 13?", "12"),
    ("A client makes up to 4 attempts for each request. Each attempt fails independently with "
     "probability 0.5. Out of 1,600 requests, how many are expected to fail on every attempt?", "100"),
    ("A job starts every 45 minutes, the first at 00:00. How many runs start strictly before "
     "12:00 on that day?", "16"),
    ("An account balance is 100. Worker A reads it, adds 30 and writes the result. Worker B reads "
     "it, subtracts 50 and writes the result. Both read before either writes, and A writes "
     "first. What is the final balance?", "50"),
    ("Five services are db, cache, api, web and queue. db starts before api. cache starts before "
     "api. api starts before web. db starts before queue. web starts before queue. How many "
     "different start orders satisfy all five rules?", "2"),
    ("A service writes 1,500 log lines per second, 240 bytes each on average. How many gibibytes "
     "(2^30 bytes) is that in 24 hours, rounded to the nearest whole number?", "29"),
    ("p95 latency was 400 ms. It dropped by 20 percent and then rose by 25 percent. What is it "
     "now, in milliseconds?", "400"),
    ("How many integers from 1 to 1000 inclusive are divisible by 6 or by 15, but not by both?", "166"),
]


def tasks():
    out = []
    for hard, group in ((False, EASY), (True, HARD)):
        for i, (prompt, answer) in enumerate(group):
            out.append({"id": f"{'h' if hard else 'e'}{i + 1}", "hard": hard,
                        "prompt": prompt + SUFFIX, "answer": answer})
    return out


def _norm(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9. ]", "", text.casefold()).strip().rstrip(".").strip()


def _number(text):
    m = re.fullmatch(r"-?\d+(\.\d+)?", text.replace(",", "").split(" ")[0]) if text else None
    return float(m.group(0)) if m else None


def grade(reply, answer):
    """True when the reply's last ANSWER line carries the expected value."""
    lines = re.findall(r"ANSWER:\s*(.+)", reply or "", flags=re.IGNORECASE)
    if not lines:
        return False
    got, want = _norm(lines[-1]), _norm(answer)
    a, b = _number(got), _number(want)
    if b is not None:
        return a is not None and abs(a - b) < 1e-9
    return got == want
