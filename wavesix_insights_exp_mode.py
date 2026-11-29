#!/usr/bin/env python3
"""WAVESIX insights generator.

Reads the WAVESIX synthetic dataset (Excel) and writes ONE JSON file with,
for every user:
  - profile             who they are and how much they logged
  - first_week          short-term cards for new users (day 1 onwards)
  - patterns            personal patterns with a trust level (needs 10+ days)
  - explore             a small what-if model (see explore_answer)
plus community-level insights shared by all users.

Usage:
    python wavesix_insights.py WAVESIX_-_Dataset.xlsx [output.json]
    python wavesix_insights.py WAVESIX_-_Dataset.xlsx --explore U08 relax=20 movement=30 outside=60

The second form answers a "what if?" question for one user: how their mood,
energy and stress have tended to be on days with that much relaxation,
movement, time outside or sleep. Give any one or more of relax=, movement=,
outside= and sleep=; anything left out stays at the user's usual.

Needs: pandas, numpy, openpyxl. No large model involved: plain statistics
and wording templates, so it is cheap enough to run nightly or on-device.
Wording is deliberately non-medical: patterns worth noticing, not conclusions.
"""
import json
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

# ---------------------------------------------------------------- settings
N_SHUFFLES = 5000        # shuffle-test repetitions
MIN_DAYS_SHOW = 10       # paired days needed before a pattern can be shown
MIN_DAYS_STRONG = 20     # paired days needed for "strong"
MIN_GROUP = 4            # days needed on each side of the high/low split
MAX_PATTERNS = 5         # cards per user
TIMELINE_DAYS = 28       # days shown on a pattern's timeline strip
RECIPE_MIN_DAYS = 10     # days with mood logged before a good-day recipe
FIRST_WEEK_DAYS = 7
SEED = 42

SLEEP_H = {"No sleep": 0, "More than 12 hours": 12.5}
SLEEP_H.update({f"{i} to {i+1} hours": i + 0.5 for i in range(1, 12)})
QUALITY = {"Very bad": 1, "Bad": 2, "OK": 3, "Good": 4, "Great": 5}
PEOPLE = {"Nobody": 0, "1 person": 1, "2 to 4 people": 3, "5 to 10 people": 7.5,
          "More than 10 people": 12}
YESNO = {"Yes": 1, "No": 0}

# input: (phrase for the "high" side, split kind, can the user change it?, short name)
INPUTS = {
    "sleep_h":      ("you slept more than {t} hours", "floor", True, "longer sleep"),
    "sleep_q":      ("your sleep felt Good or Great", "fixed:3", True, "better-quality sleep"),
    "caffeine":     ("you had more than {t} caffeine drinks", "median", True, "more caffeine"),
    "alcohol":      ("you had any alcohol", "fixed:0", True, "alcohol"),
    "water":        ("you drank more than {t} glasses of water", "median", True, "more water"),
    "gluten_dairy": ("you ate gluten or dairy", "bin", True, "eating gluten or dairy"),
    "meat":         ("you ate meat", "bin", True, "eating meat"),
    "steps":        ("you walked more than {t} steps", "median", True, "more steps"),
    "walk_min":     ("you walked more than {t} minutes", "median", True, "more walking"),
    "exercise_min": ("you exercised for more than {t} minutes", "median", True, "more exercise"),
    "relax_min":    ("you relaxed for more than {t} minutes", "median", True, "more relaxation"),
    "people":       ("you saw more than {t} people face to face", "median", True, "seeing more people"),
    "nourish":      ("time with others felt nourishing (4-5)", "fixed:3", True, "nourishing time with others"),
    "outside":      ("you spent more than {t} minutes outside", "median", True, "more time outside"),
    "temp":         ("it was warmer than {t}°C", "median", False, "warmer weather"),
    "sunny":        ("it was sunny or partly sunny", "bin", False, "sunnier weather"),
    "stress":       ("your stress was high (4-5)", "fixed:3", True, "higher stress"),
}
WEATHER = {"temp", "sunny"}
# how to name each item when asking people to log it
LOG_NAME = {"sleep_h": "your sleep", "sleep_q": "your sleep", "caffeine": "caffeine",
            "alcohol": "alcohol", "water": "water", "gluten_dairy": "gluten or dairy",
            "meat": "meat", "steps": "your steps", "walk_min": "your walking",
            "exercise_min": "exercise", "relax_min": "relaxation", "people": "who you see",
            "nourish": "who you see", "outside": "time outside", "temp": "the weather",
            "sunny": "the weather", "stress": "stress"}
SLEEP = {"sleep_h", "sleep_q"}   # logged against the next day already: same-day only
OUTCOMES = {"mood": True, "energy": True, "stress": False, "pain": False, "bloating": False}
# gentle, non-medical experiments for patterns pointing the good way
TRY = {"sleep_h": "aiming for more than {t} hours' sleep on a few nights",
       "sleep_q": "a calm wind-down before bed on a few nights",
       "relax_min": "relaxing for more than {t} minutes on a few days",
       "exercise_min": "a little more movement on a few days, at a pace that suits you",
       "walk_min": "a slightly longer walk on a few days",
       "steps": "a slightly longer walk on a few days",
       "outside": "a bit more time outside on a few days",
       "water": "an extra glass or two of water on a few days",
       "nourish": "making time for someone who lifts you up"}
