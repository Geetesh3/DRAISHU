import os
import re
import json
import sqlite3
import tempfile
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from PIL import Image

from db import init_db, log_consultation, update_feedback, export_training_rows

app = FastAPI(title="Dr. Aishu Pro 24/7 API", version="2.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MED_SQLITE_DB = os.environ.get("MED_SQLITE_DB", "dr_aishu_meds.db")
ADMIN_API_KEY = os.environ.get("ADMIN_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GOOGLE_API_KEY", "")

RED_FLAGS = [
    "chest pain", "difficulty breathing", "trouble breathing", "shortness of breath",
    "unconscious", "unresponsive", "seizure", "convulsion", "stroke", "face drooping",
    "slurred speech", "severe bleeding", "vomiting blood", "blood in stool",
    "coughing blood", "suicid", "overdose", "anaphylaxis", "swollen tongue", "blue lips"
]


@app.on_event("startup")
def on_startup():
    init_db()


def search_medicines(query: str, limit: int = 4):
    if not os.path.exists(MED_SQLITE_DB) or not query.strip():
        return []
    safe_q = re.sub(r"[^a-zA-Z0-9\s]", " ", query).strip()
    fts_q = " OR ".join(f'"{tok}"*' for tok in safe_q.split() if len(tok) >= 2)
    if not fts_q:
        return []
    conn = sqlite3.connect(MED_SQLITE_DB)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT m.name, m.price_inr, m.full_composition, m.Indication, m."Timing Guidance"
        FROM medicines_fts f
        JOIN medicines m ON m.rowid = f.rowid
        WHERE medicines_fts MATCH ?
        LIMIT ?
        """,
        (fts_q, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/health")
def health():
    return {"status": "online", "service": "dr-aishu-24-7"}


@app.post("/consult")
async def consult(
    symptoms: str = Form(...),
    age_group: str = Form("Adults 18+"),
    duration: str = Form("Unknown"),
    app_user_id: Optional[str] = Form(None),
    image: Optional[UploadFile] = File(None),
):
    emergency = any(flag in symptoms.lower() for flag in RED_FLAGS)
    meds = search_medicines(symptoms, limit=4)
    med_text = "\n".join(
        f"- {m['name']} ({m['full_composition']}) | ₹{m['price_inr']} | {m['Indication']} | {m['Timing Guidance']}"
        for m in meds
    ) or "No direct brand match."

    prompt = (
        f"You are Dr. Aishu, a careful clinical information assistant.\n"
        f"Age Group: {age_group} | Duration: {duration}\n"
        f"Symptoms: {symptoms}\n\n"
        f"[MATCHED INDIAN MEDICINES]\n{med_text}\n\n"
        f"Provide: 1) Possible Conditions, 2) Severity, 3) Safe OTC/Reference Guidance, "
        f"4) Timing & Recovery Routine, 5) Urgent Doctor Warning. End with a medical disclaimer."
    )

    img_path = None
    has_image = False
    try:
        if image is not None:
            has_image = True
            suffix = os.path.splitext(image.filename or ".jpg")[1] or ".jpg"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(await image.read())
                img_path = tmp.name

        if GEMINI_API_KEY:
            from google import genai
            client = genai.Client(api_key=GEMINI_API_KEY)
            parts = [prompt]
            if img_path:
                parts.append(Image.open(img_path).convert("RGB"))
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=parts)
            ai_output = resp.text
        else:
            ai_output = f"[API Key Missing - Catalog Fallback]\n{med_text}"

        if emergency:
            ai_output = "URGENT EMERGENCY RED FLAG: Call 112 / 108 immediately.\n\n" + ai_output

        consultation_id = log_consultation(
            symptoms=symptoms,
            age_group=age_group,
            duration=duration,
            has_image=has_image,
            emergency_flag=emergency,
            ai_output=ai_output,
            app_user_id=app_user_id,
        )

        return {
            "status": "success",
            "consultation_id": consultation_id,
            "emergency_flag": emergency,
            "matched_medicines": meds,
            "report": ai_output,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if img_path and os.path.exists(img_path):
            os.remove(img_path)


class FeedbackPayload(BaseModel):
    consultation_id: int
    rating: int
    corrected_guidance: Optional[str] = None
    reviewer_role: str = "User"


@app.post("/feedback")
def submit_feedback(payload: FeedbackPayload):
    ok = update_feedback(
        consultation_id=payload.consultation_id,
        rating=payload.rating,
        corrected_guidance=payload.corrected_guidance,
        reviewer_role=payload.reviewer_role,
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Consultation ID not found.")
    return {"status": "success", "consultation_id": payload.consultation_id}


@app.get("/export-training-data", response_class=PlainTextResponse)
def export_training_data(min_rating: int = 4, x_admin_key: Optional[str] = Header(None)):
    if ADMIN_API_KEY and x_admin_key != ADMIN_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid admin key.")
    rows = export_training_rows(min_rating=min_rating)
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
