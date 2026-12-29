"""Health advice for one person's own situation: who they are, what they plan, and how bad the
air is. Written by rules, with no AI. Each step names the passage of the official document it
comes from (vayurag/corpus.jsonl), and any mix of people and plans works."""
from __future__ import annotations

import re
from functools import lru_cache

from .aqi import CATEGORIES

LEVELS = [c["key"] for c in CATEGORIES]           # good .. severe

# "named": the official documents name this group as at higher risk. The others are treated
# the same way to be careful, and the page says so.
PEOPLE = {
    "under5": {"label": "Child under 5", "part": "Age", "named": True},
    "child": {"label": "Child or teenager", "part": "Age", "named": True},
    "older": {"label": "60 or older", "part": "Age", "named": True},
    "pregnant": {"label": "Pregnant", "part": "Health", "named": True},
    "asthma": {"label": "Asthma", "part": "Health", "named": True},
    "lung": {"label": "COPD or other lung disease", "part": "Health", "named": True},
    "heart": {"label": "Heart disease or high blood pressure", "part": "Health", "named": True},
    "stroke": {"label": "Had a stroke", "part": "Health", "named": True},
    "diabetes": {"label": "Diabetes", "part": "Health", "named": False},
    "infection": {"label": "Cold, flu or chest infection", "part": "Health", "named": False},
    "allergy": {"label": "Dust or pollen allergy", "part": "Health", "named": False},
    "immune": {"label": "Weak immunity or cancer treatment", "part": "Health", "named": False},
    "smoker": {"label": "Smoker", "part": "Health", "named": False},
    "other": {"label": "Another condition", "part": "Health", "named": False},
}

# What each plan is called at each verdict: 0 go ahead, 1 take care, 2 cut it down, 3 do not
PLANS = {
    "walk": {"label": "Walk or errands", "effort": "light", "says": (
        "Fine to be out", "Fine to be out, but keep it short", "Only go out if you need to", "Stay indoors")},
    "exercise": {"label": "Run, cycle or sport", "effort": "hard", "says": (
        "Fine to exercise outside", "Exercise outside, but make it shorter and easier",
        "Move your workout indoors, or keep it short and light", "Do not exercise outside")},
    "ride": {"label": "Two-wheeler, auto or cycle rickshaw", "effort": "light", "says": (
        "Fine to travel", "Fine to travel, away from busy roads if you can",
        "Take a closed vehicle or the metro if you can", "Do not travel in the open unless you must")},
    "drive": {"label": "Car, bus or metro", "effort": "shut", "says": (
        "Fine to travel", "Fine to travel", "Travel only if you need to",
        "Put off the trip if it can wait")},
    "work": {"label": "Work outdoors", "effort": "light", "says": (
        "Fine to work outside", "Work outside with more breaks",
        "Cut your hours outside if you can, and protect yourself for the rest",
        "Put off all outdoor work that can wait")},
    "school": {"label": "School and outdoor play", "effort": "hard", "says": (
        "Fine to play outside", "Play outside, but keep it shorter and lighter",
        "Keep hard games indoors", "Keep play and sport indoors")},
    "home": {"label": "Staying at home", "effort": "shut", "says": (
        "Fine at home", "Fine at home, with a few habits to watch",
        "Keep the polluted air out", "Stay in, with the air kept as clean as you can")},
    "cook": {"label": "Cooking on wood, coal or dung", "effort": "smoke", "says": (
        "Keep the kitchen well aired", "Keep the kitchen well aired, and cook for less time",
        "Use gas or electricity if you can", "Do not cook on a smoky fire today if you can avoid it")},
}
# by level, for someone at no special risk and for someone at higher risk
VERDICT = {
    "light": ((0, 0, 0, 1, 2, 3), (0, 0, 1, 2, 3, 3)),
    "hard": ((0, 0, 1, 3, 3, 3), (0, 1, 2, 3, 3, 3)),
    "shut": ((0, 0, 1, 2, 2, 3), (0, 1, 1, 2, 3, 3)),
    "smoke": ((1, 1, 2, 3, 3, 3), (1, 2, 2, 3, 3, 3)),
}