# which outcome each main goal cares about most
GOAL_OUTCOME = {"Gut health": "bloating", "Pain management": "pain",
                "Better sleep": "energy", "Stress and mood": "mood",
                "Women's health": "energy", "More energy": "energy"}


# ------------------------------------------------------------------- loading
def load(path):
    d = pd.read_excel(path, sheet_name="Daily_Logs")
    users = pd.read_excel(path, sheet_name="Users")
    X = pd.DataFrame({"user": d["User ID"], "date": pd.to_datetime(d["Date"])})
    X["sleep_h"] = d["Sleep: duration"].map(SLEEP_H)
    X["sleep_label"] = d["Sleep: duration"]
    X["sleep_q"] = d["Sleep: quality"].map(QUALITY)
    X["sleep_q_label"] = d["Sleep: quality"]
    X["caffeine"] = d["Nutrition: caffeine drinks"]
    X["alcohol"] = d["Nutrition: alcohol units"]
    X["water"] = d["Nutrition: water glasses"]
    X["gluten_dairy"] = d["Nutrition: gluten or dairy eaten"].map(YESNO)
    X["meat"] = d["Nutrition: meat eaten"].map(YESNO)
    X["steps"] = d["Movement: steps"]
    X["walk_min"] = d["Movement: minutes walked"]
    X["exercise_min"] = d["Movement: exercise minutes"]
    X["exercise_type"] = d["Movement: exercise type"]
    X["relax_min"] = d["Relaxation: minutes"]
    X["people"] = d["Relationships: people seen face to face"].map(PEOPLE)
    X["people_label"] = d["Relationships: people seen face to face"]
    X["nourish"] = d["Relationships: how nourishing (1-5)"]
    X["outside"] = d["Weather: minutes spent outside"]
    X["temp"] = d["Weather: temperature (°C)"]
    cond = d["Weather: conditions"]
    X["sunny"] = cond.isin(["Sunny", "Partly sunny"]).astype(float).where(cond.notna())
    X["mood"] = d["Self: mood (1-5)"]
    X["energy"] = d["Self: energy (1-5)"]
    X["stress"] = d["Self: stress (1-5)"]
    X["pain"] = d["Self: pain (0-10)"]
    X["bloating"] = d["Self: bloating (0-10)"]
    return X, users


def daily_weather(X):
    """Everyone shares the same weather, so build one regional daily series."""
    w = X.groupby("date").agg(temp=("temp", "median"))
    full = pd.date_range(w.index.min(), w.index.max(), freq="D")
    return w.reindex(full).interpolate(limit_direction="both")


def find_weather_events(X):
    """Find the hottest and coldest calendar week from the data itself."""
    w = daily_weather(X)
    weekly = w.temp.resample("W-SUN").mean()
    events = []
    for kind, wk in (("heat wave", weekly.idxmax()), ("cold snap", weekly.idxmin())):
        start = wk - pd.Timedelta(days=6)
        events.append({"kind": kind, "start": start, "end": wk,
                       "avg_temp": round(float(weekly[wk]), 1)})
    return events


# ---------------------------------------------------------------- statistics
def nice(t):
    if t >= 1000:
        return int(round(t, -2))
    if t >= 20:
        return int(round(t / 5) * 5)
    return int(round(t))


def split(series, kind):
    s = series.dropna()
    if kind == "bin":
        return series == 1, None
    if kind.startswith("fixed:"):
        return series > float(kind.split(":")[1]), None
    t = int(np.floor(s.median())) if kind == "floor" else nice(s.median())
    return series > t, t


def corr(a, b):
    a = a - a.mean()
    b = b - b.mean()
    den = np.sqrt((a * a).sum() * (b * b).sum())
    return 0.0 if den == 0 else float((a * b).sum() / den)


def shuffle_test(rng, x, y):
    """How often does randomly shuffled data look at least this strong?"""
    xc, yc = x - x.mean(), y - y.mean()
    den = np.sqrt((xc ** 2).sum() * (yc ** 2).sum())
    r = float(xc @ yc / den)
    perms = np.array([rng.permutation(xc) for _ in range(N_SHUFFLES)])
    null = perms @ yc / den
    p = (np.sum(np.abs(null) >= abs(r) - 1e-12) + 1) / (N_SHUFFLES + 1)
    return r, float(p)


def halves(x, y, dates, r):
    mid = dates.min() + (dates.max() - dates.min()) / 2
    signs = []
    for m in (dates <= mid, dates > mid):
        ok = m.sum() >= 6 and x[m].std() > 0 and y[m].std() > 0
        signs.append(np.sign(corr(x[m], y[m])) if ok else 0)
    if 0 in signs:
        return "not enough to split"
    if signs[0] == signs[1] == np.sign(r):
        return "holds in both halves"
    return "only in one half"


def bh(p):
    """Benjamini–Hochberg: adjusts for testing many pairs per user."""
    p = np.asarray(p, float)
    n = len(p)
    order = np.argsort(p)
    ranked = p[order] * n / (np.arange(n) + 1)
    q = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(n)
    out[order] = np.minimum(q, 1)
    return out


