"""Step 1: create a SYNTHETIC dataset and train the Random Forest.
Synthetic data is for DEMONSTRATION ONLY - it does not prove real-world accuracy."""
import numpy as np, pandas as pd, joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report

rng = np.random.default_rng(42)
n = 1000
df = pd.DataFrame({
    "marks": rng.integers(20, 100, n),
    "attendance": rng.integers(50, 100, n),
    "difficulty": rng.integers(1, 4, n),          # 1 easy, 2 medium, 3 hard
    "syllabus": rng.integers(0, 100, n),          # % completed
    "days_to_exam": rng.integers(1, 90, n),
}).astype(float)
# Rule-based "risk" + noise -> priority label (this is the synthetic ground truth)
risk = ((100-df.marks)*0.35 + (100-df.syllabus)*0.25 + df.difficulty*8
        + (100-df.attendance)*0.1 + np.maximum(0, 30-df.days_to_exam)*0.8
        + rng.normal(0, 4, n))
df["priority"] = pd.qcut(risk, 3, labels=["Low", "Medium", "High"]).astype(str)
# Add missing values on purpose so we can show imputation
for col in ["marks", "attendance", "syllabus", "days_to_exam"]:
    df.loc[rng.choice(n, 40, replace=False), col] = np.nan
df.to_csv("data/student_dataset_SYNTHETIC.csv", index=False)

X, y = df.drop(columns="priority"), df["priority"]
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
model = Pipeline([("fill", SimpleImputer(strategy="median")),
                  ("rf", RandomForestClassifier(n_estimators=150, random_state=42))])
model.fit(Xtr, ytr)
pred = model.predict(Xte)
print("Accuracy:", round(accuracy_score(yte, pred), 3))
print(classification_report(yte, pred))
print("NOTE: trained on synthetic data - demo only, not real-world accuracy.")
joblib.dump(model, "model/priority_model.joblib")
print("Saved model/priority_model.joblib")
