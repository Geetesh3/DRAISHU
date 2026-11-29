import os
import json
import sqlite3
from datetime import datetime
from typing import Optional, List, Dict, Any

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
SQLITE_LOG_PATH = os.environ.get("SQLITE_LOG_PATH", "dr_aishu_logs.db")


def _use_postgres() -> bool:
    return DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://")


def init_db():
    if _use_postgres():
        import psycopg2
        conn = psycopg2.connect(DATABASE_URL)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS consultations (
                id SERIAL PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                app_user_id TEXT,
                symptoms TEXT NOT NULL,
                age_group TEXT DEFAULT 'Adults 18+',
                duration TEXT DEFAULT 'Unknown',
                has_image BOOLEAN DEFAULT FALSE,
                emergency_flag BOOLEAN DEFAULT FALSE,
                ai_output TEXT NOT NULL,
                rating INTEGER,
                corrected_guidance TEXT,
                reviewer_role TEXT
            );
        """)
        conn.commit()
        cur.close()
        conn.close()
    else:
        conn = sqlite3.connect(SQLITE_LOG_PATH)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS consultations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                app_user_id TEXT,
                symptoms TEXT NOT NULL,
                age_group TEXT DEFAULT 'Adults 18+',
                duration TEXT DEFAULT 'Unknown',
                has_image INTEGER DEFAULT 0,
                emergency_flag INTEGER DEFAULT 0,
                ai_output TEXT NOT NULL,
                rating INTEGER,
                corrected_guidance TEXT,
                reviewer_role TEXT
            );
        """)
        conn.commit()
        conn.close()


def log_consultation(
    symptoms: str,
    age_group: str,
    duration: str,
    has_image: bool,
    emergency_flag: bool,
    ai_output: str,
    app_user_id: Optional[str] = None,
) -> int:
    if _use_postgres():
        import psycopg2
        conn = psycopg2.connect(DATABASE_URL)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO consultations
                (app_user_id, symptoms, age_group, duration, has_image, emergency_flag, ai_output)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id;
            """,
            (app_user_id, symptoms, age_group, duration, has_image, emergency_flag, ai_output),
        )
        row_id = cur.fetchone()[0]
        conn.commit()
        cur.close()
        conn.close()
        return int(row_id)
    else:
        conn = sqlite3.connect(SQLITE_LOG_PATH)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO consultations
                (app_user_id, symptoms, age_group, duration, has_image, emergency_flag, ai_output)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (app_user_id, symptoms, age_group, duration, int(has_image), int(emergency_flag), ai_output),
        )
        row_id = cur.lastrowid
        conn.commit()
        conn.close()
        return int(row_id)


def update_feedback(
    consultation_id: int,
    rating: int,
    corrected_guidance: Optional[str] = None,
    reviewer_role: str = "User",
) -> bool:
    if _use_postgres():
        import psycopg2
        conn = psycopg2.connect(DATABASE_URL)
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE consultations
            SET rating = %s, corrected_guidance = %s, reviewer_role = %s
            WHERE id = %s;
            """,
            (rating, corrected_guidance, reviewer_role, consultation_id),
        )
        updated = cur.rowcount > 0
        conn.commit()
        cur.close()
        conn.close()
        return updated
    else:
        conn = sqlite3.connect(SQLITE_LOG_PATH)
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE consultations
            SET rating = ?, corrected_guidance = ?, reviewer_role = ?
            WHERE id = ?
            """,
            (rating, corrected_guidance, reviewer_role, consultation_id),
        )
        updated = cur.rowcount > 0
        conn.commit()
        conn.close()
        return updated


def export_training_rows(min_rating: int = 4, limit: int = 1000) -> List[Dict[str, Any]]:
    if _use_postgres():
        import psycopg2
        conn = psycopg2.connect(DATABASE_URL)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, symptoms, age_group, duration, ai_output, corrected_guidance, rating
            FROM consultations
            WHERE rating >= %s OR corrected_guidance IS NOT NULL
            ORDER BY id DESC
            LIMIT %s;
            """,
            (min_rating, limit),
        )
        rows = cur.fetchall()
        cur.close()
        conn.close()
    else:
        conn = sqlite3.connect(SQLITE_LOG_PATH)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, symptoms, age_group, duration, ai_output, corrected_guidance, rating
            FROM consultations
            WHERE rating >= ? OR corrected_guidance IS NOT NULL
            ORDER BY id DESC
            LIMIT ?
            """,
            (min_rating, limit),
        )
        rows = cur.fetchall()
        conn.close()

    training_jsonl = []
    for r in rows:
        _, symptoms, age_group, duration, ai_output, corrected, _ = r
        target = corrected.strip() if (corrected and corrected.strip()) else ai_output
        prompt = f"Patient Age Group: {age_group} | Duration: {duration}\nSymptoms: {symptoms}"
        training_jsonl.append({
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": prompt}]},
                {"role": "assistant", "content": [{"type": "text", "text": target}]},
            ]
        })
    return training_jsonl