# ----------------------------------------------------------- personal patterns
def user_patterns(rng, g, events):
    g = g.set_index("date").sort_index().asfreq("D")
    prev = g.shift(1)
    rows = []
    for inp, (phrase, kind, modifiable, _) in INPUTS.items():
        for lag, src in ((0, g), (1, prev)):
            if lag == 1 and inp in SLEEP:
                continue
            for out, higher_better in OUTCOMES.items():
                if out == inp:
                    continue
                m = src[inp].notna() & g[out].notna()
                n = int(m.sum())
                if n < MIN_DAYS_SHOW:
                    continue
                high, t = split(src[inp][m], kind)
                high = high.values.astype(bool)
                x = src[inp][m].values.astype(float)
                y = g[out][m].values.astype(float)
                if high.sum() < MIN_GROUP or (~high).sum() < MIN_GROUP or y.std() == 0:
                    continue
                dates = g.index[m]
                r, p = shuffle_test(rng, x, y)
                diff = y[high].mean() - y[~high].mean()
                if np.sign(diff) != np.sign(r):
                    continue  # too muddled to explain in one sentence
                up = diff > 0
                side = (y > y.mean()) if up else (y < y.mean())
                weather_note = None
                if inp in WEATHER:
                    keep = np.ones(len(dates), bool)
                    for e in events:
                        keep &= ~((dates >= e["start"]) & (dates <= e["end"]))
                    h2, y2 = high[keep], y[keep]
                    ok = (h2.sum() >= MIN_GROUP and (~h2).sum() >= MIN_GROUP and
                          np.sign(y2[h2].mean() - y2[~h2].mean()) == np.sign(diff))
                    weather_note = ("holds outside the heat-wave and cold-snap weeks" if ok
                                    else "may just reflect the heat wave or cold snap")
                tl = [{"date": d.date().isoformat(), "high": bool(h), "value": float(v)}
                      for d, h, v in list(zip(dates, high, y))[-TIMELINE_DAYS:]]
                rows.append(dict(input=inp, outcome=out, lag=lag, days=n, timeline=tl,
                                 avg_high=round(float(y[high].mean()), 1),
                                 avg_low=round(float(y[~high].mean()), 1),
                                 days_high=int(high.sum()), threshold=t,
                                 avg_diff=round(float(diff), 2), r=round(r, 2),
                                 held=int(side[high].sum()),
                                 hold_rate=round(float(side[high].mean()), 2),
                                 baseline_rate=round(float(side.mean()), 2),
                                 shuffle_p=round(p, 4),
                                 consistency=halves(x, y, dates, r),
                                 weather=weather_note, up=bool(up),
                                 good=bool(up == higher_better), modifiable=modifiable))
    if not rows:
        return [], 0
    R = pd.DataFrame(rows)
    R["q"] = bh(R.shuffle_p).round(4)
    R["trust"] = R.apply(trust_label, axis=1)
    shown = R[R.trust != "not shown"].copy()
    shown["rank"] = shown.trust.map({"strong": 0, "early hint": 1})
    shown = shown.sort_values(["rank", "shuffle_p"]).drop_duplicates(["input", "outcome"])
    return [pattern_card(r) for _, r in shown.head(MAX_PATTERNS).iterrows()], len(R)


def trust_label(r):
    beats_usual = r.hold_rate > r.baseline_rate
    if (r.days >= MIN_DAYS_STRONG and r.shuffle_p < 0.01 and r.q < 0.05
            and r.consistency == "holds in both halves" and beats_usual):
        label = "strong"
    elif (r.shuffle_p < 0.05 and r.q < 0.25 and r.consistency != "only in one half"
          and beats_usual):
        label = "early hint"
    else:
        return "not shown"
    if isinstance(r.weather, str) and r.weather.startswith("may"):
        label = "early hint" if label == "strong" else "not shown"
    return label


def pattern_card(r):
    t = None if pd.isna(r.threshold) else int(r.threshold)
    phrase = INPUTS[r.input][0]
    cond = phrase.format(t=t)
    if r.input in SLEEP:
        when = f"After nights when {cond}"
    elif r.lag == 0:
        when = f"On days when {cond}"
    else:
        when = f"On days after {cond}"
    word = "higher" if r.up else "lower"
    trust_text = {
        "strong": "Strong pattern: it has held up over the whole period and is unlikely to be chance.",
        "early hint": "Early hint: worth watching. A few more weeks of logging will tell us more.",
    }[r.trust]
    if isinstance(r.weather, str):
        trust_text += f" Weather is shared by everyone nearby, and this {r.weather}."
    if not r.modifiable:
        tip = "Nothing to change here, but it may help to plan gentler days when this happens."
    elif r.good:
        what = TRY.get(r.input, f"a few days when {cond}").format(t=t)
        tip = f"If you'd like, try {what}, and see how your {r.outcome} compares."
    else:
        tip = f"Worth noticing: keep an eye on how your {r.outcome} feels on days when {cond}."
    tone = ("neutral" if not r.modifiable else
            "encouraging" if r.good else "worth_noticing")
    high_label = when.replace("On days", "Days")
    return {
        "id": f"p:{r.input}:{r.outcome}:{int(r.lag)}",
        "type": "pattern",
        "tone": tone,
        "outcome": r.outcome,
        "trust": r.trust,
        "title": f"{INPUTS[r.input][3].capitalize()} and your {r.outcome}",
        "pattern": f"{when}, your {r.outcome} tended to be {word} than your average.",
        "evidence": (f"{word.capitalize()} than average on {r.held} of {r.days_high} of those days "
                     f"({r.hold_rate:.0%}), compared with {r.baseline_rate:.0%} of all your logged "
                     f"days. Based on {r.days} days where you logged both."),
        "trust_text": trust_text,
        "something_to_try": tip,
        "chart": {"input": r.input, "outcome": r.outcome,
                  "timing": "same day" if r.lag == 0 else "day before",
                  "threshold": t,
                  "scale_max": 5 if r.outcome in ("mood", "energy", "stress") else 10,
                  "timeline": r.timeline,
                  "average": round(float(np.mean([t["value"] for t in r.timeline])), 2),
                  "groups": [
                      {"label": high_label, "average": float(r.avg_high), "days": int(r.days_high)},
                      {"label": "Other days", "average": float(r.avg_low),
                       "days": int(r.days - r.days_high)}]},
        "stats": {"days": int(r.days), "correlation": float(r.r),
                  "avg_difference": float(r.avg_diff), "hold_rate": float(r.hold_rate),
                  "baseline_rate": float(r.baseline_rate),
                  "shuffle_p": float(r.shuffle_p), "q_value": float(r.q),
                  "consistency": r.consistency},
    }