MOHFW, EPA, OZONE = "mohfw_advisory_2025-", "airnow_particles-", "airnow_ozone-"
OUT = {"walk", "exercise", "ride", "work", "school"}
RISK = {"under5", "child", "older", "pregnant", "asthma", "lung", "heart", "stroke"}
# (first level, last level, people or None for all, plans or None for all, passage, step)
STEPS = [
    (1, 5, {"asthma"}, None, EPA + "1-0", "Follow your asthma action plan and keep your reliever inhaler with you."),
    (2, 5, {"lung", "heart", "stroke"}, None, MOHFW + "21-0",
     "Keep your prescribed medicines with you, and take them as your doctor told you."),
    (3, 5, {"lung", "heart", "stroke"}, None, MOHFW + "21-0", "Avoid anything strenuous, indoors as well as outdoors."),
    (3, 5, {"pregnant", "under5", "older"}, None, MOHFW + "22-0", "Keep time outside as short as you possibly can."),
    (1, 5, {"under5", "child"}, None, EPA + "1-0",
     "Watch the child for coughing or shortness of breath. Those are signs to stop and rest."),
    (2, 5, {"diabetes", "infection", "immune", "other"}, None, MOHFW + "21-0",
     "Keep to your doctor's instructions, and keep your medicines within reach."),
    (2, 5, {"allergy"}, None, MOHFW + "20-1", "Rinse your eyes with clean running water when you come in."),
    (0, 5, {"smoker"}, None, MOHFW + "23-0", "Do not smoke. It makes the harm from polluted air worse."),

    (3, 5, None, {"exercise"}, MOHFW + "22-0", "Do not run, cycle or play hard outside. Choose an indoor workout."),
    (1, 2, None, {"exercise", "walk"}, MOHFW + "23-1", "Stay away from busy roads, where the air is usually worse."),
    (2, 2, None, {"exercise", "school"}, EPA + "1-1", "Cut out long or intense efforts, and take more breaks."),
    (3, 5, None, {"walk", "exercise"}, MOHFW + "22-0", "Avoid early morning and late evening outside."),
    (3, 5, None, {"school"}, MOHFW + "26-1", "Hold breaks indoors, and postpone running, games and outdoor events."),
    (3, 5, None, {"school"}, MOHFW + "26-1", "Keep classroom windows closed, and mop with a wet cloth instead of sweeping."),
    (1, 5, None, {"school"}, MOHFW + "26-0", "On the way to school, keep away from traffic fumes and dusty places."),
    (1, 5, None, {"ride"}, MOHFW + "22-0", "Avoid roads with slow, heavy traffic, and stretches beside building sites."),
    (3, 5, None, {"ride"}, MOHFW + "23-1", "Do not spend long on busy routes. Take public transport where you can."),
    (2, 5, None, {"drive"}, MOHFW + "23-0", "In a car, keep the windows closed and set the air conditioner to recirculate."),
    (1, 5, None, {"work"}, MOHFW + "28-0", "Take regular breaks, and swap dusty jobs between people through the day."),
    (0, 5, None, {"work"}, MOHFW + "28-1", "Drink enough water, and wash and change your outer clothes before going home."),
    (3, 5, None, {"home"}, MOHFW + "22-0",
     "Keep outside doors and windows shut in the morning and late evening. If a room needs air, open it between 12 and 4 pm."),
    (3, 5, None, {"home"}, MOHFW + "23-0", "An air purifier can help. Avoid any kind that makes ozone."),
    (0, 2, None, {"home"}, MOHFW + "23-1", "Open the kitchen windows and doors while you cook, to let the smoke out."),
    (1, 5, None, {"home"}, MOHFW + "20-1", "Do not burn incense or mosquito coils in a closed room, and mop instead of sweeping."),
    (0, 5, None, {"cook"}, MOHFW + "25-0", "Open a window or door, or run an exhaust fan, while you cook."),
    (0, 5, None, {"cook"}, MOHFW + "20-0",
     "Never burn wood or coal in a closed room. The carbon monoxide it gives off can kill."),
    (0, 5, None, {"cook"}, MOHFW + "25-1", "Soak food first and cover the pots to cook faster. Keep children and older people away from the smoke."),
    (3, 5, None, OUT, MOHFW + "21-0",
     "Wear a well-fitted N95 or N99 mask if you go out. Cloth, paper and scarves do not work. Take it off if breathing gets harder."),
    (0, 0, None, OUT, EPA + "1-0", "It is a good day to be active outside."),
    (3, 5, None, {"home", "drive"}, EPA + "1-1",
     "If it is very hot and you have no cooling, do not seal yourself in. Go somewhere cooler."),
]
OZONE_STEP = (OZONE + "2-0", "Ozone is the main problem, and it peaks in the afternoon. Go out in the morning if you can.")
# signs to act on: (first level, people or None, passage, text)
SIGNS = [
    (1, {"heart"}, EPA + "1-0", "Palpitations, shortness of breath or unusual tiredness can mean a serious problem. Contact your doctor."),
    (0, {"stroke"}, MOHFW + "12-0", "Sudden weakness in an arm or leg, or a drooping face, is an emergency."),
    (1, None, MOHFW + "22-0", "Breathlessness, coughing, chest discomfort, dizziness or red, watery eyes: stop, go inside and see a doctor."),
]
EMERGENCY = "Severe trouble breathing, chest pain, fainting or sudden weakness on one side: call 112 at once."
MOST_STEPS = 7

