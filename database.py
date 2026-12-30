import sqlite3
import os
import json
from datetime import datetime, timezone, timedelta
import psycopg
from psycopg.rows import dict_row

# Múi giờ Hà Nội (UTC+7)
HANOI_TZ = timezone(timedelta(hours=7))

def now_hanoi():
    """Lấy thời gian hiện tại theo giờ Hà Nội"""
    return datetime.now(HANOI_TZ)

DB_PATH = os.getenv("EDUSAFE_SQLITE_PATH", os.path.join(os.path.dirname(__file__), "edusafe.db"))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USING_POSTGRES = bool(DATABASE_URL)
if os.getenv("RENDER_SERVICE_ID") and not USING_POSTGRES:
    raise RuntimeError("Bắt buộc phải có DATABASE_URL trên Render; từ chối sử dụng bộ nhớ tạm thời (ephemeral) của SQLite.")
IntegrityError = psycopg.IntegrityError if USING_POSTGRES else sqlite3.IntegrityError


def _replace_sqlite_placeholders(query):
    """Chuyển đổi dấu tham số của SQLite mà không làm thay đổi các dấu chấm hỏi nằm trong chuỗi trích dẫn."""
    result = []
    in_single_quote = False
    in_double_quote = False
    index = 0

    while index < len(query):
        char = query[index]
        if char == "'" and not in_double_quote:
            if in_single_quote and index + 1 < len(query) and query[index + 1] == "'":
                result.append("''")
                index += 2
                continue
            in_single_quote = not in_single_quote
        elif char == '"' and not in_single_quote:
            if in_double_quote and index + 1 < len(query) and query[index + 1] == '"':
                result.append('""')
                index += 2
                continue
            in_double_quote = not in_double_quote

        result.append("%s" if char == "?" and not in_single_quote and not in_double_quote else char)
        index += 1

    return "".join(result)


class _PostgresCursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, query, params=None):
        query = _replace_sqlite_placeholders(query)
        if params is None:
            self._cursor.execute(query)
        else:
            self._cursor.execute(query, params)
        return self

    def executemany(self, query, params_seq):
        self._cursor.executemany(_replace_sqlite_placeholders(query), params_seq)
        return self

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class _PostgresConnection:
    def __init__(self, connection):
        self._connection = connection

    def cursor(self):
        return _PostgresCursor(self._connection.cursor())

    def __getattr__(self, name):
        return getattr(self._connection, name)


def _execute_schema(cursor, statement):
    if USING_POSTGRES:
        statement = statement.replace(
            "INTEGER PRIMARY KEY AUTOINCREMENT",
            "SERIAL PRIMARY KEY",
        )
    cursor.execute(statement)


def archive_yesterday_moods():
    """Chuyen nhat ky cu (truoc hom nay) vao bang luu tru va xoa khoi bang chinh.

    TAM DUNG theo yeu cau26/12/2026: nhat ky luu VINH VIEN — khong tu chuyen
    sau30 ngay nua. Neu muon bat lai, xoa3 dong return o day."""
    return  # <== nhat ky luu vinh vien (khong archive tu dong)
    conn = get_db()
    c = conn.cursor()
    today = (now_hanoi().date() - timedelta(days=30)) if USING_POSTGRES else (now_hanoi().date() - timedelta(days=30)).isoformat()
    date_expression = "created_at::date" if USING_POSTGRES else "substr(created_at,1,10)"
    c.execute("INSERT INTO mood_logs_archive (id, user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period, created_at)"
              f" SELECT id, user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period, created_at FROM mood_logs WHERE {date_expression} < ?", (today,))
    c.execute(f"DELETE FROM mood_logs WHERE {date_expression} < ?", (today,))
    conn.commit()
    conn.close()


