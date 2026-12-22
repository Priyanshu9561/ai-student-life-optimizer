import os, datetime as dt
from functools import wraps
import joblib, pandas as pd
from flask import Flask, request, jsonify, g
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from itsdangerous import URLSafeTimedSerializer, BadData
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
url = os.getenv("DATABASE_URL", "sqlite:///dev.db").replace("postgres://", "postgresql://", 1)
prod = os.getenv("FLASK_ENV") == "production"
if prod and (url.startswith("sqlite") or not os.getenv("SECRET_KEY")):
    raise RuntimeError("Set DATABASE_URL and SECRET_KEY")
app.config.update(SQLALCHEMY_DATABASE_URI=url, SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True})
CORS(app, origins=os.getenv("FRONTEND_URL", "http://localhost:5500").rstrip("/"))
db = SQLAlchemy(app)
signer = URLSafeTimedSerializer(os.getenv("SECRET_KEY", "dev-only"))
FEATS = ["marks", "attendance", "difficulty", "syllabus", "days_to_exam"]
try: model = joblib.load("model/priority_model.joblib")
except Exception: model = None

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)

class Task(db.Model):
    __tablename__ = "tasks"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), index=True, nullable=False)
    title = db.Column(db.String(120), nullable=False)
    subject = db.Column(db.String(80))
    deadline = db.Column(db.Date, nullable=False)
    minutes = db.Column(db.Integer, nullable=False)
    difficulty = db.Column(db.Integer, nullable=False)
    importance = db.Column(db.Integer, nullable=False)
    marks = db.Column(db.Float)
    attendance = db.Column(db.Float)
    syllabus = db.Column(db.Float)
    done = db.Column(db.Boolean, default=False, nullable=False)

