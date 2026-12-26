"""Check that each figure in an answer appears in the tool results behind it.

Deterministic and free: it does not judge whether a figure is used correctly,
only that the model did not make it up."""
from __future__ import annotations

import re

CLOCK = re.compile(r"(?<!\d)\d{1,2}:\d{2}(?!\d)")
NUMBER = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")

ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                   "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
# only next to a unit: "three things to do" is not a figure
IN_WORDS = re.compile(rf"\b(?:({'|'.join(TENS)})(?:[- ]({'|'.join(ONES)}))?|({'|'.join(ONES)}))"
                      r"(?=\s*(?:%|percent|per cent|µg|ug/|micrograms?))", re.I)


def _digits(match) -> str:
    tens, ones, alone = (w and w.lower() for w in match.groups())
    return str(ONES[alone] if alone else TENS[tens] + ONES.get(ones, 0))


def _value(token: str) -> float:
    return float(token.replace(",", ""))


def _claims(answer: str) -> list[str]:
    text = re.sub(r"(?m)^\s*\d+[.)]\s", "", answer)           # list markers
    text = re.sub(r"\b(1|8|24)(?=[- ]?hour)", "", text)        # averaging periods
    text = re.sub(r"\^\{?-?\d+\}?", "", text)                  # exponents in units
    text = re.sub(r"(?i)(PM|पीएम)\s*(2\.5|10)\b|(N|एन)[\s-]?9[59]\b", "", text)   # names, not figures
    return NUMBER.findall(IN_WORDS.sub(_digits, text))


def check(answer: str, evidence: list[str]) -> dict:
    """{'checked': figures found in the answer, 'unsupported': those not in the evidence}.
    A figure may be a rounding of an evidence figure, or a fraction quoted as a percentage."""
    known = [_value(t) for e in evidence for t in NUMBER.findall(e)]
    known += [v * 100 for v in known if 0 < v < 1]
    # a clock time quoted from a timestamp is not a figure; "09" would not match "9"
    for clock in set(CLOCK.findall(answer)):
        if any(clock in e for e in evidence):
            answer = answer.replace(clock, "")
    claims = _claims(answer)
    unsupported = []
    for token in claims:
        value = _value(token)
        places = len(token.partition(".")[2])
        if not any(abs(round(v, places) - value) < 1e-9 for v in known):
            unsupported.append(token)
    return {"checked": len(claims), "unsupported": unsupported}


def evidence(events) -> list[str]:
    """What an answer may quote from: every tool result and what the user said."""
    out = []
    for event in events:
        for response in getattr(event, "get_function_responses", list)():
            out.append(str(response.response))
        if event.author == "user" and event.content and event.content.parts:
            out.extend(p.text for p in event.content.parts if getattr(p, "text", None))
    return out