# The words people use, in English and Hindi written in English letters. Ages: _ages below
WORDS = {
    "under5": r"bab(?:y|ies)|infants?|newborns?|toddlers?|bachcha|\d{1,2}[ -]?months?[ -]?olds?",
    "child": r"child(?:ren)?|kids?|son|daughter|teen(?:ager)?s?|students?|pupils?|bachche",
    "older": r"elderly|senior citizens?|old age|grand(?:mother|father|parents?|ma|pa)|dad[ai]|nan[ai]",
    "pregnant": r"pregnan\w*|expecting a baby|garbhvati",
    "asthma": r"asthma\w*|inhaler|dama",
    "lung": r"copd|bronchitis|emphysema|tb|tuberculosis|lung (?:disease|problem|condition|fibrosis|cancer)|fibrosis|bronchiectasis|sleep apn\w+",
    "heart": r"heart (?:disease|problem|patient|condition|attack|failure)|cardiac|angina|bypass|stents?|pacemaker|arrhythmia|high bp|blood pressure|hypertension|bp",
    "stroke": r"stroke|paralysis",
    "diabetes": r"diabet\w*|sugar patient|high sugar",
    "other": r"surgery|operation|kidney|liver|sickle cell|thalass\w+|anaemia|anemia|epilep\w*|thyroid|arthritis",
    "infection": r"cold and|flu|fever|cough(?:ing)?|pneumonia|covid|chest infection|viral|khansi",
    "allergy": r"allerg\w*|sinus\w*|rhinitis|hay fever",
    "immune": r"cancer|chemo\w*|transplant\w*|hiv|low immunity|weak immunity|dialysis",
    "smoker": r"smok(?:e|er|ers|ing)|cigarettes?|bidis?|hookah",
}
DOING = {
    "exercise": r"run(?:s|ning|ner)?|jog\w*|marathon|cycl(?:e|es|ing)|workout|exercis\w*|football|cricket|badminton|tennis|sports?|trek\w*|hik\w*",
    "school": r"schools?|playground|recess|sports day|\bpt\b",
    "ride": r"bike|motorbike|scooter|scooty|two[- ]?wheeler|auto|rickshaw|delivery",
    "drive": r"car|bus|metro|cab|taxi|train|drive|driving",
    "work": r"construction|labou?r\w*|traffic police|hawker|vendor|farm\w*|work(?:s|ing)? (?:outside|outdoors)|outdoor (?:work|job)|security guard|sweeper",
    "cook": r"chulha|firewood|wood stove|coal|angithi|cow dung|kerosene",
    "home": r"at home|stay(?:ing)? (?:in|home)|indoors|purifier|windows?",
    "walk": r"walk\w*|errands?|market|shopping|stroll|park|temple|wedding|outing|picnic|go(?:ing)? out",
}
URGENT = re.compile(
    r"\b(?:can(?:'?t|not| not) (?:breathe?|get (?:any )?air)|unable to breathe|not able to breathe|(?:struggling|gasping) (?:to breathe?|for (?:air|breath))|"
    r"severe (?:breathless\w*|chest pain)|chest pain|(?:blue|grey|gray) lips|lips (?:are )?(?:turning )?blue|faint(?:ed|ing)|unconscious|"
    r"collapsed|cough\w* (?:up )?blood|face (?:is )?droop\w*|saans nahi|having a (?:stroke|heart attack))\b")