# ------------------------------------------------- recipe for a good day
RECIPE_ITEMS = ["sleep_h", "sleep_q", "exercise_min", "walk_min", "steps", "relax_min",
                "people", "nourish", "outside", "water"]
RECIPE_WORDS = {"sleep_h": "more than {t} hours' sleep", "sleep_q": "sleep that felt Good or Great",
                "exercise_min": "more than {t} minutes of exercise",
                "walk_min": "a walk of more than {t} minutes", "steps": "more than {t} steps",
                "relax_min": "more than {t} minutes of relaxation",
                "people": "seeing more than {t} people", "nourish": "time with people who lift you up",
                "outside": "more than {t} minutes outside", "water": "more than {t} glasses of water"}


def good_day_recipe(g):
    """What the user's good days tend to have in common. Descriptive, with
    counts shown, and only ingredients that are clearly more common on good
    days than on other days."""
    g = g[g.mood.notna()].copy()
    if len(g) < RECIPE_MIN_DAYS:
        return None
    g["score"] = g.mood + g.energy.fillna(g.mood)
    cut = g.score.quantile(0.75)
    good = g.score >= cut
    if good.sum() < 4 or (~good).sum() < 4:
        return None
    items = []
    for inp in RECIPE_ITEMS:
        col = g[inp]
        m = col.notna()
        if (m & good).sum() < 5 or (m & ~good).sum() < 5:
            continue
        high, t = split(col[m], INPUTS[inp][1])
        if t == 0:
            continue  # "more than 0 minutes" is too vague to be useful
        gm, om = good[m], ~good[m]
        share_good = high[gm].mean()
        share_other = high[om].mean()
        if share_good >= 0.6 and share_good - share_other >= 0.2:
            items.append({"input": inp, "text": RECIPE_WORDS[inp].format(t=t),
                          "good_days_with": int(high[gm].sum()), "good_days": int(gm.sum()),
                          "share_good": round(float(share_good), 2),
                          "share_other": round(float(share_other), 2)})
    items.sort(key=lambda i: -(i["share_good"] - i["share_other"]))
    seen, out = set(), []
    for i in items:  # one ingredient per area (e.g. not both sleep items)
        area = INPUTS[i["input"]][3].split()[-1]
        if area in seen:
            continue
        seen.add(area)
        out.append(i)
    out = out[:3]
    if not out:
        return None
    return {"id": "recipe", "type": "recipe", "tone": "encouraging", "outcome": "mood",
            "title": "Your recipe for a good day",
            "text": "Your best days often had " + join_words([i["text"] for i in out]) + ".",
            "ingredients": out,
            "based_on": (f"Your {int(good.sum())} best days (top quarter for mood and energy), "
                         f"compared with your other {int((~good).sum())} logged days."),
            "note": "What your good days have in common, not a guarantee."}


def daily_series(g, patterns, recipe):
    """One compact row per logged day (in order), for experiment results and
    weekly summaries in the app. Only the items this user's cards refer to."""
    keep = ["mood", "energy", "stress", "pain", "bloating"]
    keep += sorted({c["chart"]["input"] for c in patterns} |
                   ({i["input"] for i in recipe["ingredients"]} if recipe else set()))
    rows = []
    for _, r in g.sort_values("date").iterrows():
        row = {"date": r.date.date().isoformat()}
        for k in keep:
            if pd.notna(r[k]):
                row[k] = round(float(r[k]), 1)
        rows.append(row)
    return rows


# ----------------------------------------------------- community (all users)
def community(X, events):
    """Pooled within-person links across all users, used to give brand-new
    users something meaningful to look for. Each user is compared only with
    themselves (values centred per user), then pooled."""
    links = []
    for out in OUTCOMES:
        for inp in INPUTS:
            if inp == out:
                continue
            for lag in (0, 1):
                if lag == 1 and inp in SLEEP:
                    continue
                xs, ys, n_users = [], [], 0
                for _, g in X.groupby("user"):
                    g = g.set_index("date").sort_index().asfreq("D")
                    src = g.shift(lag)
                    m = src[inp].notna() & g[out].notna()
                    if m.sum() < 5:
                        continue
                    x, y = src[inp][m].values, g[out][m].values
                    if x.std() == 0 or y.std() == 0:
                        continue
                    xs.append(x - x.mean())
                    ys.append(y - y.mean())
                    n_users += 1
                if n_users < 4:
                    continue
                r = corr(np.concatenate(xs), np.concatenate(ys))
                links.append({"input": inp, "outcome": out, "lag": lag,
                              "users": n_users, "days": int(sum(map(len, xs))),
                              "correlation": round(r, 2)})
    links.sort(key=lambda l: -abs(l["correlation"]))

    # how each weather event showed up across everyone
    daily = X.groupby("date")[["mood", "energy", "stress", "pain"]].mean()
    overall = daily.mean()
    ev_out = []
    for e in events:
        win = daily.loc[e["start"]:e["end"]].mean()
        changes = {k: round(float(win[k] - overall[k]), 2) for k in daily.columns}
        ev_out.append({"kind": e["kind"], "start": e["start"].date().isoformat(),
                       "end": e["end"].date().isoformat(), "avg_temp_c": e["avg_temp"],
                       "change_vs_usual": changes})
    return links, ev_out


