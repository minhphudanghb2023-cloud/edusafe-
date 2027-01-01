import os
import json
import profile
import uuid
import re
import csv
import io
import secrets
import requests
from datetime import datetime, date, timezone, timedelta
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, g, send_file
from flask.json.provider import DefaultJSONProvider
from dotenv import load_dotenv

load_dotenv()

if os.getenv("RENDER_SERVICE_ID"):
    missing_env = [name for name in ("DATABASE_URL", "SECRET_KEY", "JWT_SECRET") if not os.getenv(name)]
    if missing_env:
        raise RuntimeError(f"Missing required Render environment variables: {', '.join(missing_env)}")

import database as db
import ai_brain
import backup as backup_module
from auth import (
    hash_password, verify_password, create_access_token,
    decode_token, require_auth, require_role, require_permission,
    ROLES, get_user_permissions
)

# Muc gio Ha Noi (UTC+7)
HANOI_TZ = timezone(timedelta(hours=7))

def now_hanoi():
    """Lay thoi gian hien tai theo gio Ha Noi"""
    return datetime.now(HANOI_TZ)


def as_hanoi_datetime(value):
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=HANOI_TZ)
    return dt.astimezone(HANOI_TZ)


class HanoiJSONProvider(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if isinstance(value, datetime):
            dt = value.replace(tzinfo=HANOI_TZ) if value.tzinfo is None else value.astimezone(HANOI_TZ)
            return dt.isoformat(timespec="seconds")
        if isinstance(value, date):
            return value.isoformat()
        return DefaultJSONProvider.default(value)


db.init_db()

try:
    db.archive_yesterday_moods()
except Exception as e:
    print("archive error:", e)

# Backup khi khoi dong + bat dau auto-backup
if db.USING_POSTGRES:
    print("[Backup] PostgreSQL backups are managed by Neon; local SQLite backups are disabled.")
else:
    try:
        backup_module.backup_database(backup_type="startup")
        backup_module.start_auto_backup()
    except Exception as e:
        print("backup init error:", e)

app = Flask(__name__, static_folder="static", template_folder="templates")
app.json_provider_class = HanoiJSONProvider
app.json = HanoiJSONProvider(app)
app.secret_key = os.getenv("SECRET_KEY", "edusafe-secret")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

# Tat cache trang de moi lan chuyen trang deu tai noi dung moi
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

# Tu dong chuyen nhat ky hom qua vao luu tru (chi chay 1 lan moi ngay,
# ke ca khi server chay xuyen dem khong restart)
_last_archive_date = None

@app.before_request
def auto_archive_daily():
    global _last_archive_date
    try:
        today = now_hanoi().date().isoformat()
        if _last_archive_date != today:
            _last_archive_date = today
            db.archive_yesterday_moods()
    except Exception as e:
        print("auto archive error:", e)

GEMINI_MODEL = "gemini-3.5-flash-lite"

def strip_accents(s):
    """Bo dau tieng Viet de so khop tu khoa (vd 'bị đánh' -> 'bi danh')."""
    import unicodedata
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


VIOLENCE_KEYWORDS = {
    "critical": [r"tu\s*tu", r"tu\s*hai", r"muon\s*chet", r"khong\s*muon\s*song", r"giet\s*minh", r"ket\s*lieu"],
    "high": [r"bi\s*danh\s*dap", r"bi\s*(\w+\s+)*danh", r"bi\s*bat\s*nat", r"de\s*doa\s*giet", r"mang\s*vu\s*khi", r"tran\s*lot"],
    "medium": [r"\bdao\b",r"danh\s*nhau", r"danh\s*nguoi", r"bao\s*luc", r"de\s*doa", r"quay\s*roi", r"tat\s*mat", r"tat\s*vao", r"dam\s*da"],
    "low": [r"bi\s*bat\s*nat", r"treu\s*choc", r"treu", r"choc", r"co\s*lap", r"tay\s*chay", r"ban\s*be\s*ghet", r"so\s*di\s*hoc", r"buon\s*ba", r"noi\s*xau", r"\bdanh\b", r"bi\s*ham\s*doa", r"ham\s*doa"],
}

def detect_violence(text):
    text_lower = strip_accents(text.lower())
    for level in ["critical", "high", "medium", "low"]:
        for pattern in VIOLENCE_KEYWORDS[level]:
            if re.search(pattern, text_lower):
                return True, level
    return False, None


def calculate_risk_score(text):
    score = 0
    factors = []
    text_lower = strip_accents(text.lower())
    is_violence, violence_level = detect_violence(text)
    if is_violence:
        level_scores = {"critical": 100 , "high": 70, "medium": 35, "low": 10}
        score += level_scores.get(violence_level, 10)
        factors.append(f"Bạo lực {violence_level}")
    for pattern, label, pts in [
        (r"can thang|stress|ap luc", "Căng thẳng", 15),
        (r"lo lang|so hai", "Lo âu", 15),
        (r"tuc gian|giet|noi dien", "Tức giận", 12),
        (r"buon|khoc|tuyet vong", "Buồn bã", 12),
        (r"co don|sau trai|khong ai choi|khong ai quan tam|bi bo roi|mot minh", "Cô đơn", 12),
        (r"chan nan|met moi|khong con luc|ngap tran|khong the tho noi", "Kiệt sức", 12),
    ]:
        if re.search(pattern, text_lower):
            score += pts
            factors.append(label)
    if any(w in text_lower for w in ["tu tu", "tu hai", "muon chet"]):
        score = min(score + 50, 100)
        factors.append("Nguy cơ tự hại")
    # To hop: it nhat2 nhom tieu cuc (tu khoa + bao luc) -> muc trung binh30 toi thieu
    if len(factors) >= 2 and score < 30:
        score = 30
        factors.append("Tổ hợp2+ yếu tố")
    risk_level = "critical" if score >= 70 else "high" if score >= 50 else "medium" if score >= 30 else "low"
    return risk_level, min(score, 100), factors


MOOD_SAFETY_ADJUSTMENTS = {"vui": 50, "binhthuong": 30, "tucgian": -100, "loangiang": -35, "buon": -35}


def calculate_mood_entry_safety_score(mood, note_risk_score):
    adjustment = MOOD_SAFETY_ADJUSTMENTS.get(mood, 0)
    return max(0, min(100 + adjustment - note_risk_score, 100))


def calculate_mood_log_safety_score(log):
    _, note_risk_score, _ = calculate_risk_score(log.get("note") or "")
    return calculate_mood_entry_safety_score(log.get("mood"), note_risk_score)


def assess_student_state(user_id, text, text_risk_score, text_factors):
    """Danh gia trang thai tam ly cua hoc sinh: noi dung vua gui + nhat ky gan day.

    Tra ve (state_label, effective_score, effective_factors, source) —
    source = "chat" neu diem tu tin nhan, "diary" neu diem tu nhat ky."""
    logs = db.get_mood_logs(user_id=user_id, limit=3)
    # "gan day" = DUNG LUONG + THOI GIAN:3 nhat ky moi nhat, chi tinh cai trong 7 ngay gan nhat
    # (truoc do lay5 cai bat ke cu hang thang -> nhan hieu "gan day" la sai)
    cutoff = (now_hanoi() - timedelta(days=7)).strftime("%Y-%m-%d")
    logs = [l for l in logs if str(l.get("created_at", ""))[:10] >= cutoff]
    if logs:
        mood_scores = [calculate_mood_log_safety_score(log) for log in logs]
        avg_safety = sum(mood_scores) / len(mood_scores)
        neg = sum(1 for score in mood_scores if score < 70)
        recent_moods = [l.get("mood_label", l.get("mood", "")) for l in logs]
    else:
        avg_safety = 85
        neg = 0
        recent_moods = []
    diary_eff = int(100 - avg_safety)
    eff = max(text_risk_score, diary_eff)
    factors = list(text_factors)
    if recent_moods:
        factors.append(f"Nhật ký gần đây: {', '.join(recent_moods)}")
    if neg >= 3:
        eff = max(eff, 65)
        factors.append(f"{neg} nhật ký gần đây không ổn")
    if neg >= 5:
        eff = max(eff, 80)
        factors.append("Hàng loạt nhật ký không ổn")
    # nguon diem chi phoi: chat hay nhat ky -> de tieu de canh bao noi that
    diary_best = max(diary_eff, 65 if neg >= 3 else 0, 80 if neg >= 5 else 0)
    source = "chat" if text_risk_score > diary_best else "diary"
    eff = min(eff, 100)
    if eff >= 70:
        label = "Nguy hiểm"
    elif eff >= 50:
        label = "Bất ổn"
    elif eff >= 30:
        label = "Cần theo dõi"
    else:
        label = "Ổn định"
    return label, eff, factors, source


def calculate_student_safety_score(logs):
    daily_scores = {}
    negative_counts = {}
    angry_days = set()
    for log in logs:
        try:
            log_day = datetime.fromisoformat(str(log.get("created_at", ""))[:19]).date()
        except ValueError:
            continue
        mood = log.get("mood")
        score = calculate_mood_log_safety_score(log)
        daily_scores.setdefault(log_day, []).append(score)
        if mood in ("buon", "loangiang"):
            negative_counts[log_day] = negative_counts.get(log_day, 0) + 1
        if mood == "tucgian":
            angry_days.add(log_day)

    if not daily_scores:
        return None

    latest_day = max(daily_scores)
    if latest_day in angry_days:
        return 0
    previous_day = latest_day - timedelta(days=1)
    latest_day_score = min(daily_scores[latest_day])
    latest_day_negatives = negative_counts.get(latest_day, 0)
    if latest_day_negatives >= 3 or (
        latest_day_negatives >= 2
        and negative_counts.get(previous_day, 0) >= 2
    ):
        return min(40, latest_day_score)
    if latest_day_negatives >= 2:
        return min(50, latest_day_score)
    return latest_day_score


def call_gemini(history):
    """Goi Gemini (free tier) voi lich su hoi thoai. Tra ve reply hoac None."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    gemini_system = (
        "Bạn là AI Trợ Lý Phòng Chống Bạo Lực Học Đường tên EduSafe AI. "
        "Nhiệm vụ: tư vấn an toàn học đường, lắng nghe học sinh, hướng dẫn kỹ năng đối phó, "
        "kết nối hỗ trợ. Trả lời tiếng Việt, tự nhiên, thân thiện, ngắn gọn, dễ hiểu, "
        "KHÔNG trả lời theo mẫu cứng nhắc. Khi phát hiện nguy cơ tự hại hãy khuyên gọi "
        "Tổng đài 111 ngay. Hotline: 111. "
        "Nhận diện ngữ cảnh: câu về game, phim, truyện, giải trí (giết boss, hạ gục, "
        "chiến đấu...) là giả định, KHÔNG nguy hiểm thật với con người → chấm0-14. "
        "Cuối câu trả lời, dán ĐÚNG MỘT thẻ [RISK_SCORE:NN] với NN là số0-100, bội5: "
        "0-14 an toàn (tán gẫu, học tập, game/màu sắc) ·15-29 hơi lo lắng nhẹ · "
        "30-49 lo lắng ·50-69 bất ổn rõ (buồn kéo dài, mâu thuẫn, bắt nạt) · "
        "70-100 nguy hiểm (tự hại, bạo lực thật, khủng hoảng) — chỉ dán thẻ, không giải thích."
    )
    contents = []
    for m in history:
        role = "user" if m["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_MODEL}:generateContent?key={api_key}")
    payload = {
        "system_instruction": {"parts": [{"text": gemini_system}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.8, "maxOutputTokens": 1024},
    }
    try:
        resp = requests.post(url, json=payload, timeout=60)
        if resp.status_code != 200:
            print("[Gemini] loi:", resp.status_code, resp.text[:200])
            return None
        data = resp.json()
        ans = (data.get("candidates", [{}])[0]
                   .get("content", {}).get("parts", [{}])[0]
                   .get("text", "")).strip()
        return ans or None
    except Exception as e:
        print("[Gemini] exception:", e)
        return None


# ==================== AUTH API ====================
@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.json
    username = data.get("username", "")
    password = data.get("password", "")
    user = db.get_user_by_username(username)
    if not user or not verify_password(password, user["password_hash"]):
        return jsonify({"error": "Sai tài khoản hoặc mật khẩu"}), 401
    if not user["is_active"]:
        return jsonify({"error": "Tài khoản đã bị khóa"}), 403
    access_token = create_access_token(user["id"], user["role"], {"username": user["username"], "full_name": user["full_name"]})
    return jsonify({
        "success": True, "access_token": access_token,
        "user": {"id": user["id"], "username": user["username"], "full_name": user["full_name"], "role": user["role"], "class_name": user["class_name"], "student_code": user.get("student_code", "")},
    })


@app.route("/api/auth/change-password", methods=["POST"])
@require_role("student")
def api_change_student_password():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Vui lòng nhập thông tin đổi mật khẩu"}), 400

    current_password = data.get("current_password")
    new_password = data.get("new_password")
    if not isinstance(current_password, str) or not isinstance(new_password, str):
        return jsonify({"error": "Vui lòng nhập mật khẩu hiện tại và mật khẩu mới"}), 400
    if len(current_password.encode("utf-8")) > 72:
        return jsonify({"error": "Mật khẩu hiện tại không đúng"}), 403
    if len(new_password) < 6:
        return jsonify({"error": "Mật khẩu mới phải có ít nhất 6 ký tự"}), 400
    if len(new_password.encode("utf-8")) > 72:
        return jsonify({"error": "Mật khẩu mới không được dài quá 72 byte"}), 400

    user_id = int(g.current_user["sub"])
    user = db.get_user_by_id(user_id)
    if not user:
        return jsonify({"error": "Không tìm thấy tài khoản"}), 404
    if not verify_password(current_password, user["password_hash"]):
        return jsonify({"error": "Mật khẩu hiện tại không đúng"}), 403
    if verify_password(new_password, user["password_hash"]):
        return jsonify({"error": "Mật khẩu mới phải khác mật khẩu hiện tại"}), 400

    db.update_user_password(user_id, hash_password(new_password))
    return jsonify({"success": True})


@app.route("/api/auth/me", methods=["GET"])
@require_auth
def api_me():
    user = db.get_user_by_id(int(g.current_user["sub"]))
    if not user:
        return jsonify({"error": "User không tồn tại"}), 404
    return jsonify({"id": user["id"], "username": user["username"], "full_name": user["full_name"], "role": user["role"], "email": user["email"], "class_name": user["class_name"], "permissions": get_user_permissions(user["role"])})


# ==================== USER MANAGEMENT ====================
@app.route("/api/admin/users/import/preview", methods=["POST"])
@require_role("admin")
def api_preview_user_import():
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return jsonify({"error": "Vui lòng chọn file CSV"}), 400
    try:
        content = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return jsonify({"error": "File phải được lưu dưới dạng CSV UTF-8"}), 400

    try:
        reader = csv.reader(io.StringIO(content))
        headers = [header.strip().lower() for header in next(reader, [])]
        required_headers = {
            "username", "email", "full_name", "role", "class_name",
            "phone", "student_code", "parent_username",
        }
        if len(headers) != len(set(headers)):
            return jsonify({"error": "File có tên cột bị lặp"}), 400
        missing_headers = required_headers - set(headers)
        if missing_headers:
            return jsonify({"error": "Thiếu cột: " + ", ".join(sorted(missing_headers))}), 400

        rows = []
        errors = []
        for line_number, values in enumerate(reader, start=2):
            if not values or all(not value.strip() for value in values):
                continue
            if len(rows) >= 5000:
                return jsonify({"error": "Tối đa 5000 tài khoản trong một file"}), 400
            if len(values) != len(headers):
                errors.append({"line": line_number, "message": "Số cột không khớp dòng tiêu đề"})
                continue
            row = {header: value.strip() for header, value in zip(headers, values)}
            role = row["role"].lower()
            normalized = {
                "line": line_number,
                "username": row["username"].lower(),
                "email": row["email"].lower(),
                "full_name": row["full_name"],
                "role": role,
                "class_name": row["class_name"].upper(),
                "phone": row["phone"],
                "student_code": row["student_code"],
                "parent_username": row["parent_username"].lower(),
            }
            rows.append(normalized)
    except csv.Error as error:
        return jsonify({"error": "Không đọc được CSV: " + str(error)}), 400

    if not rows:
        return jsonify({"error": "File không có dòng tài khoản nào"}), 400

    existing_users = db.get_all_users()
    existing_usernames = {user["username"].lower(): user["role"] for user in existing_users}
    existing_emails = {user["email"].lower() for user in existing_users}
    uploaded_roles = {row["username"]: row["role"] for row in rows}
    seen_usernames = set()
    seen_emails = set()
    for row in rows:
        line = row["line"]
        if not re.fullmatch(r"[a-z0-9._-]{3,40}", row["username"]):
            errors.append({"line": line, "message": "Username không hợp lệ (3-40 ký tự, chữ thường, số, . _ -)"})
        if len(row["email"]) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", row["email"]):
            errors.append({"line": line, "message": "Email không hợp lệ"})
        if not row["full_name"] or len(row["full_name"]) > 100:
            errors.append({"line": line, "message": "Họ tên bắt buộc và tối đa 100 ký tự"})
        if row["role"] not in ("student", "teacher", "parent"):
            errors.append({"line": line, "message": "Vai trò phải là student, teacher hoặc parent"})
        if row["role"] in ("student", "teacher") and (not row["class_name"] or len(row["class_name"]) > 30):
            errors.append({"line": line, "message": "Học sinh/GVCN cần lớp, tối đa 30 ký tự"})
        if len(row["phone"]) > 30 or len(row["student_code"]) > 50:
            errors.append({"line": line, "message": "Số điện thoại hoặc mã vượt quá độ dài cho phép"})
        if row["parent_username"] and row["role"] != "student":
            errors.append({"line": line, "message": "Chỉ học sinh mới điền parent_username"})
        if row["username"] in seen_usernames or row["username"] in existing_usernames:
            errors.append({"line": line, "message": "Username bị trùng trong file hoặc đã tồn tại"})
        if row["email"] in seen_emails or row["email"] in existing_emails:
            errors.append({"line": line, "message": "Email bị trùng trong file hoặc đã tồn tại"})
        seen_usernames.add(row["username"])
        seen_emails.add(row["email"])

    for row in rows:
        parent_username = row["parent_username"]
        if not parent_username:
            continue
        parent_role = uploaded_roles.get(parent_username, existing_usernames.get(parent_username))
        if parent_role != "parent":
            errors.append({"line": row["line"], "message": "parent_username không trỏ đến tài khoản phụ huynh hợp lệ"})

    if errors:
        return jsonify({"valid": False, "errors": errors[:200], "error_count": len(errors)}), 200

    role_order = {"parent": 0, "teacher": 1, "student": 2}
    rows.sort(key=lambda row: role_order[row["role"]])
    counts = {role: sum(row["role"] == role for row in rows) for role in role_order}
    return jsonify({"valid": True, "rows": rows, "counts": counts, "total": len(rows)})


@app.route("/api/admin/users/import-batch", methods=["POST"])
@require_role("admin")
def api_import_users_batch():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Dữ liệu yêu cầu không hợp lệ"}), 400
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) > 50:
        return jsonify({"error": "Mỗi lần nhập cần từ 1 đến 50 tài khoản"}), 400

    users = []
    credentials = []
    batch_usernames = set()
    batch_emails = set()
    for row in rows:
        if not isinstance(row, dict):
            return jsonify({"error": "Dữ liệu tài khoản không hợp lệ"}), 400
        username = str(row.get("username") or "").strip().lower()
        email = str(row.get("email") or "").strip().lower()
        full_name = str(row.get("full_name") or "").strip()
        role = row.get("role")
        class_name = str(row.get("class_name") or "").strip().upper()
        phone = str(row.get("phone") or "").strip()
        student_code = str(row.get("student_code") or "").strip()
        parent_username = str(row.get("parent_username") or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,40}", username):
            return jsonify({"error": "Username không hợp lệ: " + username}), 400
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return jsonify({"error": "Email không hợp lệ: " + email}), 400
        if not full_name or len(full_name) > 100 or role not in ("student", "teacher", "parent"):
            return jsonify({"error": "Thông tin họ tên hoặc vai trò không hợp lệ"}), 400
        if role in ("student", "teacher") and (not class_name or len(class_name) > 30):
            return jsonify({"error": "Thiếu lớp hoặc tên lớp quá dài: " + username}), 400
        if len(phone) > 30 or len(student_code) > 50:
            return jsonify({"error": "Số điện thoại hoặc mã vượt quá độ dài cho phép: " + username}), 400
        if parent_username and not re.fullmatch(r"[a-z0-9._-]{3,40}", parent_username):
            return jsonify({"error": "Username phụ huynh không hợp lệ: " + username}), 400
        if parent_username and role != "student":
            return jsonify({"error": "Chỉ học sinh mới được liên kết phụ huynh"}), 400
        if username in batch_usernames or email in batch_emails:
            return jsonify({"error": "Username/email bị trùng trong lô nhập"}), 409
        batch_usernames.add(username)
        batch_emails.add(email)

        password = secrets.token_urlsafe(12)
        users.append({
            "username": username,
            "email": email,
            "password_hash": hash_password(password),
            "full_name": full_name,
            "role": role,
            "class_name": class_name,
            "phone": phone,
            "student_code": student_code,
            "parent_username": parent_username,
        })
        credentials.append({
            "username": username,
            "email": email,
            "password": password,
            "role": role,
            "class_name": class_name,
        })

    try:
        db.create_users_batch(users)
    except ValueError as error:
        return jsonify({"error": str(error)}), 409
    except db.IntegrityError:
        return jsonify({"error": "Username hoặc email đã được sử dụng"}), 409
    return jsonify({"success": True, "count": len(users), "credentials": credentials}), 201


@app.route("/api/users", methods=["GET"])
@require_permission("user:read")
def api_get_users():
    role = request.args.get("role")
    return jsonify(db.get_all_users(role))


@app.route("/api/users", methods=["POST"])
@require_permission("user:create")
def api_create_user():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip().lower()
    email = str(data.get("email") or "").strip().lower()
    full_name = str(data.get("full_name") or "").strip()
    password = data.get("password")
    role = data.get("role")
    class_name = str(data.get("class_name") or "").strip().upper()
    phone = str(data.get("phone") or "").strip()
    student_code = str(data.get("student_code") or "").strip()

    if not username or not email or not full_name or not isinstance(password, str) or not password or not role:
        return jsonify({"error": "Vui lòng nhập đầy đủ thông tin bắt buộc"}), 400
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", username):
        return jsonify({"error": "Tên đăng nhập phải dài 3-40 ký tự, chỉ gồm chữ thường, số, dấu chấm, gạch dưới hoặc gạch ngang"}), 400
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({"error": "Email không hợp lệ"}), 400
    if len(password) < 6:
        return jsonify({"error": "Mật khẩu phải có ít nhất 6 ký tự"}), 400
    if role not in ("student", "teacher", "parent"):
        return jsonify({"error": "Vai trò không hợp lệ"}), 400
    if role in ("student", "teacher") and (not class_name or len(class_name) > 30):
        return jsonify({"error": "Vui lòng nhập tên lớp (tối đa 30 ký tự)"}), 400
    if db.get_user_by_username(username):
        return jsonify({"error": "Tên đăng nhập đã tồn tại"}), 409
    if db.get_user_by_email(email):
        return jsonify({"error": "Email đã được sử dụng"}), 409

    try:
        user_id = db.create_user(
            username,
            email,
            hash_password(password),
            full_name,
            role,
            phone,
            class_name,
            student_code=student_code,
        )
    except db.IntegrityError:
        return jsonify({"error": "Tên đăng nhập hoặc email đã được sử dụng"}), 409
    return jsonify({"success": True, "user_id": user_id}), 201


@app.route("/api/users/<int:user_id>", methods=["PUT"])
@require_permission("user:update")
def api_update_user(user_id):
    data = request.json
    db.update_user(user_id, **data)
    return jsonify({"success": True})


@app.route("/api/users/<int:user_id>/password", methods=["PUT"])
@require_permission("user:update")
def api_reset_user_password(user_id):
    data = request.json or {}
    password = (data.get("password") or "").strip()
    if len(password) < 6:
        return jsonify({"error": "Mật khẩu phải có ít nhất 6 ký tự"}), 400
    db.update_user_password(user_id, hash_password(password))
    return jsonify({"success": True})


@app.route("/api/users/<int:user_id>", methods=["DELETE"])
@require_permission("user:delete")
def api_delete_user(user_id):
    db.delete_user(user_id)
    return jsonify({"success": True})


@app.route("/api/admin/parent-links", methods=["POST"])
@require_role("admin")
def api_admin_link_parent():
    data = request.get_json(silent=True) or {}
    parent_id = data.get("parent_id")
    student_id = data.get("student_id")
    if type(parent_id) is not int or type(student_id) is not int:
        return jsonify({"error": "Cần chọn tài khoản phụ huynh và học sinh hợp lệ"}), 400

    result = db.link_parent_to_student(parent_id, student_id)
    if result == "not_found":
        return jsonify({"error": "Không tìm thấy tài khoản phụ huynh hoặc học sinh"}), 404
    if result == "invalid_role":
        return jsonify({"error": "Chỉ có thể liên kết tài khoản phụ huynh với tài khoản học sinh"}), 400
    if result == "already_linked":
        return jsonify({"error": "Học sinh đã được liên kết với một tài khoản phụ huynh. Hãy gỡ liên kết cũ trước."}), 409
    return jsonify({"success": True}), 200


@app.route("/api/admin/parent-links/<int:student_id>", methods=["DELETE"])
@require_role("admin")
def api_admin_unlink_parent(student_id):
    if not db.unlink_parent_from_student(student_id):
        return jsonify({"error": "Học sinh chưa có liên kết phụ huynh"}), 404
    return jsonify({"success": True}), 200


# ==================== CHAT API ====================
@app.route("/api/chat", methods=["POST"])
@require_auth
def api_chat():
    data = request.json
    user_message = data.get("message", "").strip()
    session_id = data.get("session_id", "")
    user_id = int(g.current_user["sub"])

    if not user_message:
        return jsonify({"error": "Tin nhắn không được trống"}), 400

    if not session_id:
        session_id = str(uuid.uuid4())
        db.create_session(session_id, user_id, GEMINI_MODEL)

    db.save_message(session_id, "user", user_message)
    history = db.get_session_messages(session_id)
    ai_mode = os.getenv("AI_MODE", "gemini").strip().lower()
    if ai_mode == "local":
        ai_response = ai_brain.reply(user_message, session_id)
        used_offline = True
    else:
        ai_response = call_gemini(history)
        used_offline = False if ai_response else True
        if not ai_response:
            ai_response = ai_brain.reply(user_message, session_id)
            used_offline = True
    ai_level = None
    ai_score = None
    ms = re.search(r"\[RISK_SCORE:(\d{1,3})\]", ai_response or "")
    if ms:
        ai_score = max(0, min(100, int(ms.group(1))))
        ai_response = re.sub(r"\s*\[RISK_SCORE:[^\]]+\]", "", ai_response).strip()
    m = re.search(r"\[RISK_LEVEL:(critical|high|medium|low)\]", ai_response or "")
    if m:
        ai_level = m.group(1)
        ai_response = re.sub(r"\s*\[RISK_LEVEL:[^\]]+\]", "", ai_response).strip()
    db.save_message(session_id, "assistant", ai_response)

    risk_level, risk_score, factors = calculate_risk_score(user_message)
    if ai_score is not None and ai_score > risk_score:
        risk_score = ai_score
        risk_level = "critical" if ai_score >= 70 else "high" if ai_score >= 50 else "medium" if ai_score >= 30 else "low"
        factors = factors + ["AI chấm " + str(ai_score) + " điểm tình huống"]
    if ai_level:
        order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        if order[ai_level] > order[risk_level]:
            risk_level = ai_level
            risk_score = {"critical": 100, "high": 70, "medium": 35, "low": 10}[ai_level]
            factors = factors + ["AI nhận diện " + ai_level]
    state_label, eff_score, eff_factors, eff_source = assess_student_state(user_id, user_message, risk_score, factors)
    sens = db.get_config("ai_sensitivity", "standard")
    sens_adj = {"very_low": -15, "standard": 0, "high": 15}
    if eff_score >= 15:  # chỉ khuếch đại khi đã có tín hiệu thật — chat thường không bị cộng dồn
        eff_score = max(0, min(100, eff_score + sens_adj.get(sens, 0)))
    state_label = ("Nguy hiểm" if eff_score >= 70 else "Bất ổn" if eff_score >= 50
                   else "Cần theo dõi" if eff_score >= 30 else "Ổn định")
    eff_level = "critical" if eff_score >= 70 else "high" if eff_score >= 50 else "medium" if eff_score >= 30 else "low"
    risk_data = None
    if eff_score >= 30:
        recommendation = "CẦN HÀNH ĐỘNG NGAY" if eff_level == "critical" else "Gặp cố vấn tâm lý" if eff_level == "high" else "Theo dõi thêm"
        db.save_risk_assessment(session_id, user_id, eff_level, eff_score, eff_factors, recommendation)
        risk_data = {"level": eff_level, "score": eff_score, "factors": eff_factors, "recommendation": recommendation}
        user = db.get_user_by_id(user_id)
        alert_title = "CHAT - Cảnh báo từ trò chuyện" if eff_source == "chat" else "NHẬT KÝ - Cảnh báo từ nhật ký tâm trạng"
        db.create_alert(user_id, alert_title, f"Học sinh {user['full_name']} — Tình trạng tâm lý: {state_label}. Điểm rủi ro: {eff_score}. Yếu tố: {', '.join(eff_factors)}", "critical" if eff_score >= 70 else "warning", "teacher")

    return jsonify({"response": ai_response, "session_id": session_id, "risk": risk_data, "offline": used_offline})


@app.route("/api/chat/sessions", methods=["GET"])
@require_auth
def api_chat_sessions():
    user_id = int(g.current_user["sub"])
    sessions = db.get_user_sessions(user_id)
    return jsonify({"sessions": sessions or []})


@app.route("/api/chat/messages/<session_id>", methods=["GET"])
@require_auth
def api_chat_messages(session_id):
    user_id = int(g.current_user["sub"])
    for s in db.get_user_sessions(user_id):
        if s.get("session_id") == session_id:
            return jsonify({"messages": db.get_session_messages(session_id)})
    return jsonify({"error": "Không tìm thấy đoạn chat này"}), 404


@app.route("/api/chat/sessions/<session_id>", methods=["DELETE"])
@require_auth
def api_delete_chat_session(session_id):
    user_id = int(g.current_user["sub"])
    for s in db.get_user_sessions(user_id):
        if s.get("session_id") == session_id:
            db.delete_chat_session(session_id, user_id=user_id)
            return jsonify({"success": True})
    return jsonify({"error": "Không tìm thấy hoặc không có quyền"}), 404


# ==================== GEMINI PROXY API (giu kin API Key o server) ====================
@app.route("/api/gemini", methods=["POST"])
@require_role("admin")
def api_gemini():
    data = request.json or {}
    question = (data.get("message") or "").strip()
    if not question:
        return jsonify({"error": "Tin nhắn không được trống"}), 400

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return jsonify({"error": "Chưa cấu hình GEMINI_API_KEY trong file .env"}), 500

    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_MODEL}:generateContent?key={api_key}")
    payload = {"contents": [{"parts": [{"text": question}]}]}
    try:
        resp = requests.post(url, json=payload, timeout=60)
        if resp.status_code != 200:
            return jsonify({"error": f"Gemini API lỗi: HTTP {resp.status_code}"}), 502
        data = resp.json()
        answer = (data.get("candidates", [{}])[0]
                      .get("content", {}).get("parts", [{}])[0]
                      .get("text", ""))
        if not answer:
            return jsonify({"error": "Gemini không trả lời"}), 502
        return jsonify({"response": answer})
    except requests.exceptions.Timeout:
        return jsonify({"error": "Hết thời gian chờ Gemini"}), 504
    except Exception as e:
        return jsonify({"error": f"Lỗi: {e}"}), 500


# ==================== MOOD API ====================
@app.route("/api/mood", methods=["POST"])
@require_permission("mood:create")
def api_log_mood():
    data = request.json
    user_id = int(g.current_user["sub"])
    mood = data.get("mood", "binhthuong")
    note = data.get("note", "")

    period = (data.get("period") or "sáng").strip().lower()
    # Gioi han 1 lan dang moi buoi (sang/trua/chieu) trong ngay
    now = now_hanoi()
    today = now.date().isoformat()
    recent_logs = db.get_mood_logs(user_id=user_id)
    for m in recent_logs:
        if str(m.get("created_at", ""))[:10] == today and str(m.get("period", "")).strip().lower() == period:
            return jsonify({"error": f"Bạn đã đăng nhật ký buổi {period} hôm rồi! Mỗi buổi chỉ đăng 1 lần. 🌟"}), 429

    mood_map = {"vui": ("😊", "Vui vẻ"), "binhthuong": ("😐", "Bình thường"), "buon": ("😢", "Buồn bã"), "loangiang": ("😰", "Lo lắng"), "tucgian": ("😡", "Tức giận")}
    emoji, label = mood_map.get(mood, ("😐", "Bình thường"))

    risk_level, risk_score, factors = calculate_risk_score(note)
    note_risk_score = risk_score

    # Tinh diem an toan truc tiep theo tam trang (theo yeu cau nguoi dung)
    adj = MOOD_SAFETY_ADJUSTMENTS.get(mood, 0)
    safety_score = calculate_mood_entry_safety_score(mood, risk_score)
    factors = factors + [f"Tâm trạng: {label} ({'+' if adj>=0 else ''}{adj})"]
    risk_level = "critical" if safety_score <= 30 else "high" if safety_score <= 50 else "medium" if safety_score <= 70 else "low"
    risk_score = 100 - safety_score

    current_log = {
        "mood": mood,
        "note": note,
        "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "safety_score": safety_score,
    }
    recent_logs = [current_log] + recent_logs[:9]
    negative_moods = ("buon", "loangiang")
    negative_logs_by_day = {}
    for log in recent_logs:
        try:
            log_day = datetime.fromisoformat(str(log.get("created_at", ""))[:19]).date()
        except ValueError:
            continue
        if log.get("mood") in negative_moods:
            negative_logs_by_day[log_day] = negative_logs_by_day.get(log_day, 0) + 1
    previous_day = now.date() - timedelta(days=1)
    today_negative_count = negative_logs_by_day.get(now.date(), 0)
    two_day_high_pattern = (
        mood in negative_moods
        and today_negative_count == 2
        and negative_logs_by_day.get(previous_day, 0) >= 2
    )
    one_day_high_pattern = mood in negative_moods and today_negative_count >= 3
    one_day_monitoring_pattern = (
        mood in negative_moods
        and today_negative_count == 2
        and negative_logs_by_day.get(previous_day, 0) < 2
    )
    safety_score = calculate_student_safety_score(recent_logs)
    risk_score = 100 - safety_score
    risk_level = "critical" if safety_score <= 30 else "high" if safety_score <= 50 else "medium" if safety_score <= 70 else "low"
    advice = ""
    if safety_score >= 70:
        advice = "Tâm trạng của bạn đang ổn định. Tiếp tục giữ gìn sức khỏe tinh thần nhé! 💚"
    elif safety_score >= 40:
        advice = "Bạn đang có một số lo lắng. Hãy thử trò chuyện với người thân hoặc giáo viên để được hỗ trợ. 💛"
    else:
        advice = "Tâm lý bạn đang không tốt. Hãy gọi tổng đài 111 hoặc gặp giáo viên ngay để được giúp đỡ. ❤️"

    db.save_mood_log(user_id, mood, emoji, label, note, safety_score, risk_level, period=period)

    # Chi can 1 ngay tuc gian: diem ve 0 + canh bao giao vien
    if mood == "tucgian":
        user = db.get_user_by_id(user_id)
        db.create_alert(user_id, "KHẨN CẤP - Tâm trạng Tức giận",
                        f"Học sinh {user['full_name']} có tâm trạng Tức giận. Điểm an toàn = 0.",
                        "critical", "teacher")

    elif note_risk_score >= 50:
        user = db.get_user_by_id(user_id)
        state_label, eff_score, eff_factors, _ = assess_student_state(user_id, note, note_risk_score, factors)
        db.create_alert(
            user_id,
            "NHẬT KÝ - Nội dung nguy cơ cao",
            f"Học sinh {user['full_name']} — Tình trạng tâm lý: {state_label}. "
            f"Điểm an toàn: {safety_score}/100. Yếu tố: {', '.join(eff_factors)}",
            "critical" if max(eff_score, note_risk_score) >= 70 else "warning",
            "teacher",
        )
    elif mood in negative_moods:
        user = db.get_user_by_id(user_id)
        if two_day_high_pattern or one_day_high_pattern:
            alert_title = (
                "BẤT ỔN - Buồn/Lo lặp lại hai ngày"
                if two_day_high_pattern
                else "BẤT ỔN - Buồn/Lo ba lần trong ngày"
            )
            description = (
                "có ít nhất 2 nhật ký Buồn/Lo lắng mỗi ngày trong 2 ngày liên tiếp"
                if two_day_high_pattern
                else "có 3 nhật ký Buồn/Lo lắng trong cùng ngày"
            )
            state_label = "Bất ổn"
            severity = "warning"
        elif one_day_monitoring_pattern:
            alert_title = "THEO DÕI - Buồn/Lo hai lần trong ngày"
            description = "có 2 nhật ký Buồn/Lo lắng trong ngày"
            state_label = "Cần theo dõi"
            severity = "warning"
        else:
            alert_title = "NHẬT KÝ - Buồn/Lo"
            description = "đã ghi nhật ký với tâm trạng Buồn/Lo lắng"
            state_label = "Cần theo dõi"
            severity = "warning"
        db.create_alert(
            user_id,
            alert_title,
            f"Học sinh {user['full_name']} {description}. "
            f"Tình trạng tâm lý: {state_label}. Điểm an toàn: {safety_score}/100. Đề nghị giáo viên hỏi thăm.",
            severity,
            "teacher",
        )

    return jsonify({"success": True, "safety_score": safety_score, "advice": advice, "mood_label": label, "mood_emoji": emoji, "streak": db.get_mood_streak(user_id)})


@app.route("/api/mood/history", methods=["GET"])
@require_auth
def api_mood_history():
    user_id = int(g.current_user["sub"])
    today = now_hanoi().date().isoformat()
    logs = [l for l in db.get_mood_logs(user_id=user_id)
            if str(l.get("created_at", ""))[:10] == today]
    return jsonify({"logs": logs, "streak": db.get_mood_streak(user_id)})


@app.route("/api/risk/latest", methods=["GET"])
@require_auth
def api_latest_risk():
    user_id = int(g.current_user["sub"])
    return jsonify({"risk": db.get_latest_risk_assessment(user_id)})


@app.route("/api/mood/archive", methods=["GET"])
@require_auth
def api_mood_archive():
    user_id = int(g.current_user["sub"])
    today = now_hanoi().date().isoformat()
    old_main = [l for l in db.get_mood_logs(user_id=user_id)
                if str(l.get("created_at", ""))[:10] < today]
    for l in old_main:
        l["src"] = "main"
    arch = db.get_mood_archive(user_id=user_id)
    for l in arch:
        l["src"] = "archive"
    merged = sorted(old_main + arch, key=lambda x: str(x.get("created_at", "")), reverse=True)
    return jsonify({"logs": merged})


@app.route("/api/mood/<int:log_id>", methods=["DELETE"])
@require_auth
def api_delete_mood(log_id):
    user_id = int(g.current_user["sub"])
    deleted = db.delete_mood_log(log_id, user_id)
    if deleted == 0:
        return jsonify({"error": "Không tìm thấy hoặc không có quyền xóa"}), 404
    return jsonify({"success": True})


@app.route("/api/mood/archive/<int:log_id>", methods=["DELETE"])
@require_auth
def api_delete_mood_archive(log_id):
    """Xóa 1 nhật ký trong lưu trữ"""
    user_id = int(g.current_user["sub"])
    deleted = db.delete_mood_archive_log(log_id, user_id)
    if deleted == 0:
        return jsonify({"error": "Không tìm thấy hoặc không có quyền xóa"}), 404
    return jsonify({"success": True})


@app.route("/api/mood/trash", methods=["GET"])
@require_auth
def api_mood_trash():
    """Lấy danh sách thùng rác"""
    user_id = int(g.current_user["sub"])
    return jsonify({"logs": db.get_mood_trash(user_id)})


@app.route("/api/mood/trash/<int:trash_id>/restore", methods=["POST"])
@require_auth
def api_mood_trash_restore(trash_id):
    """Khôi phục từ thùng rác"""
    user_id = int(g.current_user["sub"])
    restored = db.restore_mood_trash(trash_id, user_id)
    if restored == 0:
        return jsonify({"error": "Không tìm thấy"}), 404
    return jsonify({"success": True})


@app.route("/api/mood/trash/<int:trash_id>/forever", methods=["DELETE"])
@require_auth
def api_mood_trash_forever(trash_id):
    """Xóa vĩnh viễn khỏi thùng rác"""
    user_id = int(g.current_user["sub"])
    deleted = db.delete_mood_trash_forever(trash_id, user_id)
    if deleted == 0:
        return jsonify({"error": "Không tìm thấy"}), 404
    return jsonify({"success": True})


@app.route("/api/mood/trash/empty", methods=["DELETE"])
@require_auth
def api_mood_trash_empty():
    """Đổ đầy thùng rác"""
    user_id = int(g.current_user["sub"])
    deleted = db.empty_mood_trash(user_id)
    return jsonify({"success": True, "deleted": deleted})


@app.route("/api/mood/delete-old", methods=["POST"])
@require_auth
def api_delete_old_moods():
    """Xóa nhật ký cũ hơn N ngày"""
    user_id = int(g.current_user["sub"])
    data = request.json or {}
    days = int(data.get("days", 30))
    if days < 1:
        return jsonify({"error": "Số ngày phải >= 1"}), 400
    deleted = db.delete_old_mood_logs(user_id, days)
    return jsonify({"success": True, "deleted": deleted, "days": days})





@app.route("/api/mood/all", methods=["GET"])
@require_permission("mood:read")
def api_mood_all():
    return jsonify({"logs": db.get_all_mood_logs()})


# ==================== REPORT API ====================
def _teacher_scope(user):
    """Giao vien loc du lieu theo LOP: tra ve (lop, set id hoc sinh cua lop).
    Admin / giao vien khong co lop = None (khong loc)."""
    if user.get("role") != "teacher":
        return None
    t = db.get_user_by_id(int(user.get("sub", 0)))
    cls = (t or {}).get("class_name") or ""
    if not cls:
        return None
    return cls, {s["id"] for s in db.get_all_users("student") if s.get("class_name") == cls}


def _report_in_scope(user, report_id):
    """Chi giao vien duoc dot vao bao cao cua LOP MINH (admin: toan bo)."""
    scope = _teacher_scope(user)
    if not scope:
        return True
    cls, _ids = scope
    for r in db.get_all_reports():
        if r.get("id") == report_id:
            return (r.get("class_name") or "") == cls
    return False


def _alert_in_scope(user, alert_id):
    """Chi giao vien duoc dot vao canh bao cua HS LOP MINH (admin: toan bo)."""
    scope = _teacher_scope(user)
    if not scope:
        return True
    _cls, ids = scope
    for a in db.get_all_alerts(target_role=user["role"]):
        if a.get("id") == alert_id:
            return a.get("user_id") in ids
    return False


@app.route("/api/reports", methods=["GET"])
@require_auth
def api_get_reports():
    user = g.current_user
    reports = db.get_all_reports()
    if user.get("role") == "student":
        student_id = int(user["sub"])
        reports = [r for r in reports if int(r.get("user_id", 0)) == student_id]
    else:
        scope = _teacher_scope(user)
        if scope:
            cls, _ids = scope
            reports = [r for r in reports if (r.get("class_name") or "") == cls]
        for r in reports:
            r["student_name"] = "🌑 Ẩn danh"
    return jsonify({"reports": reports})


@app.route("/api/reports/<int:report_id>/contact", methods=["POST"])
@require_permission("report:read")
def api_report_contact(report_id):
    # Phai nhap dung mat khau cua giao vien moi xem duoc
    if not _report_in_scope(g.current_user, report_id):
        return jsonify({"error": "Không tìm thấy"}), 404
    data = request.json or {}
    password = data.get("password", "")
    user = db.get_user_by_id(int(g.current_user["sub"]))
    if not user or not verify_password(password, user.get("password_hash", "")):
        return jsonify({"error": "Mật khẩu không đúng"}), 403
    for r in db.get_all_reports():
        if r.get("id") == report_id and r.get("user_id"):
            u = db.get_user_by_id(r["user_id"])
            if u:
                return jsonify({"full_name": u.get("full_name"), "class_name": u.get("class_name"), "student_code": u.get("student_code") or u.get("username"), "email": u.get("email"), "phone": u.get("phone")})
    return jsonify({"error": "Không tìm thấy"}), 404


@app.route("/api/reports", methods=["POST"])
@require_permission("report:create")
def api_create_report():
    data = request.json
    user_id = int(g.current_user["sub"])
    # Gioi han 1 lan bao cao moi ngay
    today = now_hanoi().date().isoformat()
    for r in db.get_all_reports():
        if r.get("user_id") == user_id and str(r.get("created_at", ""))[:10] == today:
            return jsonify({"error": "Bạn đã gửi báo cáo hôm nay rồi! Hãy quay lại vào ngày mai nhé. 🌟"}), 429
    user = db.get_user_by_id(user_id)
    report_id = db.create_report(user_id, user["full_name"], user["class_name"], data.get("report_type", "other"), data.get("description", ""), data.get("location", ""), data.get("witnesses", ""), data.get("severity", "medium"))
    return jsonify({"id": report_id, "success": True}), 201


@app.route("/api/reports/<int:report_id>", methods=["DELETE"])
@require_permission("report:update")
def api_delete_report(report_id):
    if not _report_in_scope(g.current_user, report_id):
        return jsonify({"error": "Không tìm thấy"}), 404
    deleted = db.delete_report(report_id)
    if deleted == 0:
        return jsonify({"error": "Không tìm thấy"}), 404
    return jsonify({"success": True})


@app.route("/api/reports/<int:report_id>", methods=["PUT"])
@require_permission("report:update")
def api_update_report(report_id):
    if not _report_in_scope(g.current_user, report_id):
        return jsonify({"error": "Không tìm thấy"}), 404
    data = request.json
    db.update_report(report_id, status=data.get("status"), notes=data.get("notes"))
    return jsonify({"success": True})


@app.route("/api/teacher/reports-to-admin", methods=["POST"])
@require_role("teacher")
def api_submit_report_to_admin():
    data = request.get_json(silent=True) or {}
    title = str(data.get("title") or "").strip()
    description = str(data.get("description") or "").strip()
    priority = data.get("priority", "normal")
    if not title or len(title) > 120:
        return jsonify({"error": "Tiêu đề bắt buộc và không quá 120 ký tự"}), 400
    if not description or len(description) > 5000:
        return jsonify({"error": "Nội dung bắt buộc và không quá 5000 ký tự"}), 400
    if priority not in ("normal", "urgent"):
        return jsonify({"error": "Mức độ ưu tiên không hợp lệ"}), 400

    teacher_id = int(g.current_user["sub"])
    teacher = db.get_user_by_id(teacher_id)
    if not teacher or teacher.get("role") != "teacher":
        return jsonify({"error": "Không tìm thấy tài khoản giáo viên"}), 404
    report_id = db.create_staff_report(
        teacher_id,
        teacher.get("full_name", ""),
        teacher.get("class_name", ""),
        title,
        description,
        priority,
    )
    return jsonify({"success": True, "report_id": report_id}), 201


@app.route("/api/teacher/reports-to-admin", methods=["GET"])
@require_role("teacher")
def api_get_teacher_reports_to_admin():
    teacher_id = int(g.current_user["sub"])
    return jsonify({"reports": db.get_staff_reports(teacher_id=teacher_id)})


@app.route("/api/admin/teacher-reports", methods=["GET"])
@require_role("admin")
def api_get_teacher_reports_for_admin():
    return jsonify({"reports": db.get_staff_reports(limit=100)})


@app.route("/api/admin/teacher-reports/<int:report_id>", methods=["PUT"])
@require_role("admin")
def api_update_teacher_report(report_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    admin_notes = str(data.get("admin_notes") or "").strip()
    if status not in ("pending", "in_progress", "resolved"):
        return jsonify({"error": "Trạng thái xử lý không hợp lệ"}), 400
    if len(admin_notes) > 2000:
        return jsonify({"error": "Ghi chú không quá 2000 ký tự"}), 400
    if not db.update_staff_report(report_id, status, admin_notes):
        return jsonify({"error": "Không tìm thấy báo cáo"}), 404
    return jsonify({"success": True}), 200


# ==================== ALERTS API ====================
@app.route("/api/alerts", methods=["GET"])
@require_auth
def api_alerts():
    user = g.current_user
    alerts = db.get_all_alerts(target_role=user["role"])
    # bao cao an danh khong phai canh bao AI -> loai khoi danh sach canh bao cua GV/HS
    alerts = [a for a in alerts if not str(a.get("title", "")).startswith("Báo cáo mới:")]
    scope = _teacher_scope(user)
    if scope:
        _cls, ids = scope
        alerts = [a for a in alerts if a.get("user_id") in ids]
    # them lop cua HS chu so huu canh bao -> tim kiem theo lop (giong trang admin)
    lop_cua = {u.get("id"): (u.get("class_name") or "") for u in db.get_all_users("student")}
    for a in alerts:
        a["class_name"] = lop_cua.get(a.get("user_id"), "")
    return jsonify({"alerts": alerts})


@app.route("/api/alerts/unread-count", methods=["GET"])
@require_auth
def api_alert_unread_count():
    user = g.current_user
    scope = _teacher_scope(user)
    if scope:
        _cls, ids = scope
        alerts = db.get_all_alerts(target_role=user["role"])
        return jsonify({"count": len([a for a in alerts if a.get("user_id") in ids and a.get("status") == "unread"])})
    return jsonify({"count": db.get_unread_alert_count(user["role"])})


@app.route("/api/alerts/read", methods=["POST"])
@require_auth
def api_mark_alerts_read():
    user = g.current_user
    scope = _teacher_scope(user)
    if scope:
        _cls, ids = scope
        for a in db.get_all_alerts(target_role=user["role"]):
            if a.get("user_id") in ids and a.get("status") == "unread":
                db.update_alert(a["id"], status="read")
        return jsonify({"success": True})
    db.mark_alerts_read(user["role"])
    return jsonify({"success": True})


@app.route("/api/alerts/<int:alert_id>", methods=["PUT"])
@require_auth
def api_update_alert(alert_id):
    user = g.current_user
    if not _alert_in_scope(user, alert_id):
        return jsonify({"error": "Không tìm thấy"}), 404
    data = request.json
    db.update_alert(alert_id, notes=data.get("notes"), status=data.get("status"))
    return jsonify({"success": True})


@app.route("/api/alerts/<int:alert_id>", methods=["DELETE"])
@require_auth
def api_delete_alert(alert_id):
    user = g.current_user
    if user["role"] not in ("teacher", "admin"):
        return jsonify({"error": "Không có quyền"}), 403
    if not _alert_in_scope(user, alert_id):
        return jsonify({"error": "Không tìm thấy"}), 404
    deleted = db.delete_alert(alert_id, target_role=user["role"])
    if deleted == 0:
        return jsonify({"error": "Không tìm thấy"}), 404
    return jsonify({"success": True})


@app.route("/api/alerts/<int:alert_id>/intervention", methods=["PUT"])
@require_auth
def api_record_intervention(alert_id):
    """Ghi nhan bien phap ho tro hoc sinh -> luu vao canh bao + dong canh bao."""
    user = g.current_user
    if not _alert_in_scope(user, alert_id):
        return jsonify({"error": "Không tìm thấy"}), 404
    data = request.json or {}
    types = data.get("types") or []
    note = (data.get("note") or "").strip()
    status = data.get("status") or ""
    if status not in ("stable", "watch"):
        return jsonify({"error": "Thiếu trạng thái sau can thiệp"}), 400
    if not isinstance(types, list):
        return jsonify({"error": "Danh sách biện pháp không hợp lệ"}), 400
    conn = db.get_db()
    c = conn.cursor()
    c.execute(
        "UPDATE alerts SET intervention=?, intervention_note=?, intervention_status=?, intervention_at=?, status='read' WHERE id=?",
        (json.dumps(types, ensure_ascii=False), note, status,
         now_hanoi().strftime("%Y-%m-%d %H:%M:%S"), alert_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True})


# ==================== TEACHER API ====================
@app.route("/api/teacher/dashboard", methods=["GET"])
@require_role("teacher", "admin")
def api_teacher_dashboard():
    students = db.get_all_users("student")
    user = g.current_user
    if user.get("role") == "teacher":
        t = db.get_user_by_id(int(user.get("sub", 0)))
        if t and t.get("class_name"):
            students = [s for s in students if s.get("class_name") == t["class_name"]]
    ids = {s["id"] for s in students}
    moods = [m for m in db.get_all_mood_logs() if m.get("user_id") in ids]
    reports = [r for r in db.get_all_reports() if r.get("user_id") in ids]
    alerts = [a for a in db.get_all_alerts(target_role="teacher") if a.get("user_id") in ids]
    # bao cao an danh khong phai canh bao AI -> khong dem vao "Canh bao khap cap" / chuong
    alerts = [a for a in alerts if not str(a.get("title", "")).startswith("Báo cáo mới:")]

    weekly_moods = [0] * 7
    total_week = 0
    now = now_hanoi()
    for m in moods:
        try:
            dt = as_hanoi_datetime(m["created_at"])
            delta = (now.date() - dt.date()).days
            if 0 <= delta < 7:
                total_week += 1
                weekly_moods[6 - delta] += 1  # chi so 0 = cach day 6 ngay, 6 = hom nay
        except (KeyError, TypeError, ValueError) as error:
            print(f"[Dashboard] invalid mood timestamp: {error}")

    report_types = {"physical": 0, "verbal": 0, "cyber": 0, "social": 0}
    for r in reports:
        t = r.get("report_type", "other")
        if t in report_types:
            report_types[t] += 1

    return jsonify({
        "totalStudents": len(students),
        "totalMoods": total_week,
        "pendingReports": len([r for r in reports if r.get("status") == "pending"]),
        "criticalAlerts": len([a for a in alerts if a.get("severity") == "critical" and a.get("status") != "read"]),
        "weeklyMoods": weekly_moods,
        "reportTypes": report_types,
    })


@app.route("/api/students", methods=["GET"])
@require_permission("student:read")
def api_get_students():
    students = db.get_all_users("student")
    user = g.current_user
    if user.get("role") == "teacher":
        t = db.get_user_by_id(int(user.get("sub", 0)))
        if t and t.get("class_name"):
            students = [s for s in students if s.get("class_name") == t["class_name"]]
    today_str = now_hanoi().strftime("%Y-%m-%d")
    # ===== bo N+1: gom4 truy van (truoc do 1 + 3*N truy van, moi truy van mo1 ket noi TLS moi -> hang phut)
    conn = db.get_db()
    c = conn.cursor()
    # 1) 10 nhat ky moi nhat cua moi HS (giong get_mood_logs(..., limit=10))
    c.execute("SELECT * FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY user_id"
              " ORDER BY created_at DESC, id DESC) AS rn FROM mood_logs) t WHERE rn<=10")
    moods = {}
    for r in c.fetchall():
        moods.setdefault(r["user_id"], []).append(dict(r))
    # 2) so ghi chu cua moi HS
    c.execute("SELECT student_id, COUNT(*) AS cnt FROM student_notes GROUP BY student_id")
    notes = {r["student_id"]: r["cnt"] for r in c.fetchall()}
    # 3) diem AI = diem rui ro CAO NHAT ma AI tung canh bao trong hom nay
    c.execute("SELECT user_id, MAX(risk_score) AS mx FROM risk_assessments"
              " WHERE created_at>=? AND created_at<=? GROUP BY user_id",
              (today_str + " 00:00:00", today_str + " 23:59:59"))
    risks = {r["user_id"]: r["mx"] for r in c.fetchall()}
    conn.close()
    for s in students:
        logs = moods.get(s["id"], [])
        # điểm an toàn reset mỗi ngày: chỉ tính khi có nk HÔM NAY
        s["safety_score"] = calculate_student_safety_score(logs) if any(str(l.get("created_at", ""))[:10] == today_str for l in logs) else None
        s["note_count"] = notes.get(s["id"], 0)
        # diem AI = CAO NHAT ma AI tung canh bao trong hom nay (khong phai cua lan chat moi nhat)
        s["risk_score"] = risks.get(s["id"])
    return jsonify(students)


@app.route("/api/students/<int:student_id>/profile", methods=["GET"])
@require_permission("student:read")
def api_student_profile(student_id):
    profile = db.get_student_profile(student_id)
    if not profile:
        return jsonify({"error": "Không tìm thấy"}), 404
    profile["notes"] = db.get_student_notes(student_id)
    return jsonify(profile)


@app.route("/api/students/<int:student_id>/notes", methods=["POST"])
@require_permission("student:note")
def api_add_student_note(student_id):
    data = request.json or {}
    note = (data.get("note") or "").strip()
    if not note:
        return jsonify({"error": "Ghi chú không được trống"}), 400
    db.add_student_note(student_id, int(g.current_user["sub"]), note)
    return jsonify({"success": True}), 201


@app.route("/api/students/<int:student_id>/notes", methods=["GET"])
@require_permission("student:read")
def api_get_student_notes(student_id):
    return jsonify({"notes": db.get_student_notes(student_id)})


@app.route("/api/students/<int:student_id>/notes/<int:note_id>", methods=["DELETE"])
@require_permission("student:note")
def api_delete_student_note(student_id, note_id):
    db.delete_student_note(note_id, student_id)
    return jsonify({"success": True})


# ==================== PARENT MESSAGES (GV -> PH) ====================
@app.route("/api/parent-messages", methods=["POST"])
@require_permission("student:note")
def api_send_parent_message():
    data = request.json or {}
    student_id = data.get("student_id")
    message = (data.get("message") or "").strip()
    if not student_id or not message:
        return jsonify({"error": "Thiếu học sinh hoặc nội dung thư"}), 400
    student = db.get_user_by_id(int(student_id))
    if not student or student.get("role") != "student":
        return jsonify({"error": "Không tìm thấy học sinh"}), 404
    user = g.current_user
    if user.get("role") == "teacher":
        t = db.get_user_by_id(int(user.get("sub", 0)))
        if t and t.get("class_name") and student.get("class_name") != t["class_name"]:
            return jsonify({"error": "Học sinh không thuộc lớp của bạn"}), 403
    if not student.get("parent_id"):
        return jsonify({"error": "Học sinh chưa liên kết phụ huynh"}), 400
    msg_id = db.create_parent_message(student["id"], int(user.get("sub", 0)), message)
    return jsonify({"success": True, "id": msg_id}), 201


@app.route("/api/parent-messages/sent", methods=["GET"])
@require_permission("student:read")
def api_sent_parent_messages():
    user = g.current_user
    return jsonify({"messages": db.get_teacher_parent_messages(int(user.get("sub", 0)))})


@app.route("/api/parent-messages", methods=["GET"])
@require_role("parent")
def api_parent_messages():
    parent_id = int(g.current_user["sub"])
    return jsonify({
        "messages": db.get_parent_messages(parent_id),
        "unread": db.get_parent_unread_count(parent_id),
    })


@app.route("/api/parent-messages/<int:msg_id>/read", methods=["PUT"])
@require_role("parent")
def api_read_parent_message(msg_id):
    parent_id = int(g.current_user["sub"])
    if not db.mark_parent_message_read(msg_id, parent_id):
        return jsonify({"error": "Không tìm thấy"}), 404
    return jsonify({"success": True})


# ==================== PARENT API ====================
@app.route("/api/parent/children", methods=["GET"])
@require_role("parent")
def api_parent_children():
    user_id = int(g.current_user["sub"])
    conn = db.get_db()
    c = conn.cursor()
    c.execute("""SELECT u.id, u.full_name, u.class_name, u.student_code
                 FROM users u WHERE u.parent_id=? AND u.role='student'""", (user_id,))
    children = [dict(row) for row in c.fetchall()]
    conn.close()
    today_str = now_hanoi().strftime("%Y-%m-%d")
    for child in children:
        logs = db.get_mood_logs(user_id=child["id"], limit=10)
        # điểm an toàn reset mỗi ngày: chỉ tính khi có nk HÔM NAY
        child["safety_score"] = calculate_student_safety_score(logs) if any(str(l.get("created_at", ""))[:10] == today_str for l in logs) else None
    return jsonify({"children": children})


# ==================== ADMIN API ====================
@app.route("/api/admin/stats", methods=["GET"])
@require_role("admin")
def api_admin_stats():
    users = db.get_all_users()
    reports = db.get_all_reports()
    alerts = db.get_all_alerts()
    report_types = {
        "physical": "Bạo lực thể chất",
        "verbal": "Bạo lực ngôn ngữ",
        "cyber": "Bạo lực mạng",
        "social": "Tẩy chay / cô lập",
        "other": "Khác",
    }
    for alert in alerts:
        title = alert.get("title", "")
        if not title.startswith("Báo cáo mới:"):
            continue
        report_type = title.split(":", 1)[1].strip()
        alert_day = str(alert.get("created_at", ""))[:10]
        matching_reports = [
            report for report in reports
            if report.get("user_id") == alert.get("user_id")
            and report.get("report_type") == report_type
            and str(report.get("created_at", ""))[:10] == alert_day
        ]
        if matching_reports:
            report = matching_reports[0]
            alert["report_type_label"] = report_types.get(report_type, report_type)
            alert["report_class_name"] = report.get("class_name", "")
            alert["report_description"] = report.get("description", "")
            alert["report_location"] = report.get("location", "")
    # cot "Lop": lay lop cua HS so huu alert (chat/risk...) -> khong con "—"
    lop_cua = {u.get("id"): (u.get("class_name") or "") for u in users}
    for alert in alerts:
        if "report_class_name" not in alert:
            alert["report_class_name"] = lop_cua.get(alert.get("user_id"), "")
    # ===== Loc theo thoi gian: ?date=YYYY-MM-DD (chon tung ngay) hoac ?days=N (khoang nhanh) =====
    try:
        days = max(0, int(request.args.get("days", "0")))
    except Exception:
        days = 0
    date_arg = (request.args.get("date") or "").strip()
    if date_arg:
        # chon tung ngay -> dung 1 ngay do
        cutoff, cutoff_end = date_arg, date_arg
    elif days > 0:
        # khoang nhanh -> tu (hom nay - N + 1) den hom nay
        cutoff = (db.now_hanoi().date() - timedelta(days=days - 1)).isoformat()
        cutoff_end = ""
    else:
        cutoff, cutoff_end = "", ""
    def in_win(item):
        d = str(item.get("created_at", ""))[:10]
        if not cutoff:
            return True
        if cutoff_end:
            return cutoff <= d <= cutoff_end   # dung ngay da chon
        return d >= cutoff                     # tu cutoff den hom nay
    alerts_w = [a for a in alerts if in_win(a)]
    reports_w = [r for r in reports if in_win(r)]
    total = len(reports_w)
    resolved = len([r for r in reports_w if r.get("status") == "resolved"])
    # ===== MỚI: số thật cho trang admin =====
    students = [u for u in users if u.get("role") == "student"]
    teachers = [u for u in users if u.get("role") == "teacher"]
    # Ty le an toan = (tong HS - HS dang co canh bao CHUA DOC) / tong HS *100 (khuyen dung)
    student_ids = {s["id"] for s in students}
    active_ids = {a.get("user_id") for a in alerts_w if a.get("status") != "read" and a.get("user_id") in student_ids}
    safety_rate = round((len(student_ids) - len(active_ids)) / len(student_ids) * 100, 1) if student_ids else 100
    # Ty le xu ly = (bao cao da xu ly + canh bao DA DOC) / (tong bao cao + tong canh bao)
    handled = resolved + len([a for a in alerts_w if a.get("status") == "read"])
    all_items = total + len(alerts_w)
    processing_rate = round(handled / all_items * 100) if all_items else 0
    # 6 tháng gần nhất - dem canh bao theo thang (gio Hanoi)
    now = db.now_hanoi()
    y, m = now.year, now.month
    trend = []
    for _ in range(6):
        key = f"{y:04d}-{m:02d}"
        trend.append({"label": f"Th{m}", "count": len([a for a in alerts if str(a.get("created_at", "")).startswith(key)])})
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    trend.reverse()
    return jsonify({
        "totalUsers": len(users),
        "totalStudents": len(students),
        "totalTeachers": len(teachers),
        "totalMessages": db.count_messages(cutoff or None),
        "totalReports": total,
        "safetyRate": safety_rate,
        "resolvedRate": processing_rate,
        "activeAlerts": len([a for a in alerts_w if a.get("status") != "read"]),
        "studentsWithAlerts": len(active_ids),
        "days": days,
        "cutoff": cutoff,
        "date": date_arg,
        "trend": trend,
        "allAlerts": alerts,
    })


@app.route("/api/admin/config", methods=["GET"])
@require_role("admin")
def api_get_admin_config():
    # doc setting da luu de trang admin mo len la hien setting gan nhat
    return jsonify({"ai_sensitivity": db.get_config("ai_sensitivity", "standard")}), 200


@app.route("/api/admin/config", methods=["POST"])
@require_role("admin")
def api_admin_config():
    data = request.json
    db.save_config("ai_sensitivity", data.get("ai_sensitivity", "standard"))
    return jsonify({"success": True})


# ==================== BACKUP & DATA PROTECTION ====================
@app.route("/api/backup/create", methods=["POST"])
@require_role("admin")
def api_backup_create():
    """Tạo backup thủ công"""
    result = backup_module.backup_database(backup_type="manual")
    return jsonify(result)


@app.route("/api/backup/list", methods=["GET"])
@require_role("admin")
def api_backup_list():
    """Xem danh sách backup"""
    backups = [] if db.USING_POSTGRES else backup_module.get_backup_list()
    return jsonify({
        "backups": backups,
        "config": backup_module.BACKUP_CONFIG,
        "database_backend": "postgresql" if db.USING_POSTGRES else "sqlite",
    })


@app.route("/api/backup/export", methods=["GET"])
@require_role("admin")
def api_backup_export():
    """Export toàn bộ dữ liệu ra file JSON để tải về"""
    user_id = None  # export toàn bộ cho admin (nhánh student: code chết — bị @require_role("admin") chặn nên không bao giờ chạy)
    
    data = backup_module.export_all_data(user_id=user_id)
    
    # Tạo tên file với timestamp
    timestamp = now_hanoi().strftime("%Y%m%d_%H%M")
    filename = f"edusafe_export_{timestamp}.json"
    
    # Tạo file tạm và gửi
    import tempfile
    temp_file = os.path.join(tempfile.gettempdir(), filename)
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    
    return send_file(
        temp_file,
        as_attachment=True,
        download_name=filename,
        mimetype="application/json"
    )


@app.route("/api/backup/restore", methods=["POST"])
@require_role("admin")
def api_backup_restore():
    """Khôi phục dữ liệu từ file JSON"""
    if "file" not in request.files:
        return jsonify({"error": "Không có file"}), 400
    
    file = request.files["file"]
    try:
        data = json.load(file)
        
        if not db.USING_POSTGRES:
            backup_result = backup_module.backup_database(backup_type="pre_restore")
            if not backup_result.get("success"):
                return jsonify({"error": backup_result.get("error", "Không thể backup trước khi khôi phục")}), 503
        
        result = backup_module.import_data(data)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": f"Lỗi đọc file: {e}"}), 400


@app.route("/api/backup/download/<filename>", methods=["GET"])
@require_role("admin")
def api_backup_download(filename):
    """Tải file backup về"""
    filename = os.path.basename(filename)
    # Kiểm tra filename hợp lệ (tránh path traversal)
    if not filename.startswith("edusafe_") or ".." in filename:
        return jsonify({"error": "Invalid filename"}), 400
    
    # Tìm trong local backup
    filepath = os.path.join(backup_module.BACKUP_CONFIG["local_backup_dir"], filename)
    if not os.path.exists(filepath):
        filepath = os.path.join(backup_module.BACKUP_CONFIG["backup_dir"], filename)
    
    if not os.path.exists(filepath):
        return jsonify({"error": "Không tìm thấy backup"}), 404
    
    return send_file(filepath, as_attachment=True, download_name=filename)


@app.route("/api/backup/stats", methods=["GET"])
@require_role("admin")
def api_backup_stats():
    """Thống kê backup và dung lượng"""
    backups = [] if db.USING_POSTGRES else backup_module.get_backup_list()
    
    total_size_local = sum(b["size"] for b in backups if b["location"] == "local")
    total_size_onedrive = sum(b["size"] for b in backups if b["location"] == "onedrive")
    
    db_size = None if db.USING_POSTGRES else 0
    if not db.USING_POSTGRES and os.path.exists(backup_module.BACKUP_CONFIG["db_file"]):
        db_size = os.path.getsize(backup_module.BACKUP_CONFIG["db_file"])
    
    return jsonify({
        "database_backend": "postgresql" if db.USING_POSTGRES else "sqlite",
        "db_size_mb": round(db_size / (1024*1024), 2) if db_size is not None else None,
        "total_backups": len(backups),
        "local_backups": len([b for b in backups if b["location"] == "local"]),
        "onedrive_backups": len([b for b in backups if b["location"] == "onedrive"]),
        "total_size_local_mb": round(total_size_local / (1024*1024), 2),
        "total_size_onedrive_mb": round(total_size_onedrive / (1024*1024), 2),
        "auto_backup_hours": None if db.USING_POSTGRES else backup_module.BACKUP_CONFIG["auto_backup_hours"],
        "max_backups": None if db.USING_POSTGRES else backup_module.BACKUP_CONFIG["max_backups"],
    })


@app.route("/api/quiz/score", methods=["GET"])
@require_auth
def api_quiz_score():
    user_id = int(g.current_user["sub"])
    return jsonify(db.get_quiz_score(user_id))


@app.route("/api/quiz/save", methods=["POST"])
@require_auth
def api_quiz_save():
    data = request.json
    user_id = int(g.current_user["sub"])
    db.save_quiz_score(user_id, data.get("score", 0), data.get("total", 0))
    return jsonify({"success": True})


# ==================== PAGE ROUTES ====================
@app.route("/")
def index():
    return redirect(url_for("login_page"))


@app.route("/login")
def login_page():
    return render_template("login.html")


@app.route("/student")
def student_page():
    return render_template("student.html")


@app.route("/student/chat")
def student_chat_page():
    return render_template("student_chat.html")


@app.route("/student/mood")
def student_mood_page():
    return render_template("student_mood.html")


@app.route("/student/report")
def student_report_page():
    return render_template("student_report.html")


@app.route("/student/simulate")
def student_simulate_page():
    return render_template("student_simulate.html")


@app.route("/student/quiz")
def student_quiz_page():
    return render_template("student_quiz.html")


@app.route("/student/guide")
def student_guide_page():
    return render_template("student_guide.html")


@app.route("/teacher")
def teacher_page():
    return render_template("teacher.html")


@app.route("/teacher/students")
def teacher_students_page():
    return render_template("teacher_students.html")


@app.route("/teacher/reports")
def teacher_reports_page():
    return render_template("teacher_reports.html")


@app.route("/teacher/report-admin")
def teacher_admin_report_page():
    return render_template("teacher_admin_report.html")


@app.route("/teacher/alerts")
def teacher_alerts_page():
    return render_template("teacher_alerts.html")


@app.route("/parent")
def parent_page():
    return render_template("parent.html")


@app.route("/admin")
def admin_page():
    return render_template("admin.html")


if __name__ == "__main__":
    # threaded=True cho phep xu ly nhieu user cung luc (giam lag)
    app.run(debug=False, host="0.0.0.0", port=int(os.environ.get("PORT", 3000)), threaded=True)