NOT = re.compile(r"\b(?:no|not|don'?t|doesn'?t|do not|does not|didn'?t|never|without|non|isn'?t|nor)(?:[ -]\w+){0,3}[ -]?$")


def _said(words: str, text: str) -> bool:
    """The words appear, and not only behind a "no" or "does not have"."""
    return any(not NOT.search(re.split(r"[,.;]|\bbut\b", text[:m.start()])[-1]) for m in re.finditer(rf"\b(?:{words})\b", text))


ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER = re.compile(rf"\b(?:({'|'.join(TENS)})(?:[ -]({'|'.join(ONES[:9])}))?|({'|'.join(ONES)}))\b")
YEARS = r"(?:years?|yrs?|y/?o)"
PERSON = (r"mothers?|mom|mum|mummy|maa|fathers?|dad|papa|parents?|wife|husband|sons?|daughters?|beta|beti|child|children|kids?|boys?|girls?|"
          r"brothers?|sisters?|uncles?|aunt(?:y|ie)?s?|friends?|neighbou?rs?|man|woman|lady|patients?|people|person|someone|adults?|in-law")
ABOUT = r"(?:(?:now|only|just|about|around|almost|nearly|already|over|above|past) ){0,2}"
# a number followed by one of these counts something else
NOT_AGE = (r"(?![\d%\u00b0/:]|\.\d|,\d{3}|-\d| ?(?:km|kms|k|m|metres?|meters?|miles?|min|mins|minutes?|hours?|hrs?|days?|weeks?|months?|degrees?|"
           r"celsius|kg|kgs|kilos?|lbs?|cm|ft|feet|am|pm|o'?clock|times|people|persons|friends|of|of us|percent|aqi|ug|mg|steps|rounds|laps|stops?|stations?|rupees|rs|out of|to \d+)\b)")
AGE = [re.compile(p) for p in (
    rf"\bage(?:d| is| of)?:? {ABOUT}(\d{{1,3}})\b{NOT_AGE}",
    r"\bum(?:a)?r (?:hai )?(\d{1,3})\b",
    r"\b(\d{1,3}) ?(?:saal|sal|baras|varsh) (?:ki|ka|ke|hai)\b",
    rf"\b(?:{PERSON})(?: is| are)?,? ?\(?{ABOUT}(\d{{1,3}})\b{NOT_AGE}(?:(?: and| &|,) (\d{{1,3}})\b{NOT_AGE})?")]
IS_AGE = re.compile(rf"(?:\b(?:is|are|am|was|will be|turn(?:s|ed|ing)?|im)|'(?:s|m|re)) {ABOUT}(\d{{1,3}})\b{NOT_AGE}(?:(?: and| &|,) (\d{{1,3}})\b{NOT_AGE})?")
MEASURED = re.compile(r"\b(?:aqi|air|index|pm ?\d*|temperature|temp|humidity|oxygen|spo2|saturation|reading|ozone|speed)\b|"
                      r"(?:\b(?:it|that|this|there|we|today|time|bp|pressure|sugar|level|weight|height|pulse|rate|score|limit|number|risk|chance|cost|price|distance)|\d) ?$")


def _ages(text: str) -> set[str]:
    """The age groups in a sentence: "is 68", "aged 68", "my father, 68", "68 saal ki". A number
    that measures something else (an index, a weight, a distance) is left alone."""
    def digits(m):
        tens, ones, small = m.groups()
        return str((TENS.index(tens) + 2) * 10 + (ONES.index(ones) + 1 if ones else 0) if tens else ONES.index(small) + 1)
    text = NUMBER.sub(digits, text)
    found = [n for p in AGE for m in p.finditer(text) for n in m.groups() if n]
    for m in IS_AGE.finditer(text):
        if m.start() and not MEASURED.search(re.split(r"[,;]|\.\s|\b(?:and|but|who)\b", text[:m.start()])[-1]):
            found += [n for n in m.groups() if n]
    groups = {"under5" if int(n) < 5 else "child" if int(n) < 18 else "older" for n in found if int(n) < 18 or 60 <= int(n) <= 110}
    for group, number in (("under5", r"[0-4](?:\.\d)?"), ("child", r"(?<!\d\.)(?:[5-9]|1[0-7])")):
        if _said(rf"{number}[ -]?(?:{YEARS}[ -]?olds?|y/?o)", text):
            groups.add(group)
    if _said(rf"(?:[6-9]\d|10\d)[ -]?{YEARS}(?:[ -]?olds?)?|in (?:his|her|their|my) (?:early |mid |late |mid-)?(?:[6-9]0'?s|sixties|seventies|eighties|nineties)", text):
        groups.add("older")
    return groups