def community_line(link):
    name = INPUTS[link["input"]][3]
    word = "higher" if link["correlation"] > 0 else "lower"
    when = "the next day" if link["lag"] == 1 else ""
    return (f"Across WAVESIX users, {name} tends to go with {word} {link['outcome']}"
            f"{' ' + when if when else ''}.").replace("  ", " ")


# -------------------------------------------------------- first-week cards
def describe_day(row):
    bits = []
    if pd.notna(row.sleep_label):
        q = f" of {row.sleep_q_label} sleep" if pd.notna(row.sleep_q_label) else " of sleep"
        bits.append(f"{row.sleep_label.replace(' to ', '–')}{q}")
    if pd.notna(row.people_label) and row.people_label != "Nobody":
        bits.append(f"seeing {row.people_label.lower()}")
    if pd.notna(row.exercise_min) and row.exercise_min > 0:
        bits.append(f"{int(row.exercise_min)} minutes of exercise")
    if pd.notna(row.relax_min) and row.relax_min > 0:
        bits.append(f"{int(row.relax_min)} minutes of relaxation")
    if pd.notna(row.caffeine) and row.caffeine >= 3:
        bits.append(f"{int(row.caffeine)} caffeine drinks")
    return bits


def join_words(bits):
    if len(bits) <= 1:
        return "".join(bits)
    return ", ".join(bits[:-1]) + " and " + bits[-1]


def first_week(g, join, goal, links, events):
    """Short-term cards: describe, compare, borrow from others, promise.
    Nothing here claims a personal pattern."""
    g = g.sort_values("date")
    wk = g[g.date < join + pd.Timedelta(days=FIRST_WEEK_DAYS)].copy()
    wk["day_no"] = (wk.date - join).dt.days + 1
    wk["log_no"] = range(1, len(wk) + 1)
    cards = []
    outcome = GOAL_OUTCOME.get(goal, "energy")

    # 1. what others found (from the first log)
    pool = [l for l in links if l["outcome"] == outcome and l["users"] >= 4]
    if goal == "Better sleep":
        pool = [l for l in links if l["input"] in SLEEP and l["outcome"] == "energy"] or pool
    if pool:
        best = pool[0]
        cards.append({
            "type": "community", "available_from_log": 1,
            "title": "What others have found",
            "text": (f"{community_line(best)} Keep logging {LOG_NAME[best['input']]}"
                     f" and {outcome}, and we'll check whether that's true for you."),
            "based_on": f"{best['users']} WAVESIX users, {best['days']} logged days",
        })

    # 2. best day so far (from the second day with a mood score)
    scored = wk[wk.mood.notna()].copy()
    if len(scored) >= 2:
        scored["score"] = scored.mood + scored.energy.fillna(scored.mood)
        b = scored.loc[scored.score.idxmax()]
        w = scored.loc[scored.score.idxmin()]
        bits = describe_day(b)
        cards.append({
            "type": "best_day", "available_from_log": int(scored.log_no.iloc[1]),
            "title": "Your best day so far",
            "text": (f"Your best day so far was {b.date.strftime('%A')}: mood {int(b.mood)}"
                     + (f", energy {int(b.energy)}" if pd.notna(b.energy) else "")
                     + (f". That day: {join_words(bits)}." if bits else ".")),
            "date": b.date.date().isoformat(),
        })
        # 3. gentle "noticed" comparison (from the third scored day)
        if len(scored) >= 3 and b.score > w.score:
            wb = describe_day(w)
            if wb and bits:
                cards.append({
                    "type": "noticed", "available_from_log": int(scored.log_no.iloc[2]),
                    "title": "Something we noticed",
                    "text": (f"On your lowest day so far ({w.date.strftime('%A')}): {join_words(wb)}. "
                             f"On your best day ({b.date.strftime('%A')}): {join_words(bits)}. "
                             "This is just one comparison, so we'll keep watching."),
                    "note": "single observation, not a pattern",
                })

    # 4. progress towards the first personal pattern
    candidates = [pool[0]["input"]] if pool else []
    candidates += [i for i in INPUTS if i not in WEATHER and i != outcome and i != "stress"]
    counts = [(int((g[i].notna() & g[outcome].notna())[g.date < join + pd.Timedelta(days=FIRST_WEEK_DAYS)].sum()), i)
              for i in candidates]
    n, inp = counts[0] if counts and counts[0][0] > 0 else max(counts, default=(0, None))
    if inp and n < MIN_DAYS_SHOW:
        left = MIN_DAYS_SHOW - n
        cards.append({
            "type": "progress", "available_from_log": 1,
            "title": "Your first pattern is on its way",
            "text": (f"{left} more day{'s' if left != 1 else ''} of logging {LOG_NAME[inp]} and "
                     f"{outcome}, and we can check your first personal pattern."),
            "progress": {"items": [inp, outcome], "days_so_far": n,
                         "days_needed": MIN_DAYS_SHOW,
                         "as_of": "end of first week"},
        })

    # 5. shared context on unusual weather weeks
    for e in events:
        overlap = wk[(wk.date >= e["start"]) & (wk.date <= e["end"])]
        if len(overlap):
            text = ("It's been the hottest week of the summer. Lots of people logged lower "
                    "energy this week, so be kind to yourself." if e["kind"] == "heat wave" else
                    "It's been a cold snap this week. Lots of people feel it in their mood, "
                    "so be kind to yourself.")
            cards.append({"type": "shared_context",
                          "available_from_log": int(overlap.log_no.iloc[0]),
                          "title": "You're not the only one", "text": text})
    for c in cards:
        c["id"] = "fw:" + c["type"]
        c["tone"] = "neutral" if c["type"] == "noticed" else "encouraging"
        c["outcome"] = outcome
    return sorted(cards, key=lambda c: c["available_from_log"]), len(wk)



