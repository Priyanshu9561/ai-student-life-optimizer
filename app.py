import sqlite3, datetime as dt
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, g, flash
import planner

app = Flask(__name__); app.secret_key = "change-me-for-real-use"
DB = "student.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS student(id INTEGER PRIMARY KEY, name TEXT, study_hours REAL DEFAULT 4,
  goal TEXT DEFAULT 'general fitness', experience TEXT DEFAULT 'beginner', workout_min INTEGER DEFAULT 30,
  workout_days INTEGER DEFAULT 3, equipment TEXT DEFAULT 'none');
CREATE TABLE IF NOT EXISTS subject(id INTEGER PRIMARY KEY, student_id INTEGER, name TEXT, marks REAL,
  attendance REAL, difficulty INTEGER, syllabus REAL, exam_date TEXT);
CREATE TABLE IF NOT EXISTS task(id INTEGER PRIMARY KEY, student_id INTEGER, day TEXT, title TEXT, kind TEXT,
  start INTEGER, end INTEGER, subject TEXT, done INTEGER DEFAULT 0);
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d: d.close()

def need_student(f):
    @wraps(f)
    def w(*a, **k):
        st = db().execute("SELECT * FROM student WHERE id=?", (session.get("sid"),)).fetchone()
        if not st:
            flash("Please create your profile first."); return redirect(url_for("profile"))
        return f(dict(st), *a, **k)
    return w

hm = lambda m: f"{m//60:02d}:{m%60:02d}"
app.jinja_env.filters["hm"] = hm

def get_pri(st):
    subs = [dict(r) for r in db().execute("SELECT * FROM subject WHERE student_id=?", (st["id"],))]
    today = dt.date.today().isoformat()
    missed = {}
    for r in db().execute("SELECT subject FROM task WHERE student_id=? AND kind='study' AND done=0 AND day<?", (st["id"], today)):
        missed[r["subject"]] = missed.get(r["subject"], 0) + 1
    return planner.priorities(subs, st["study_hours"], missed)

def ensure_plan(st, force=False):
    today = dt.date.today().isoformat()
    n = db().execute("SELECT COUNT(*) FROM task WHERE student_id=? AND day=?", (st["id"], today)).fetchone()[0]
    if n and not force: return
    pri = get_pri(st)
    if not pri: return
    db().execute("DELETE FROM task WHERE student_id=? AND day=?", (st["id"], today))
    for s, e, title, kind, subj in planner.schedule(st, pri):
        db().execute("INSERT INTO task(student_id,day,title,kind,start,end,subject) VALUES(?,?,?,?,?,?,?)",
                     (st["id"], today, title, kind, s, e, subj))
    db().commit()

@app.route("/")
def home(): return render_template("home.html")

@app.route("/profile", methods=["GET", "POST"])
def profile():
    st = db().execute("SELECT * FROM student WHERE id=?", (session.get("sid"),)).fetchone()
    if request.method == "POST":
        name, hrs = request.form["name"], float(request.form["study_hours"])
        if st: db().execute("UPDATE student SET name=?, study_hours=? WHERE id=?", (name, hrs, st["id"]))
        else: session["sid"] = db().execute("INSERT INTO student(name,study_hours) VALUES(?,?)", (name, hrs)).lastrowid
        db().commit(); flash("Profile saved."); return redirect(url_for("academic"))
    return render_template("profile.html", st=st)

@app.route("/academic", methods=["GET", "POST"])
@need_student
def academic(st):
    if request.method == "POST":
        f = request.form
        db().execute("INSERT INTO subject(student_id,name,marks,attendance,difficulty,syllabus,exam_date) VALUES(?,?,?,?,?,?,?)",
            (st["id"], f["name"], f["marks"], f["attendance"], f["difficulty"], f["syllabus"], f["exam_date"]))
        db().commit(); return redirect(url_for("academic"))
    subs = db().execute("SELECT * FROM subject WHERE student_id=?", (st["id"],)).fetchall()
    return render_template("academic.html", subs=subs)