def read_words(text: str) -> dict:
    """The people, plan and day in a sentence, found by plain word matching."""
    said = text.lower().replace("\u2019", "'")
    ages = _ages(said)
    who = [k for k, words in WORDS.items() if k in ages or _said(words, said)]
    doing = next((k for k, words in DOING.items() if _said(words, said)), None)
    return {"who": who, "doing": doing, "day": "tomorrow" if re.search(r"\btomorrow|\bkal\b", said) else None}


def is_urgent(text: str) -> bool:
    said = text.lower().replace("\u2019", "'")
    return any(not NOT.search(re.split(r"[,.;]|\bbut\b", said[:m.start()])[-1]) for m in URGENT.finditer(said))


@lru_cache(maxsize=1)
def _passages() -> dict:
    from vayurag import store
    return {d["id"]: d for d in store.index().docs}


def _source(passage: str) -> dict:
    d = _passages()[passage]
    return {"title": d["title"], "page": d["page"], "url": d["url"]}


def verdict_for(who: list[str], doing: str, level: str) -> int:
    at, risk = LEVELS.index(level), [w for w in who if w in PEOPLE]
    score = VERDICT[PLANS[doing]["effort"]][bool(risk)][at]
    # more than one reason to be careful: one step stricter once the air is not clean
    return min(3, score + 1) if len(risk) > 1 and at >= 2 else score


def advise(who: list[str], doing: str, level: str, dominant: str | None = None, best_time: dict | None = None,
           other: str | None = None) -> dict:
    """The verdict, why, the steps and the warning signs. Pure: the caller supplies the air."""
    who = [w for w in PEOPLE if w in set(who)]
    at, score = LEVELS.index(level), verdict_for(who, doing, level)
    why = []
    named = [PEOPLE[w]["label"] for w in who if PEOPLE[w]["named"]]
    label = lambda w: other if w == "other" and other else PEOPLE[w]["label"]
    unnamed = [label(w) for w in who if not PEOPLE[w]["named"]]
    if named:
        why.append(f"{_and(named)}: official advice counts this as higher risk.")
    if unnamed:
        why.append(f"{_and(unnamed)}: the official documents used here do not list this, "
                   "so it is treated as higher risk to be careful.")
    if len(who) > 1 and at >= 2:
        why.append("More than one of these applies, so the advice is a step stricter. That step is VayuSense's own rule.")
    steps = []
    for first, last, people, plans, passage, text in STEPS:
        if not first <= at <= last or (people and not people & set(who)) or (plans and doing not in plans):
            continue
        if "N95" in text and "under5" in who:
            continue                                # they are not made for small children
        if text.startswith("It is a good day") and score:
            continue
        steps.append({"text": text, "source": _source(passage)})
    if dominant == "o3" and at >= 1 and doing in OUT:
        steps.insert(0, {"text": OZONE_STEP[1], "source": _source(OZONE_STEP[0])})
    elif best_time and at >= 1 and score < 3 and doing in OUT:
        b = best_time["usually_cleanest"]
        steps.insert(0, {"text": f"If you can pick the hour, PM2.5 here is usually lowest from {b['from']} to {b['to']} "
                                 f"in {best_time['month']}.", "source": {"title": "VayuSense, usual hours from station readings",
                                                                         "page": None, "url": None}})
    signs = [{"text": text, "source": _source(passage)} for first, people, passage, text in SIGNS
             if at >= first and (not people or people & set(who))]
    return {"verdict": score, "headline": PLANS[doing]["says"][score], "why": why, "steps": steps[:MOST_STEPS],
            "signs": signs, "emergency": EMERGENCY}


def _and(labels: list[str]) -> str:
    labels = [labels[0]] + [x if x.startswith("COPD") else x[0].lower() + x[1:] for x in labels[1:]]
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def options() -> dict:
    return {"people": [{"key": k, "label": v["label"], "part": v["part"]} for k, v in PEOPLE.items() if k != "other"],
            "plans": [{"key": k, "label": v["label"]} for k, v in PLANS.items()]}
