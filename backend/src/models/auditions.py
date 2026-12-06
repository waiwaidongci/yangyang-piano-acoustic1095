from uuid import uuid4

from psycopg.types.json import Jsonb


SUMMARY = "id, run_id, recordings, created_at"


def create(conn, run_id, recordings, actor):
    return conn.execute(
        f"INSERT INTO audition_rounds(id,run_id,recordings,created_by) VALUES (%s,%s,%s,%s) RETURNING {SUMMARY}",
        (uuid4(), run_id, Jsonb(recordings), actor),
    ).fetchone()


def retrieve(conn, round_id, lock=False):
    statement = "SELECT * FROM audition_rounds WHERE id=%s FOR UPDATE" if lock else f"SELECT {SUMMARY} FROM audition_rounds WHERE id=%s"
    return conn.execute(statement, (round_id,)).fetchone()


def latest(conn, run_id, limit, offset):
    return conn.execute(
        f"SELECT {SUMMARY} FROM audition_rounds WHERE run_id=%s ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (run_id, limit, offset),
    ).fetchall()


def append(conn, round_id, kind, payload, actor):
    return conn.execute(
        "INSERT INTO audition_events(round_id,kind,payload,created_by) VALUES (%s,%s,%s,%s) RETURNING id, kind, payload, created_at",
        (round_id, kind, Jsonb(payload), actor),
    ).fetchone()


def events(conn, round_id):
    return conn.execute(
        "SELECT id, kind, payload, created_at FROM audition_events WHERE round_id=%s ORDER BY id",
        (round_id,),
    ).fetchall()