def get_mood_streak(user_id):
    """So ngay lien tiep gan nhat co dang nhat ky."""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT created_at, period FROM mood_logs WHERE user_id=? ORDER BY created_at DESC", (user_id,))
    rows = c.fetchall()
    try:
        c.execute("SELECT created_at, period FROM mood_logs_archive WHERE user_id=? ORDER BY created_at DESC", (user_id,))
        rows = rows + c.fetchall()
    except Exception:
        pass
    dates = set()
    for row in rows:
        try:
            d = str(row["created_at"])[:10]
            dates.add(d)
        except Exception:
            pass
    conn.close()
    if not dates:
        return 0
    sorted_dates = sorted(dates, reverse=True)
    from datetime import date as _date, timedelta as _td
    # 2 ngay khong co nhat ky (ke tu hom nay) -> chuoi ve 0, khong hien so cu
    if (now_hanoi().date() - _date.fromisoformat(sorted_dates[0])).days >= 2:
        return 0
    streak = 1
    try:
        prev = _date.fromisoformat(sorted_dates[0])
        for d in sorted_dates[1:]:
            cur = _date.fromisoformat(d)
            if prev - cur == _td(days=1):
                streak += 1
                prev = cur
            elif prev == cur:
                pass
            else:
                break
    except Exception:
        pass
    return streak


def get_db():
    if USING_POSTGRES:
        connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        return _PostgresConnection(connection)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def reset_id_sequence(table, connection=None):
    """Cập nhật bộ đếm số tự động (serial sequence) của PostgreSQL lên tiếp sau khi khôi phục dữ liệu có sẵn mã ID."""
    if not USING_POSTGRES:
        return
    if table not in {"users", "mood_logs", "reports"}:
        raise ValueError(f"Unsupported serial table: {table}")

    owns_connection = connection is None
    conn = connection or get_db()
    try:
        c = conn.cursor()
        c.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {table}"
        )
        if owns_connection:
            conn.commit()
    except Exception:
        if owns_connection:
            conn.rollback()
        raise
    finally:
        if owns_connection:
            conn.close()