# ------------------------------------------------------- explore (what if?)
# A small personal model per user answers "if I did this much relaxation,
# movement and time outside, how would my mood, energy and stress tend to be?"
# It is a ridge regression on the user's own days, pulled towards what is
# typical across all users when the user has few days (so it doesn't
# over-react), with a bootstrap for the likely range and a held-out check of
# whether it predicts better than simply using the user's average.
EXPLORE_FEATURES = {
    "relax_min":    {"label": "relaxation", "unit": "minutes"},
    "movement_min": {"label": "movement", "unit": "minutes"},
    "outside_min":  {"label": "time outside", "unit": "minutes"},
    "sleep_h":      {"label": "sleep", "unit": "hours"},
}
EXPLORE_OUTCOMES = {"mood": True, "energy": True, "stress": False}  # higher is better?
EXPLORE_MIN_DAYS = 15     # days with the outcome logged before a user gets a model
EXPLORE_MIN_FEATURE = 8   # days a feature must be logged before we answer about it
EXPLORE_PRIOR = 15.0      # strength of the pull towards all users (in days)
EXPLORE_BOOT = 300        # bootstrap resamples for the likely range


def explore_frame(g):
    """Per-day features. Movement = exercise + walking minutes; for users
    with a step counter, walking minutes are estimated as steps / 100."""
    walk = g.walk_min.where(g.walk_min.notna(), g.steps / 100)
    both_missing = g.exercise_min.isna() & walk.isna()
    move = (g.exercise_min.fillna(0) + walk.fillna(0)).where(~both_missing)
    return pd.DataFrame({"relax_min": g.relax_min.values, "movement_min": move.values,
                         "outside_min": g.outside.values, "sleep_h": g.sleep_h.values,
                         "mood": g.mood.values, "energy": g.energy.values,
                         "stress": g.stress.values})


def _design(F, means, sds):
    """Standardise around the user's own averages; a missing value becomes 0,
    i.e. 'a typical day for you', so it adds nothing either way."""
    Z = np.zeros((len(F), len(EXPLORE_FEATURES)))
    for j, k in enumerate(EXPLORE_FEATURES):
        Z[:, j] = ((F[k] - means[k]) / sds[k]).fillna(0).values
    return Z


def _ridge(Z, y, prior, lam):
    A = Z.T @ Z + lam * np.eye(Z.shape[1])
    return np.linalg.solve(A, Z.T @ y + lam * prior)


def explore_pool(X):
    """Typical slopes across all users (each user centred on themselves)."""
    frames = [explore_frame(g.sort_values("date")) for _, g in X.groupby("user")]
    allF = pd.concat(frames)
    sds = {k: float(allF[k].std()) or 1.0 for k in EXPLORE_FEATURES}
    pool = {"sds": sds, "slopes": {}}
    for out in EXPLORE_OUTCOMES:
        Zs, ys = [], []
        for F in frames:
            F = F[F[out].notna()]
            if len(F) < 5:
                continue
            means = {k: F[k].mean() for k in EXPLORE_FEATURES}
            Zs.append(_design(F, means, sds))
            ys.append((F[out] - F[out].mean()).values)
        Z, y = np.vstack(Zs), np.concatenate(ys)
        pool["slopes"][out] = _ridge(Z, y, np.zeros(Z.shape[1]), 5.0)
    return pool