class Block(db.Model):
    __tablename__ = "schedules"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), index=True, nullable=False)
    task_id = db.Column(db.ForeignKey("tasks.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    start = db.Column(db.Integer, nullable=False)
    end = db.Column(db.Integer, nullable=False)
    done = db.Column(db.Boolean, default=False, nullable=False)

def today():
    try: return dt.date.fromisoformat(request.args["today"])
    except (KeyError, ValueError): return dt.date.today()

def bad(msg, code=400): return jsonify(error=msg), code

def auth(f):
    @wraps(f)
    def w(*a, **k):
        try: g.uid = signer.loads(request.headers.get("Authorization", "")[7:], max_age=86400)
        except BadData: return bad("Please log in", 401)
        return f(*a, **k)
    return w

def priority(t):
    days = max((t.deadline - today()).days, 0)
    if model is not None:
        row = pd.DataFrame([[t.marks, t.attendance, t.difficulty, t.syllabus, days]], columns=FEATS).astype(float)
        label, source = str(model.predict(row)[0]), "model"
    else:
        score = t.importance + t.difficulty + (3 if days <= 3 else 1 if days <= 10 else 0)
        label, source = "High" if score >= 7 else "Medium" if score >= 5 else "Low", "rule"
    if days <= 2 and t.importance == 3: label, source = "Critical", "rule"
    return label, source

def show(t):
    p, s = priority(t)
    return dict(id=t.id, title=t.title, subject=t.subject, deadline=t.deadline.isoformat(), minutes=t.minutes,
                difficulty=t.difficulty, importance=t.importance, marks=t.marks, attendance=t.attendance,
                syllabus=t.syllabus, done=t.done, priority=p, source=s)

@app.get("/api/health")
def health(): return jsonify(status="ok", message="Backend is running", model_loaded=model is not None)

@app.post("/api/auth/<action>")
def account(action):
    d = request.get_json(silent=True) or {}
    email, pw = str(d.get("email", "")).strip().lower(), str(d.get("password", ""))
    u = User.query.filter_by(email=email).first()
    if action == "register":
        name = str(d.get("name", "")).strip()[:80]
        if not name or "@" not in email or len(email) > 120 or len(pw) < 8:
            return bad("Name, valid email and 8+ character password required")
        if u: return bad("Email already registered", 409)
        u = User(name=name, email=email, password_hash=generate_password_hash(pw))
        db.session.add(u); db.session.commit()
    elif action != "login": return bad("Not found", 404)
    elif not u or not check_password_hash(u.password_hash, pw): return bad("Wrong email or password", 401)
    return jsonify(token=signer.dumps(u.id), name=u.name)

def fill(t, d):
    def num(k, lo, hi, optional=False):
        if optional and d.get(k) in (None, ""): return None
        v = float(d[k])
        if not lo <= v <= hi: raise ValueError
        return v
    t.title, t.subject = str(d["title"]).strip()[:120], str(d.get("subject", ""))[:80]
    if not t.title: raise ValueError
    t.deadline = dt.date.fromisoformat(d["deadline"])
    t.minutes = int(num("minutes", 10, 3000))
    t.difficulty, t.importance = int(num("difficulty", 1, 3)), int(num("importance", 1, 3))
    for k in ("marks", "attendance", "syllabus"): setattr(t, k, num(k, 0, 100, True))

@app.route("/api/tasks", methods=["GET", "POST"])
@app.route("/api/tasks/<int:i>", methods=["PUT", "DELETE", "PATCH"])
@auth
def tasks(i=None):
    if request.method == "GET":
        return jsonify([show(t) for t in Task.query.filter_by(user_id=g.uid).order_by(Task.done, Task.deadline)])
    t = Task.query.filter_by(id=i, user_id=g.uid).first() if i else Task(user_id=g.uid)
    if not t: return bad("Task not found", 404)
    if request.method in ("POST", "PUT"):
        try: fill(t, request.get_json(silent=True) or {})
        except (KeyError, ValueError, TypeError): return bad("Check the task fields")
        db.session.add(t)
    elif request.method == "PATCH": t.done = not t.done
    if i: Block.query.filter_by(task_id=i, done=False).delete()
    if request.method == "DELETE":
        Block.query.filter_by(task_id=i).delete(); db.session.delete(t)
    db.session.commit()
    return jsonify(ok=True)

@app.post("/api/planner/generate")
@auth
def generate():
    d = request.get_json(silent=True) or {}
    try:
        hours, start = float(d["hours"]), int(d["start"].split(":")[0])*60 + int(d["start"].split(":")[1])
        if not (0.5 <= hours <= 10 and 0 <= start < 1380): raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, IndexError): return bad("Hours 0.5-10 and a start time required")
    first = today()
    Block.query.filter(Block.user_id == g.uid, Block.date >= first, Block.done.is_(False)).delete()
    rank = ["Critical", "High", "Medium", "Low"]
    queue = sorted(Task.query.filter_by(user_id=g.uid, done=False), key=lambda t: (rank.index(priority(t)[0]), t.deadline))
    left = {t.id: t.minutes - sum(b.end-b.start for b in Block.query.filter_by(task_id=t.id, done=True)) for t in queue}
    for n in range(7):
        day, cur = first + dt.timedelta(n), start
        kept = Block.query.filter_by(user_id=g.uid, date=day).all()
        budget = int(hours*60) - sum(b.end-b.start for b in kept)
        cur = max([cur] + [b.end + 10 for b in kept])
        for t in queue:
            while left[t.id] > 0 and budget > 0 and t.deadline >= day:
                m = min(50, left[t.id], budget, 1440-cur)
                if m < 10: break
                db.session.add(Block(user_id=g.uid, task_id=t.id, date=day, start=cur, end=cur+m))
                cur += m+10; budget -= m; left[t.id] -= m
    db.session.commit()
    return jsonify(unscheduled=[t.title for t in queue if left[t.id] >= 10])

@app.get("/api/planner")
@auth
def plan():
    q = db.session.query(Block, Task.title).join(Task, Task.id == Block.task_id).filter(Block.user_id == g.uid, Block.date >= today())
    return jsonify([dict(id=b.id, title=n, date=b.date.isoformat(), start=b.start, end=b.end, done=b.done)
                    for b, n in q.order_by(Block.date, Block.start)])

@app.patch("/api/planner/<int:i>")
@auth
def tick(i):
    b = Block.query.filter_by(id=i, user_id=g.uid).first()
    if not b: return bad("Not found", 404)
    b.done = not b.done; db.session.commit()
    return jsonify(ok=True)

@app.get("/api/dashboard")
@auth
def dashboard():
    ts = Task.query.filter_by(user_id=g.uid).all()
    week = [today() - dt.timedelta(n) for n in range(6, -1, -1)]
    bs = Block.query.filter_by(user_id=g.uid, done=True).all()
    n = sum(t.done for t in ts)
    return jsonify(total=len(ts), completed=n, pending=len(ts)-n, productivity=round(100*n/len(ts)) if ts else 0,
                   week=[dict(date=d.isoformat(), minutes=sum(b.end-b.start for b in bs if b.date == d)) for d in week])

with app.app_context(): db.create_all()