def init_db():
    conn = get_db()
    c = conn.cursor()

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'student',
        phone TEXT DEFAULT '',
        class_name TEXT DEFAULT '',
        parent_id INTEGER DEFAULT NULL,
        student_code TEXT DEFAULT '',
        is_active INTEGER DEFAULT 1,
        last_login TIMESTAMP DEFAULT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT UNIQUE NOT NULL,
        user_id INTEGER,
        model_used TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (session_id) REFERENCES sessions(session_id)
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS mood_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        mood TEXT DEFAULT 'binhthuong',
        mood_emoji TEXT DEFAULT '',
        mood_label TEXT DEFAULT '',
        note TEXT DEFAULT '',
        safety_score INTEGER DEFAULT 85,
        risk_level TEXT DEFAULT 'low',
        period TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )""");
    if USING_POSTGRES:
        c.execute("ALTER TABLE mood_logs ADD COLUMN IF NOT EXISTS period TEXT DEFAULT ''")
    else:
        try:
            c.execute("ALTER TABLE mood_logs ADD COLUMN period TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass

    # Archive gach tung nhat ky cu (truoc hom nay)
    _execute_schema(c, "CREATE TABLE IF NOT EXISTS mood_logs_archive (id INTEGER, user_id INTEGER, mood TEXT, mood_emoji TEXT, mood_label TEXT, note TEXT, safety_score INTEGER, risk_level TEXT, period TEXT, created_at TIMESTAMP)")

    # Thung rac - luu tam nhat ky da xoa
    _execute_schema(c, """CREATE TABLE IF NOT EXISTS mood_logs_trash (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        original_id INTEGER,
        user_id INTEGER,
        mood TEXT DEFAULT 'binhthuong',
        mood_emoji TEXT DEFAULT '',
        mood_label TEXT DEFAULT '',
        note TEXT DEFAULT '',
        safety_score INTEGER DEFAULT 85,
        risk_level TEXT DEFAULT 'low',
        period TEXT DEFAULT '',
        created_at TIMESTAMP,
        deleted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        student_name TEXT DEFAULT '',
        class_name TEXT DEFAULT '',
        report_type TEXT DEFAULT 'other',
        description TEXT DEFAULT '',
        location TEXT DEFAULT '',
        witnesses TEXT DEFAULT '',
        severity TEXT DEFAULT 'medium',
        status TEXT DEFAULT 'pending',
        notes TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS staff_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        teacher_id INTEGER NOT NULL,
        teacher_name TEXT NOT NULL,
        class_name TEXT DEFAULT '',
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        priority TEXT DEFAULT 'normal',
        status TEXT DEFAULT 'pending',
        admin_notes TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        title TEXT NOT NULL,
        message TEXT NOT NULL,
        severity TEXT DEFAULT 'warning',
        target_role TEXT DEFAULT 'teacher',
        status TEXT DEFAULT 'unread',
        notes TEXT DEFAULT '',
        intervention TEXT DEFAULT '',
        intervention_note TEXT DEFAULT '',
        intervention_status TEXT DEFAULT '',
        intervention_at TIMESTAMP DEFAULT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )""")
    # Bang cu chua co cot bien phap can thiep -> them vao
    _iv_cols = [
        ("intervention", "TEXT DEFAULT ''"),
        ("intervention_note", "TEXT DEFAULT ''"),
        ("intervention_status", "TEXT DEFAULT ''"),
        ("intervention_at", "TIMESTAMP DEFAULT NULL"),
    ]
    if USING_POSTGRES:
        for _col, _typ in _iv_cols:
            c.execute(f"ALTER TABLE alerts ADD COLUMN IF NOT EXISTS {_col} {_typ}")
    else:
        for _col, _typ in _iv_cols:
            try:
                c.execute(f"ALTER TABLE alerts ADD COLUMN {_col} {_typ}")
            except sqlite3.OperationalError:
                pass

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS risk_assessments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT,
        user_id INTEGER,
        risk_level TEXT DEFAULT 'low',
        risk_score INTEGER DEFAULT 0,
        factors TEXT DEFAULT '[]',
        recommendation TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS quiz_scores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE,
        score INTEGER DEFAULT 0,
        total INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS config (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT UNIQUE NOT NULL,
        value TEXT NOT NULL
    )""")

    _execute_schema(c, """CREATE TABLE IF NOT EXISTS student_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        teacher_id INTEGER,
        note TEXT NOT NULL,
        created_at TEXT
    )""")

    # Thu tu giao vien gui ve phu huynh ve tinh hinh con em
    _execute_schema(c, """CREATE TABLE IF NOT EXISTS parent_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        teacher_id INTEGER,
        message TEXT NOT NULL,
        is_read INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (student_id) REFERENCES users(id)
    )""")
    _seed_data(c)
    conn.commit()
    conn.close()