def explore_model(rng, g, pool):
    rng = np.random.default_rng(SEED)  # same answer every run, from the script or the JSON
    F = explore_frame(g.sort_values("date"))
    sds = pool["sds"]
    feats = {}
    for k, meta in EXPLORE_FEATURES.items():
        v = F[k].dropna()
        feats[k] = {**meta, "days_logged": int(len(v)),
                    "usual": round(float(v.mean()), 1) if len(v) else None,
                    "low": round(float(v.quantile(0.05)), 1) if len(v) else None,
                    "high": round(float(v.quantile(0.95)), 1) if len(v) else None}
    outcomes = {}
    for out in EXPLORE_OUTCOMES:
        D = F[F[out].notna()].reset_index(drop=True)
        if len(D) < EXPLORE_MIN_DAYS:
            continue
        means = {k: (D[k].mean() if D[k].notna().any() else 0.0) for k in EXPLORE_FEATURES}
        Z = _design(D, means, sds)
        y = D[out].values.astype(float)
        base = y.mean()
        prior = pool["slopes"][out]
        b = _ridge(Z, y - base, prior, EXPLORE_PRIOR)
        boots = []
        for _ in range(EXPLORE_BOOT):
            i = rng.integers(0, len(D), len(D))
            boots.append(_ridge(Z[i], y[i] - y[i].mean(), prior, EXPLORE_PRIOR))
        cov = np.cov(np.array(boots).T)
        # held-out check: does the model beat "your usual" on days it hasn't seen?
        folds = np.arange(len(D)) % 5
        rng.shuffle(folds)
        err_m, err_b = [], []
        for f in range(5):
            tr, te = folds != f, folds == f
            if te.sum() == 0 or tr.sum() < 8:
                continue
            bt = _ridge(Z[tr], y[tr] - y[tr].mean(), prior, EXPLORE_PRIOR)
            err_m.extend(np.abs(y[te] - (y[tr].mean() + Z[te] @ bt)))
            err_b.extend(np.abs(y[te] - y[tr].mean()))
        gain = 1 - np.mean(err_m) / np.mean(err_b)
        outcomes[out] = {"usual": round(float(base), 2), "days": int(len(D)),
                         "means": {k: round(float(means[k]), 2) for k in EXPLORE_FEATURES},
                         "slopes": [round(float(v), 4) for v in b],
                         "cov": [[round(float(v), 6) for v in row] for row in cov],
                         "accuracy_gain": round(float(gain), 3),
                         "reliable": bool(gain > 0.02)}
    if not outcomes:
        return None
    return {"features": feats, "sds": {k: round(v, 3) for k, v in sds.items()},
            "outcomes": outcomes}


def explore_answer(model, inputs):
    """inputs: any one or more of relax_min, movement_min, outside_min and
    sleep_h, e.g. {"relax_min": 20}. Anything left out stays at the user's usual. Returns plain-language
    answers plus the numbers behind them."""
    if not model:
        return {"answers": [], "notes": ["Not enough days logged yet to explore. Keep logging "
                                         "mood, energy and stress and this will open up."]}
    notes, used = [], {}
    for k, v in inputs.items():
        f = model["features"].get(k)
        if f is None:
            continue
        if f["days_logged"] < EXPLORE_MIN_FEATURE:
            notes.append(f"You haven't logged {f['label']} on enough days yet, so it's left at your usual.")
            continue
        if v < f["low"] or v > f["high"]:
            clamped = min(max(v, f["low"]), f["high"])
            notes.append(f"You usually log {f['label']} between {f['low']:g} and {f['high']:g} {f['unit']}, "
                         f"so we've used {clamped:g}: we can't say much about days unlike any you've had.")
            v = clamped
        used[k] = v
    answers = []
    for out, m in model["outcomes"].items():
        z = np.array([(used.get(k, m["means"][k]) - m["means"][k]) / model["sds"][k]
                      for k in EXPLORE_FEATURES])
        change = float(z @ np.array(m["slopes"]))
        sd = float(np.sqrt(max(z @ np.array(m["cov"]) @ z, 0)))
        lo, hi = change - 1.28 * sd, change + 1.28 * sd     # ~80% likely range
        est = min(max(m["usual"] + change, 1), 5)
        good = EXPLORE_OUTCOMES[out]
        if not m["reliable"]:
            verdict, text = "unclear", (f"Your {out}: hard to predict from these yet. On your past days, "
                                        f"it didn't follow these activities closely enough to say.")
        elif lo > 0 or hi < 0:
            better = (change > 0) == good
            verdict = "better" if better else "worse"
            word = "higher" if change > 0 else "lower"
            text = (f"Your {out}: on days like this, it has tended to be {word}, around "
                    f"{est:.1f} out of 5 compared with your usual {m['usual']:.1f} "
                    f"(likely between {min(max(m['usual'] + lo, 1), 5):.1f} and "
                    f"{min(max(m['usual'] + hi, 1), 5):.1f}).")
        else:
            verdict, text = "no clear change", (f"Your {out}: no clear difference expected. Around "
                                                f"{est:.1f} out of 5, close to your usual {m['usual']:.1f}.")
        # which single activity matters most for this outcome?
        contrib = {k: abs(z[j] * m["slopes"][j]) for j, k in enumerate(EXPLORE_FEATURES)}
        top = max(contrib, key=contrib.get)
        if verdict in ("better", "worse") and top in used and contrib[top] > 0.02:
            f, usual_k = model["features"][top], m["means"][top]
            more = used[top] > usual_k
            usual_txt = f"{usual_k:.0f}" if f["unit"] == "minutes" else f"{usual_k:.1f}"
            what = (f"{used[top]:g} minutes outside" if top == "outside_min"
                    else f"{used[top]:g} {f['unit']} of {f['label']}")
            text += f" Mainly because {what} is {'more' if more else 'less'} than your usual {usual_txt}."
        answers.append({"outcome": out, "verdict": verdict, "estimate": round(est, 2),
                        "usual": m["usual"], "change": round(change, 2),
                        "likely_range": [round(m["usual"] + lo, 2), round(m["usual"] + hi, 2)],
                        "biggest_factor": (model["features"][top]["label"]
                                           if contrib[top] > 0.02 and len(used) > 1 else None),
                        "based_on_days": m["days"], "text": text})
    notes.append("An estimate from your own past days, not a promise or medical advice. "
                 "Trying it for a few days is the best way to find out.")
    return {"inputs_used": used, "answers": answers, "notes": notes}


