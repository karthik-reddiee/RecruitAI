
import sqlite3
from pathlib import Path

DATABASE_PATH = Path(__file__).resolve().parent / "recruitai.db"


def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS candidates (
                candidate_id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_name TEXT NOT NULL,
                phone_number TEXT NOT NULL UNIQUE,
                email TEXT,
                position TEXT NOT NULL,
                experience REAL NOT NULL,
                preferred_language TEXT NOT NULL,
                contact_consent INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending'
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS interview_sessions (
                session_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                candidate_id INTEGER,
                language TEXT NOT NULL DEFAULT 'English',
                status TEXT NOT NULL DEFAULT 'active',
                outcome TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(candidate_id) REFERENCES candidates(candidate_id)
            )
        """)
        for statement in (
            "ALTER TABLE interview_sessions ADD COLUMN current_stage TEXT NOT NULL DEFAULT 'Introduction'",
            "ALTER TABLE interview_sessions ADD COLUMN stage_index INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE interview_sessions ADD COLUMN questions_planned INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE interview_sessions ADD COLUMN questions_asked INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE interview_sessions ADD COLUMN questions_answered INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE interview_sessions ADD COLUMN pending_followups INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE interview_sessions ADD COLUMN skipped_questions INTEGER NOT NULL DEFAULT 0",
        ):
            try:
                connection.execute(statement)
            except sqlite3.OperationalError as error:
                if "duplicate column name" not in str(error):
                    raise
        connection.execute("""
            CREATE TABLE IF NOT EXISTS interview_questions (
                question_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                stage TEXT NOT NULL,
                question_text TEXT NOT NULL,
                question_key TEXT NOT NULL,
                sequence_number INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'ASKED',
                answer_message_id INTEGER,
                follow_up_for INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(session_id, question_key),
                FOREIGN KEY(session_id) REFERENCES interview_sessions(session_id),
                FOREIGN KEY(answer_message_id) REFERENCES interview_messages(message_id)
            )
        """)
        for statement in (
            "ALTER TABLE interview_questions ADD COLUMN category TEXT NOT NULL DEFAULT 'general'",
            "ALTER TABLE interview_questions ADD COLUMN related_skill TEXT",
            "ALTER TABLE interview_questions ADD COLUMN difficulty TEXT NOT NULL DEFAULT 'MEDIUM'",
            "ALTER TABLE interview_questions ADD COLUMN parent_question_id INTEGER",
            "ALTER TABLE interview_questions ADD COLUMN evaluation_json TEXT",
        ):
            try:
                connection.execute(statement)
            except sqlite3.OperationalError as error:
                if "duplicate column name" not in str(error):
                    raise
        connection.execute("""
            CREATE TABLE IF NOT EXISTS interview_messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                language TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(session_id) REFERENCES interview_sessions(session_id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS candidate_evaluations (
                evaluation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL UNIQUE,
                candidate_id INTEGER,
                summary TEXT NOT NULL,
                strengths TEXT NOT NULL DEFAULT '[]',
                concerns TEXT NOT NULL DEFAULT '[]',
                recommendation TEXT NOT NULL DEFAULT 'Pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(session_id) REFERENCES interview_sessions(session_id),
                FOREIGN KEY(candidate_id) REFERENCES candidates(candidate_id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                session_id TEXT,
                candidate_id INTEGER,
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS interview_skill_performance (
                performance_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                skill_name TEXT NOT NULL,
                questions_asked INTEGER NOT NULL DEFAULT 0,
                evaluated_answers INTEGER NOT NULL DEFAULT 0,
                average_score REAL,
                strengths TEXT NOT NULL DEFAULT '[]',
                knowledge_gaps TEXT NOT NULL DEFAULT '[]',
                evidence TEXT NOT NULL DEFAULT '[]',
                UNIQUE(session_id, skill_name),
                FOREIGN KEY(session_id) REFERENCES interview_sessions(session_id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS interview_reports (
                report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL UNIQUE,
                report_json TEXT NOT NULL,
                recommendation TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(session_id) REFERENCES interview_sessions(session_id)
            )
        """)
        connection.commit()