def _seed_data(c):
    from auth import hash_password

    c.execute("SELECT COUNT(*) as cnt FROM users")
    if c.fetchone()["cnt"] == 0:
        admin_password = os.getenv("INITIAL_ADMIN_PASSWORD")
        if USING_POSTGRES and not admin_password:
            print("[Database] Set INITIAL_ADMIN_PASSWORD to create the first Neon admin account.")
            return
        if not admin_password:
            admin_password = "admin123"
        users = [
            ("admin", "admin@edusafe.vn", hash_password(admin_password), "Quản trị viên", "admin", "0123456789", "", None, "ADMIN01"),
        ]
        c.executemany("INSERT INTO users (username, email, password_hash, full_name, role, phone, class_name, parent_id, student_code, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      [(u[0], u[1], u[2], u[3], u[4], u[5], u[6], u[7], u[8], now_hanoi().strftime("%Y-%m-%d %H:%M:%S")) for u in users])

        
        




# ==================== USER ====================
def create_user(username, email, password_hash, full_name, role, phone="", class_name="", parent_id=None, student_code=""):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO users (username, email, password_hash, full_name, role, phone, class_name, parent_id, student_code, created_at) VALUES (?,?,?,?,?,?,?,?,?,?) RETURNING id",
              (username, email, password_hash, full_name, role, phone, class_name, parent_id, student_code, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    user_id = c.fetchone()["id"]
    conn.commit()
    conn.close()
    return user_id


def create_users_batch(users):
    conn = get_db()
    c = conn.cursor()
    created = []
    try:
        for user in users:
            c.execute("SELECT id FROM users WHERE username=? OR email=?", (user["username"], user["email"]))
            if c.fetchone():
                raise ValueError(f"Tên đăng nhập hoặc email đã được sử dụng: {user['username']}")

            parent_id = None
            parent_username = user.get("parent_username", "")
            if parent_username:
                c.execute("SELECT id FROM users WHERE username=? AND role='parent'", (parent_username,))
                parent = c.fetchone()
                if not parent:
                    raise ValueError(f"Không tìm thấy tài khoản phụ huynh: {parent_username}")
                parent_id = parent["id"]

            c.execute(
                "INSERT INTO users "
                "(username, email, password_hash, full_name, role, phone, class_name, parent_id, student_code, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?) RETURNING id",
                (
                    user["username"],
                    user["email"],
                    user["password_hash"],
                    user["full_name"],
                    user["role"],
                    user.get("phone", ""),
                    user.get("class_name", ""),
                    parent_id,
                    user.get("student_code", ""),
                    now_hanoi().strftime("%Y-%m-%d %H:%M:%S"),
                )
            )
            created.append(c.fetchone()["id"])
        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise
    conn.close()
    return created


def get_user_by_username(username):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE username=?", (username,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_email(email):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=?", (email,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_id(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None


def get_student_profile(user_id):
    user = get_user_by_id(user_id)
    if not user:
        return None
    moods = get_mood_logs(user_id=user_id, limit=10)
    quiz = get_quiz_score(user_id)
    return {"user": user, "recent_moods": moods or [], "quiz": quiz}


def get_all_users(role=None):
    conn = get_db()
    c = conn.cursor()
    if role:
        c.execute("SELECT id, username, email, full_name, role, phone, class_name, parent_id, is_active, student_code, created_at FROM users WHERE role=?", (role,))
    else:
        c.execute("SELECT id, username, email, full_name, role, phone, class_name, parent_id, is_active, student_code, created_at FROM users")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_user(user_id, **kwargs):
    conn = get_db()
    c = conn.cursor()
    allowed = ["full_name", "email", "phone", "class_name", "is_active"]
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if updates:
        set_clause = ", ".join(f"{k}=?" for k in updates)
        c.execute(f"UPDATE users SET {set_clause} WHERE id=?", list(updates.values()) + [user_id])
    conn.commit()
    conn.close()


def delete_user(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET parent_id=NULL WHERE parent_id=?", (user_id,))
    c.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()
    conn.close()


def link_parent_to_student(parent_id, student_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT role FROM users WHERE id=?", (parent_id,))
    parent = c.fetchone()
    c.execute("SELECT role, parent_id FROM users WHERE id=?", (student_id,))
    student = c.fetchone()
    if not parent or not student:
        conn.rollback()
        conn.close()
        return "not_found"
    if parent["role"] != "parent" or student["role"] != "student":
        conn.rollback()
        conn.close()
        return "invalid_role"
    if student["parent_id"] is not None:
        conn.rollback()
        conn.close()
        return "already_linked"
    c.execute("UPDATE users SET parent_id=? WHERE id=? AND role='student' AND parent_id IS NULL", (parent_id, student_id))
    if c.rowcount != 1:
        conn.rollback()
        conn.close()
        return "already_linked"
    conn.commit()
    conn.close()
    return "linked"


def unlink_parent_from_student(student_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET parent_id=NULL WHERE id=? AND role='student' AND parent_id IS NOT NULL", (student_id,))
    changed = c.rowcount
    conn.commit()
    conn.close()
    return changed > 0


def update_user_password(user_id, new_hash):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET password_hash=? WHERE id=?", (new_hash, user_id))
    conn.commit()
    conn.close()


# ==================== SESSION ====================
def create_session(session_id, user_id=None, model_used=""):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO sessions (session_id, user_id, model_used, created_at) VALUES (?,?,?,?)",
              (session_id, user_id, model_used, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()


def delete_chat_session(session_id, user_id=None):
    conn = get_db()
    c = conn.cursor()
    if user_id is None:
        c.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
        c.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
    else:
        c.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
        c.execute("DELETE FROM sessions WHERE session_id=? AND user_id=?", (session_id, user_id))
    conn.commit()
    deleted = c.rowcount
    conn.close()
    return deleted

def count_messages(since=None):
    conn = get_db()
    c = conn.cursor()
    if since:
        # dem tin nhan tu ngay `since` tro di (so sanh chuoi YYYY-MM-DD...)
        c.execute("SELECT COUNT(*) AS n FROM messages WHERE created_at >= ?", (since,))
    else:
        c.execute("SELECT COUNT(*) AS n FROM messages")
    n = c.fetchone()["n"]
    conn.close()
    return n

def save_message(session_id, role, content):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO messages (session_id, role, content, created_at) VALUES (?,?,?,?)", (session_id, role, content, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()


def get_user_sessions(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT s.session_id, s.model_used, s.created_at,
        (SELECT content FROM messages m WHERE m.session_id=s.session_id AND m.role='user' ORDER BY m.id ASC LIMIT 1) AS first_msg
        FROM sessions s WHERE s.user_id=? ORDER BY s.created_at DESC""", (user_id,))
    rows = c.fetchall()
    conn.close()
    results = []
    for r in rows:
        d = dict(r)
        d["description"] = (d.pop("first_msg") or "")
        results.append(d)
    return results


def get_session_messages(session_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT role, content, created_at FROM messages WHERE session_id=? ORDER BY created_at", (session_id,))
    rows = c.fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in rows]


# ==================== MOOD ====================
def save_mood_log(user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period=""):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO mood_logs (user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
              (user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()


def get_mood_archive(user_id=None, limit=50):
    conn = get_db()
    c = conn.cursor()
    if user_id:
        c.execute("SELECT * FROM mood_logs_archive WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user_id, limit))
    else:
        c.execute("SELECT * FROM mood_logs_archive ORDER BY created_at DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_mood_log(log_id, user_id):
    conn = get_db()
    c = conn.cursor()
    # Chuyen vao thung rac thay vi xoa vinh vien
    c.execute("SELECT * FROM mood_logs WHERE id=? AND user_id=?", (log_id, user_id))
    row = c.fetchone()
    if row:
        c.execute("INSERT INTO mood_logs_trash (original_id, user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (log_id, user_id, row["mood"], row["mood_emoji"], row["mood_label"], row["note"], row["safety_score"], row["risk_level"], row["period"], row["created_at"]))
        c.execute("DELETE FROM mood_logs WHERE id=? AND user_id=?", (log_id, user_id))
    conn.commit()
    deleted = c.rowcount
    conn.close()
    return deleted


def delete_mood_archive_log(log_id, user_id):
    """Xoa 1 nhat ky trong luu tru - dua vao thung rac"""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM mood_logs_archive WHERE id=? AND user_id=?", (log_id, user_id))
    row = c.fetchone()
    if row:
        c.execute("INSERT INTO mood_logs_trash (original_id, user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (log_id, user_id, row["mood"], row["mood_emoji"], row["mood_label"], row["note"], row["safety_score"], row["risk_level"], row["period"], row["created_at"]))
        c.execute("DELETE FROM mood_logs_archive WHERE id=? AND user_id=?", (log_id, user_id))
    conn.commit()
    deleted = c.rowcount
    conn.close()
    return deleted


def get_mood_trash(user_id):
    """Lay danh sach thung rac"""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM mood_logs_trash WHERE user_id=? ORDER BY deleted_at DESC", (user_id,))
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def restore_mood_trash(trash_id, user_id):
    """Khoi phuc nhat ky tu thung rac"""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM mood_logs_trash WHERE id=? AND user_id=?", (trash_id, user_id))
    row = c.fetchone()
    if not row:
        conn.close()
        return 0
    # Them lai vao bang goc (khoi tao id moi)
    c.execute("INSERT INTO mood_logs (user_id, mood, mood_emoji, mood_label, note, safety_score, risk_level, period, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
              (row["user_id"], row["mood"], row["mood_emoji"], row["mood_label"], row["note"], row["safety_score"], row["risk_level"], row["period"], row["created_at"]))
    c.execute("DELETE FROM mood_logs_trash WHERE id=? AND user_id=?", (trash_id, user_id))
    conn.commit()
    conn.close()
    return 1


def delete_mood_trash_forever(trash_id, user_id):
    """Xoa vinh vien khoi thung rac"""
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM mood_logs_trash WHERE id=? AND user_id=?", (trash_id, user_id))
    conn.commit()
    deleted = c.rowcount
    conn.close()
    return deleted


def empty_mood_trash(user_id):
    """Xoa toan bo thung rac"""
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM mood_logs_trash WHERE user_id=?", (user_id,))
    conn.commit()
    deleted = c.rowcount
    conn.close()
    return deleted


def delete_old_mood_logs(user_id, days=30):
    """Xóa nhật ký tâm trạng cũ hơn N ngày (cả mood_logs và archive)"""
    from datetime import datetime, timedelta
    cutoff = (now_hanoi() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM mood_logs WHERE user_id=? AND created_at < ?", (user_id, cutoff))
    deleted1 = c.rowcount
    try:
        c.execute("DELETE FROM mood_logs_archive WHERE user_id=? AND created_at < ?", (user_id, cutoff))
        deleted1 += c.rowcount
    except Exception:
        pass
    conn.commit()
    conn.close()
    return deleted1





def get_mood_logs(user_id=None, limit=30):
    conn = get_db()
    c = conn.cursor()
    if user_id:
        c.execute("SELECT * FROM mood_logs WHERE user_id=? ORDER BY created_at DESC, id DESC LIMIT ?", (user_id, limit))
    else:
        c.execute("SELECT * FROM mood_logs ORDER BY created_at DESC, id DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_all_mood_logs():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM mood_logs ORDER BY created_at DESC")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ==================== REPORTS ====================
def create_report(user_id, student_name, class_name, report_type, description, location, witnesses, severity):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO reports (user_id, student_name, class_name, report_type, description, location, witnesses, severity, created_at) VALUES (?,?,?,?,?,?,?,?,?) RETURNING id",
              (user_id, student_name, class_name, report_type, description, location, witnesses, severity, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    report_id = c.fetchone()["id"]
    c.execute("INSERT INTO alerts (user_id, title, message, severity, target_role, created_at) VALUES (?,?,?,?,?,?)",
              (user_id, f"Báo cáo mới: {report_type}", f"Một học sinh gửi báo cáo ẩn danh", severity, "teacher", now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()
    return report_id


def delete_report(report_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM reports WHERE id=?", (report_id,))
    conn.commit()
    deleted = c.rowcount
    conn.close()
    return deleted


def get_all_reports():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM reports ORDER BY created_at DESC")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_report(report_id, status=None, notes=None):
    conn = get_db()
    c = conn.cursor()
    now = now_hanoi().strftime("%Y-%m-%d %H:%M:%S")
    if status and notes:
        c.execute("UPDATE reports SET status=?, notes=?, updated_at=? WHERE id=?", (status, notes, now, report_id))
    elif status:
        c.execute("UPDATE reports SET status=?, updated_at=? WHERE id=?", (status, now, report_id))
    elif notes:
        c.execute("UPDATE reports SET notes=?, updated_at=? WHERE id=?", (notes, now, report_id))
    conn.commit()
    conn.close()


def create_staff_report(teacher_id, teacher_name, class_name, title, description, priority):
    conn = get_db()
    c = conn.cursor()
    now = now_hanoi().strftime("%Y-%m-%d %H:%M:%S")
    c.execute(
        "INSERT INTO staff_reports "
        "(teacher_id, teacher_name, class_name, title, description, priority, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?) RETURNING id",
        (teacher_id, teacher_name, class_name, title, description, priority, now, now),
    )
    report_id = c.fetchone()["id"]
    c.execute(
        "INSERT INTO alerts (user_id, title, message, severity, target_role, created_at) VALUES (?,?,?,?,?,?)",
        (
            teacher_id,
            "Báo cáo mới từ giáo viên",
            f"{teacher_name} — lớp {class_name or 'chưa gán'}: {title}",
            "critical" if priority == "urgent" else "info",
            "admin",
            now,
        ),
    )
    conn.commit()
    conn.close()
    return report_id


def get_staff_reports(teacher_id=None, limit=None):
    conn = get_db()
    c = conn.cursor()
    query = "SELECT * FROM staff_reports"
    params = []
    if teacher_id is not None:
        query += " WHERE teacher_id=?"
        params.append(teacher_id)
    query += " ORDER BY created_at DESC, id DESC"
    if limit is not None:
        query += " LIMIT ?"
        params.append(limit)
    c.execute(query, params)
    rows = c.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_staff_report(report_id, status, admin_notes):
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "UPDATE staff_reports SET status=?, admin_notes=?, updated_at=? WHERE id=?",
        (status, admin_notes, now_hanoi().strftime("%Y-%m-%d %H:%M:%S"), report_id),
    )
    changed = c.rowcount
    conn.commit()
    conn.close()
    return changed


# ==================== ALERTS ====================
def create_alert(user_id, title, message, severity, target_role):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO alerts (user_id, title, message, severity, target_role, created_at) VALUES (?,?,?,?,?,?)", (user_id, title, message, severity, target_role, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()


def delete_alert(alert_id, target_role=None):
    conn = get_db()
    c = conn.cursor()
    if target_role:
        c.execute("DELETE FROM alerts WHERE id=? AND target_role=?", (alert_id, target_role))
    else:
        c.execute("DELETE FROM alerts WHERE id=?", (alert_id,))
    conn.commit()
    deleted = c.rowcount
    conn.close()
    return deleted


def get_all_alerts(target_role=None):
    conn = get_db()
    c = conn.cursor()
    if target_role:
        c.execute("SELECT * FROM alerts WHERE target_role=? ORDER BY created_at DESC", (target_role,))
    else:
        c.execute("SELECT * FROM alerts ORDER BY created_at DESC")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_alert(alert_id, notes=None, status=None):
    conn = get_db()
    c = conn.cursor()
    if notes:
        c.execute("UPDATE alerts SET notes=? WHERE id=?", (notes, alert_id))
    if status:
        c.execute("UPDATE alerts SET status=? WHERE id=?", (status, alert_id))
    conn.commit()
    conn.close()


def get_unread_alert_count(target_role):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) as cnt FROM alerts WHERE target_role=? AND status='unread'", (target_role,))
    cnt = c.fetchone()["cnt"]
    conn.close()
    return cnt


def mark_alerts_read(target_role):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE alerts SET status='read' WHERE target_role=?", (target_role,))
    conn.commit()
    conn.close()


# ==================== RISK ====================
def save_risk_assessment(session_id, user_id, risk_level, risk_score, factors, recommendation):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO risk_assessments (session_id, user_id, risk_level, risk_score, factors, recommendation, created_at) VALUES (?,?,?,?,?,?,?)",
              (session_id, user_id, risk_level, risk_score, json.dumps(factors), recommendation, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()


def get_latest_risk_assessment(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT risk_level, risk_score, factors, recommendation, created_at FROM risk_assessments WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (user_id,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None


def get_today_max_risk_score(user_id, date_str):
    """Diem rui ro CAO NHAT ma AI tung canh bao trong ngay (date_str=YYYY-MM-DD gio Ha Noi).

    Khac get_latest: lay MAX trong ngay, khong phai cua lan chat moi nhat."""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT MAX(risk_score) AS mx FROM risk_assessments WHERE user_id=? AND created_at>=? AND created_at<=?",
              (user_id, date_str + " 00:00:00", date_str + " 23:59:59"))
    row = c.fetchone()
    conn.close()
    return row["mx"] if row else None


# ==================== QUIZ ====================
def save_quiz_score(user_id, score, total):
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "INSERT INTO quiz_scores (user_id, score, total, created_at) VALUES (?,?,?,?) "
        "ON CONFLICT (user_id) DO UPDATE SET score=excluded.score, total=excluded.total, created_at=excluded.created_at",
        (user_id, score, total, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    conn.close()


def get_quiz_score(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT score, total FROM quiz_scores WHERE user_id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else {"score": 0, "total": 0}


# ==================== CONFIG ====================
def save_config(key, value):
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "INSERT INTO config (key, value) VALUES (?,?) "
        "ON CONFLICT (key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()
    conn.close()


def get_config(key, default=None):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT value FROM config WHERE key=?", (key,))
    row = c.fetchone()
    conn.close()
    return row["value"] if row else default


def add_student_note(student_id, teacher_id, note):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO student_notes (student_id, teacher_id, note, created_at) VALUES (?,?,?,?)",
    (student_id, teacher_id, note, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()


def get_student_notes(student_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM student_notes WHERE student_id=? ORDER BY created_at DESC", (student_id,))
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_student_note(note_id, student_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM student_notes WHERE id=? AND student_id=?", (note_id, student_id))
    conn.commit()
    conn.close()


# ==================== PARENT MESSAGES ====================
def create_parent_message(student_id, teacher_id, message):
    """Giao vien gui thu ve tinh hinh con cho phu huynh."""
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "INSERT INTO parent_messages (student_id, teacher_id, message, created_at) VALUES (?,?,?,?) RETURNING id",
        (student_id, teacher_id, message, now_hanoi().strftime("%Y-%m-%d %H:%M:%S")),
    )
    msg_id = c.fetchone()["id"]
    conn.commit()
    conn.close()
    return msg_id


def get_parent_messages(parent_id):
    """Danh sach thu da gui den phu huynh (ke ca con chua doc)."""
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT pm.id, pm.student_id, pm.teacher_id, pm.message, pm.is_read, pm.created_at,
                        u.full_name AS student_name, u.class_name, t.full_name AS teacher_name
                 FROM parent_messages pm
                 JOIN users u ON u.id = pm.student_id
                 LEFT JOIN users t ON t.id = pm.teacher_id
                 WHERE u.parent_id = ?
                 ORDER BY pm.created_at DESC, pm.id DESC""", (parent_id,))
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_parent_unread_count(parent_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT COUNT(*) AS cnt FROM parent_messages
                 WHERE is_read = 0 AND student_id IN (SELECT id FROM users WHERE parent_id = ?)""",
              (parent_id,))
    cnt = c.fetchone()["cnt"]
    conn.close()
    return cnt


def mark_parent_message_read(msg_id, parent_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("""UPDATE parent_messages SET is_read = 1
                 WHERE id = ? AND student_id IN (SELECT id FROM users WHERE parent_id = ?)""",
              (msg_id, parent_id))
    changed = c.rowcount
    conn.commit()
    conn.close()
    return changed


def get_teacher_parent_messages(teacher_id):
    """Lich su thu da gui cua giao vien (de xem lai/trong modal)."""
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT pm.id, pm.student_id, pm.message, pm.is_read, pm.created_at,
                        u.full_name AS student_name, u.class_name
                 FROM parent_messages pm
                 JOIN users u ON u.id = pm.student_id
                 WHERE pm.teacher_id = ?
                 ORDER BY pm.created_at DESC, pm.id DESC LIMIT 100""", (teacher_id,))
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]