def explore_cli(xlsx, uid, pairs):
    """python wavesix_insights.py DATA.xlsx --explore U08 relax=20 movement=30 outside=60 [sleep=7]"""
    names = {"relax": "relax_min", "relaxation": "relax_min", "movement": "movement_min",
             "move": "movement_min", "outside": "outside_min", "outdoors": "outside_min",
             "sleep": "sleep_h"}
    inputs = {}
    for p in pairs:
        k, _, v = p.partition("=")
        if k not in names or not v:
            sys.exit(f"Don't understand '{p}'. Use relax=, movement=, outside= or sleep=.")
        inputs[names[k]] = float(v)
    if not inputs:
        sys.exit("Give at least one of relax=, movement=, outside= or sleep=.")
    X, _ = load(xlsx)
    if uid not in set(X.user):
        sys.exit(f"No user {uid} in the dataset.")
    model = explore_model(np.random.default_rng(SEED), X[X.user == uid], explore_pool(X))
    res = explore_answer(model, inputs)
    print(f"What if {uid} did: " + ", ".join(f"{EXPLORE_FEATURES[k]['label']} {v:g} "
                                              f"{EXPLORE_FEATURES[k]['unit']}"
                                              for k, v in res.get("inputs_used", {}).items()))
    for a in res["answers"]:
        extra = (f" Biggest factor: {a['biggest_factor']}." if a["biggest_factor"]
                 and a["verdict"] == "no clear change" else "")
        print(" -", a["text"] + extra)
    for n in res["notes"]:
        print(" *", n)


# -------------------------------------------------------------------- main
def build(xlsx):
    rng = np.random.default_rng(SEED)
    X, users = load(xlsx)
    events = find_weather_events(X)
    links, ev_out = community(X, events)
    pool = explore_pool(X)
    out_users = []
    for _, u in users.iterrows():
        uid = u["User ID"]
        g = X[X.user == uid]
        join = pd.Timestamp(u["Join date"])
        fw_cards, fw_days = first_week(g, join, u["Main goal"], links, events)
        patterns, n_tests = user_patterns(rng, g, events)
        recipe = good_day_recipe(g)
        daily = daily_series(g, patterns, recipe)
        explore = explore_model(rng, g, pool)
        coverage = {k: int(g[k].notna().sum()) for k in
                    ("sleep_h", "caffeine", "exercise_min", "relax_min", "people",
                     "mood", "energy", "stress", "pain", "bloating")}
        out_users.append({
            "user_id": uid,
            "profile": {"age_band": u["Age band"], "device": u["Device"],
                        "main_goal": u["Main goal"], "usual_diet": u["Usual diet"],
                        "has_step_counter": u["Has step counter"] == "Yes",
                        "join_date": join.date().isoformat(),
                        "last_log_date": pd.Timestamp(u["Last log date"]).date().isoformat(),
                        "days_logged": int(len(g)), "days_logged_first_week": fw_days,
                        "days_logged_by_item": coverage},
            "status": ("patterns_ready" if patterns else "not_enough_yet"),
            "status_text": (None if patterns else
                            "Not enough days to say yet. Keep logging and your patterns will appear here."),
            "first_week": fw_cards,
            "patterns": patterns,
            "recipe": recipe,
            "daily": daily,
            "explore": explore,
            "tests_run": n_tests,
        })
    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": xlsx.split("/")[-1],
            "users": len(out_users),
            "disclaimer": ("Patterns worth noticing, not medical conclusions. "
                           "They show what tends to come before good and bad days, not what causes them."),
            "method": {
                "pattern_test": f"correlation with a {N_SHUFFLES}-shuffle permutation test, "
                                "Benjamini–Hochberg adjusted per user",
                "timing": "same day and day before (sleep is already the night before)",
                "strong": f"{MIN_DAYS_STRONG}+ paired days, shuffle p < 0.01, q < 0.05, "
                          "holds in both halves of the period, beats the user's usual rate",
                "early_hint": f"{MIN_DAYS_SHOW}+ paired days, shuffle p < 0.05, q < 0.25, "
                              "not contradicted over time, beats the user's usual rate",
                "weather": "weather patterns are re-checked without the heat-wave and cold-snap weeks",
                "explore": "per-user ridge regression on relaxation, movement, time outside and sleep, "
                           "pulled towards all users' typical effects; bootstrap 80% likely range; "
                           "5-fold held-out check against the user's average; answers only within "
                           "the range of days the user has logged",
            },
        },
        "community": {"top_links": links[:15], "weather_events": ev_out},
        "users": out_users,
    }


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if "--explore" in sys.argv:
        i = sys.argv.index("--explore")
        if len(sys.argv) < i + 2:
            sys.exit(explore_cli.__doc__)
        explore_cli(sys.argv[1], sys.argv[i + 1], sys.argv[i + 2:])
        return
    xlsx = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else "wavesix_insights.json"
    data = build(xlsx)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    n_pat = sum(len(u["patterns"]) for u in data["users"])
    n_fw = sum(len(u["first_week"]) for u in data["users"])
    print(f"Wrote {out}: {data['meta']['users']} users, {n_fw} first-week cards, "
          f"{n_pat} pattern cards.")


if __name__ == "__main__":
    main()