@app.route("/delete/<int:i>", methods=["POST"])
@need_student
def delete(st, i):
    db().execute("DELETE FROM subject WHERE id=? AND student_id=?", (i, st["id"])); db().commit()
    return redirect(url_for("academic"))

@app.route("/fitness", methods=["GET", "POST"])
@need_student
def fitness(st):
    if request.method == "POST":
        f = request.form
        db().execute("UPDATE student SET goal=?,experience=?,workout_min=?,workout_days=?,equipment=? WHERE id=?",
            (f["goal"], f["experience"], f["workout_min"], f["workout_days"], f["equipment"], st["id"]))
        db().commit(); flash("Fitness info saved."); return redirect(url_for("workout"))
    return render_template("fitness.html", st=st)

@app.route("/study")
@need_student
def study(st): return render_template("study.html", pri=get_pri(st), st=st)

@app.route("/workout")
@need_student
def workout(st): return render_template("workout.html", wk=planner.week(st), st=st)

@app.route("/schedule")
@need_student
def schedule(st):
    ensure_plan(st)
    tasks = db().execute("SELECT * FROM task WHERE student_id=? AND day=? ORDER BY start", (st["id"], dt.date.today().isoformat())).fetchall()
    return render_template("schedule.html", tasks=tasks)

@app.route("/toggle/<int:i>", methods=["POST"])
@need_student
def toggle(st, i):
    db().execute("UPDATE task SET done=1-done WHERE id=? AND student_id=?", (i, st["id"])); db().commit()
    return redirect(request.referrer or url_for("schedule"))

@app.route("/regenerate", methods=["POST"])
@need_student
def regenerate(st):
    ensure_plan(st, force=True); flash("Plan regenerated using your latest progress.")
    return redirect(url_for("schedule"))

@app.route("/dashboard")
@need_student
def dashboard(st):
    ensure_plan(st); today = dt.date.today().isoformat()
    pri = get_pri(st)
    tasks = [dict(r) for r in db().execute("SELECT * FROM task WHERE student_id=? AND day=? ORDER BY start", (st["id"], today))]
    study_t = [t for t in tasks if t["kind"] == "study"]
    mins = lambda ts: sum(t["end"] - t["start"] for t in ts)
    wk = [dict(r) for r in db().execute("SELECT done FROM task WHERE student_id=? AND kind='workout'", (st["id"],))]
    core = [t for t in tasks if t["kind"] in ("study", "workout")]
    pct = lambda a, b: round(100 * a / b) if b else 0
    d = dict(planned=round(mins(study_t) / 60, 1), done=round(mins([t for t in study_t if t["done"]]) / 60, 1),
             workout_pct=pct(sum(w["done"] for w in wk), len(wk)),
             overall=pct(sum(t["done"] for t in core), len(core)))
    exams = sorted([p for p in pri if p["days"] is not None], key=lambda p: p["days"])
    return render_template("dashboard.html", st=st, pri=pri, tasks=study_t, d=d, exams=exams,
                           weak=[p for p in pri if p["label"] == "High"])

@app.route("/demo")
def demo():
    """Loads sample data so you can test quickly."""
    sid = db().execute("INSERT INTO student(name,study_hours) VALUES('Demo Student',4)").lastrowid
    base = dt.date.today()
    for n, m, a, d, s, days in [("Mathematics", 45, 70, 3, 30, 12), ("Programming", 78, 90, 2, 60, 20),
                                ("Data Structures", 55, 75, 3, 40, 15), ("English", 82, 95, 1, 70, 30)]:
        db().execute("INSERT INTO subject(student_id,name,marks,attendance,difficulty,syllabus,exam_date) VALUES(?,?,?,?,?,?,?)",
                     (sid, n, m, a, d, s, (base + dt.timedelta(days=days)).isoformat()))
    db().commit(); session["sid"] = sid
    return redirect(url_for("dashboard"))

with sqlite3.connect(DB) as c: c.executescript(SCHEMA)
if __name__ == "__main__": app.run(debug=True)
