"""All planning logic: ML priorities, workout templates, daily schedule."""
import datetime as dt, joblib, pandas as pd
FEATS = ["marks", "attendance", "difficulty", "syllabus", "days_to_exam"]
W = {"High": 3, "Medium": 2, "Low": 1}
_model = None

def model():
    global _model
    if _model is None:
        _model = joblib.load("model/priority_model.joblib")
    return _model

def days_left(s):
    try: return max((dt.date.fromisoformat(s) - dt.date.today()).days, 0)
    except Exception: return None

def priorities(subjects, hours, missed):
    """ML step: predict priority per subject, then split study hours by it.
    Subjects whose tasks were MISSED earlier get a boost (adaptive part)."""
    if not subjects: return []
    X = pd.DataFrame([{"marks": s["marks"], "attendance": s["attendance"],
        "difficulty": s["difficulty"], "syllabus": s["syllabus"],
        "days_to_exam": days_left(s["exam_date"])} for s in subjects])[FEATS].astype(float)
    m = model(); P = m.predict_proba(X); labels = m.predict(X)
    out = []
    for s, p, l in zip(subjects, P, labels):
        score = sum(pi * W[c] for pi, c in zip(p, m.classes_))
        w = score * (1 + 0.25 * min(missed.get(s["name"], 0), 4))
        out.append(dict(name=s["name"], marks=s["marks"], syllabus=s["syllabus"],
            exam_date=s["exam_date"], days=days_left(s["exam_date"]), label=l,
            score=round(score, 2), w=w))
    tot = sum(o["w"] for o in out)
    for o in out: o["hours"] = round(hours * o["w"] / tot, 1)
    return sorted(out, key=lambda o: -o["w"])

# (name, sets, reps, minutes, rest_sec, equipment)
T = {
 "general fitness": [("March in place (warm-up)",1,"5 min",5,0,"none"),("Bodyweight squats",3,"12",4,45,"none"),
   ("Push-ups (knees allowed)",3,"8",4,45,"none"),("Plank",3,"20 sec",3,30,"none"),
   ("Dumbbell rows",3,"10",4,45,"dumbbells"),("Jumping jacks",3,"30 sec",3,30,"none"),("Cool-down stretch",1,"5 min",5,0,"none")],
 "weight management": [("Jumping jacks (warm-up)",2,"40 sec",3,20,"none"),("High knees",3,"30 sec",3,30,"none"),
   ("Mountain climbers",3,"30 sec",3,30,"none"),("Bodyweight squats",3,"15",4,40,"none"),("Lunges",3,"10 / leg",5,45,"none"),
   ("Dumbbell squat-press",3,"10",4,45,"dumbbells"),("Cool-down stretch",1,"5 min",5,0,"none")],
 "strength": [("Arm circles (warm-up)",1,"1 min",2,0,"none"),("Squats",4,"10",5,60,"none"),("Push-ups",4,"8",5,60,"none"),
   ("Dumbbell shoulder press",3,"10",4,60,"dumbbells"),("Band pull-apart",3,"12",3,45,"bands"),
   ("Glute bridges",3,"12",4,45,"none"),("Plank",3,"30 sec",3,30,"none"),("Cool-down stretch",1,"5 min",5,0,"none")],
 "flexibility": [("Cat-cow",2,"10",3,0,"none"),("Hamstring stretch",2,"30 sec / leg",3,0,"none"),("Child's pose",2,"30 sec",2,0,"none"),
   ("Hip flexor stretch",2,"30 sec / leg",3,0,"none"),("Shoulder stretch",2,"30 sec / arm",3,0,"none"),("Spinal twist",2,"30 sec / side",3,0,"none")],
}
DAYS = {1:[2],2:[0,3],3:[0,2,4],4:[0,1,3,4],5:[0,1,2,3,4],6:[0,1,2,3,4,5],7:list(range(7))}
NAMES = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]

def workout(st):
    """Safe predefined templates filtered by equipment and time. No medical advice."""
    items = [e for e in T[st["goal"]] if e[5] in ("none", st["equipment"])]
    mid = items[1:-1] if len(items) > 2 else []
    chosen, used = [items[0]], items[0][3] + (items[-1][3] if len(items) > 1 else 0)
    for e in mid:
        if used + e[3] <= st["workout_min"]: chosen.append(e); used += e[3]
    if len(items) > 1: chosen.append(items[-1])
    plus = 1 if st["experience"] == "intermediate" else 0
    return [dict(name=e[0], sets=e[1] + (plus if e[1] > 1 and e[3] > 3 else 0), reps=e[2],
                 minutes=e[3], rest=e[4]) for e in chosen]

def week(st):
    days = DAYS[min(max(st["workout_days"], 1), 7)]
    return [dict(day=NAMES[d], exercises=workout(st)) for d in days]

def schedule(st, pri):
    """Build today's timeline with NO overlaps: reserved blocks first, study fills the gaps."""
    today = dt.date.today(); res = [(8*60, 8*60+30, "Breakfast", "meal", ""),
        (13*60, 13*60+45, "Lunch", "meal", ""), (20*60, 20*60+45, "Dinner", "meal", "")]
    if today.weekday() in DAYS[min(max(st["workout_days"], 1), 7)]:
        res.append((17*60, 17*60 + st["workout_min"], f"Workout ({st['goal']})", "workout", ""))
    over = lambda a, b: any(a < r[1] and b > r[0] for r in res)
    queues = {}
    for p in pri:
        left, q = int(p["hours"] * 60), []
        while left >= 20: q.append((p["name"], min(50, left))); left -= 50
        queues[p["name"]] = q
    chunks = []
    while any(queues.values()):
        for p in pri:
            if queues[p["name"]]: chunks.append(queues[p["name"]].pop(0))
    tasks, cur = list(res), 9*60
    for name, m in chunks:
        while over(cur, cur + m): cur = max(r[1] for r in res if cur < r[1] and cur + m > r[0])
        if cur + m > 22*60: break
        tasks.append((cur, cur + m, f"Study: {name}", "study", name)); cur += m
        if not over(cur, cur + 10): tasks.append((cur, cur + 10, "Break", "break", "")); cur += 10
    return sorted(tasks)
