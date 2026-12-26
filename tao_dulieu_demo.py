# -*- coding: utf-8 -*-
"""Tạo dữ liệu DEMO chân thực cho BGK:06/11/2026 -> HÔM NAY, cho TẤT CẢ học sinh.

Chỉ tạo DỮ LIỆU (không đổi code web):
    python tao_dulieu_demo.py        -> tạo (chạy lại = thay data cũ, không nhân bản)
    python tao_dulieu_demo.py xoa    -> xóa hết dữ liệu do file này tạo

Dấu nhận diện (ẩn trong DB, không hiện trên trang):
    nhật ký      -> note nằm trong pool note của file này (kèm khoảng06/11..+120 ngày)
    cảnh báo     -> notes = "SEED"
    chat + điểm  -> session_id bắt đầu bằng "SEED-"

Đặc điểm dữ liệu (giống người dùng thật):
    · Ngày đi học viết nhật ký, CHỦ NHẬT nghỉ ~90%, nghỉ ngẫu nhiên ~25%,25/12 nghỉ ~70%
    ·1-2 entry/ngày, giờ sáng/trưa/tối, cảm xúc nghiêng tích cực (vui35% / bình thường30%)
    · Mỗi HS ~5-7 phiên chat rải rác; hôm nay ~55% HS có chat -> cột ĐIỂM AI có số thật
    · Chat >=30 diem -> co canh bao (lich su = da doc, hom nay = chua doc) -> dung luat app
    · Ca khẩn cấp: HS1 tucgian hom nay (diem an toan0) + HS2 chat khung hoang ->2 canh bao KHAN CAP
"""
import json
import os
import random
import sys
from datetime import date, timedelta

# viet LOG NGAY CA LOI IMPORT (thieu python-dotenv, sai python...) -> khong bao gio bi "im thin thit"
def _ghi_log_dau(text):
    try:
        _p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_log.txt")
        with open(_p, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass

try:
    from dotenv import load_dotenv
    # nap .env TRUOC khi import database -> dung DUNG database voi app.py
    # (neu .env co DATABASE_URL thi app dung Postgres, khong nap thi script ghi nham vao SQLite local)
    load_dotenv()
    import database as db
except Exception:
    import traceback
    _ghi_log_dau("LOI KHI IMPORT (chua chay duoc):\n" + traceback.format_exc())
    raise

BD = date(2026, 11, 6)              #20/11 trừ14 ngày
CLEAN_END = BD + timedelta(days=120)  # cửa sổ dọn data (che mọi lần chạy)
RID = "SEED"                        # notes cảnh báo + tiền tố session/risk

# ---------------------------------------------------------------- pools note
# (text, note_risk) — note_risk đã đối đúng công thức calculate_risk_score
# (từ khóa cảm xúc + detect_violence + luật tổ hợp2 yếu tố ->30)
NOTE_VUI = [
    ("Hôm nay lớp có tiết thể dục, em chạy nhanh nhất lớp.", 0),
    ("Sáng nay được cô khen bài văn, em vui cả ngày.", 0),
    ("Hôm nay em được chọn vào đội tuyển cờ vua của lớp.", 0),
    ("Chiều nay đá bóng với bọn bạn, đội em thắng3-0.", 0),
    ("Tối nay cả nhà cùng đi ăn, em thấy vui.", 0),
    ("Hôm nay có tiết thực hành khoa học, em làm được thí nghiệm mới.", 0),
    ("Lần đầu em lên bảng giải bài toán, cô khen đúng.", 0),
]
NOTE_BINH = [
    ("Hôm nay mọi việc diễn ra bình thường, em làm bài xong đúng giờ.", 0),
    ("Sáng nay đến lớp đúng giờ, học4 tiết rồi về.", 0),
    ("Hôm nay bài tập nhiều nhưng em làm được hết.", 0),
    ("Chiều nay em ở nhà đọc truyện, ngày trôi qua êm đềm.", 0),
    ("Hôm nay ăn cơm ngon, ngủ trưa đủ giấc.", 0),
]
NOTE_LO = [
    ("Em lo lắng vì cuối tuần có bài kiểm tra toán.", 15),
    ("Em lo lắng bài thuyết trình thứ Sáu, em chưa thuộc.", 15),
    ("Hôm nay em thấy hồi hộp vì chờ điểm kiểm tra.", 0),
    ("Sáng nay em thấy bụng dạ không được ổn, lo bị ốm.", 0),
    ("Hôm nay cô gọi bảng, em lo mình chưa nhớ bài.", 0),
]
NOTE_BUON = [
    ("Buổi chiều em thấy buồn vì bị bạn nói xấu.", 30),   # buon12 + noi xau10 -> tổ hợp ->30
    ("Tối qua em ngủ mơ thấy lạ, thức dậy thấy buồn.", 12),
    ("Chiều nay em nằm nghỉ sớm, không muốn nói chuyện.", 0),
    ("Hôm nay nhóm em đổi bạn, chưa ai ngồi cùng.", 0),
    ("Bạn thân chuyển lớp, em thấy tiếc nuối.", 0),
]
NOTE_TUC = [
    ("Hôm nay em thấy bực mình vì bị đổ oan.", 0),
    ("Em tức giận vì bị bạn đẩy ngã trong giờ ra chơi.", 12),
    ("Chiều nay em cãi nhau với bạn, không ai muốn nhịn.", 0),
]
POOLS = {"vui": NOTE_VUI, "binhthuong": NOTE_BINH, "loangiang": NOTE_LO,
         "buon": NOTE_BUON, "tucgian": NOTE_TUC}
META = {"vui": ("😄", "Vui vẻ"), "binhthuong": ("😐", "Bình thường"),
        "loangiang": ("😟", "Lo lắng"), "buon": ("😢", "Buồn bã"),
        "tucgian": ("😠", "Tức giận")}
ADJ = {"vui": 50, "binhthuong": 30, "loangiang": -35, "buon": -35, "tucgian": -100}
ALL_NOTES = sorted({t for pool in POOLS.values() for t, _ in pool})

# ---------------------------------------------------------------- pools chat
CHAT_PAIRS = [
    ("Hôm nay em bị bạn trong lớp trêu chọc, em thấy bực mình muốn nghỉ học.",
     "Cảm ơn em đã dám chia sẻ. Bị trêu chọc khiến em bực mình là hoàn toàn bình thường. "
     "Em có thể kể rõ hơn chuyện gì đã xảy ra không? Nếu cảm thấy không an toàn, em hãy "
     "gặp thầy cô hoặc gọi Tổng đài111 nhé."),
    ("Bài tập hôm nay nhiều quá, em làm tới10h tối chưa xong.",
     "Làm khuya sẽ mệt và khó nhớ bài hơn. Em chia việc ra từng phần, phần nào xong thì "
     "đánh dấu, rồi đi ngủ sớm nhé. Mai mình tiếp tục."),
    ("Hôm nay em cảm thấy bình thường, chỉ là bài tập nhiều quá.",
     "Bài tập nhiều đúng là khiến ta mệt. Em hãy chia việc ra từng phần nhỏ, phần nào "
     "xong thì đánh dấu phần đó. Hôm nay em muốn tâm sự thêm điều gì không?"),
    ("Em vừa ngủ mơ thấy mình bị bỏ lại, thức dậy thấy buồn vô cớ.",
     "Cảm ơn em đã kể cho mình nghe. Buồn vô cớ như vậy là bình thường, nhưng nếu kéo dài "
     "nhiều ngày, em hãy nói với thầy cô hoặc gọi Tổng đài111 để được trò chuyện nhé."),
    ("Tuần sau có thi đấu cờ vua, em lo mình sẽ thua.",
     "Chuẩn bị kỹ rồi mà vẫn lo thì đúng là căng thẳng thật đấy. Em tập30 phút mỗi tối, "
     "giữ giấc ngủ đủ giấc. Tự tin lên, mình tin em làm được!"),
    ("Em thấy stress vì nhiều việc dồn cùng lúc.",
     "Em thử viết hết việc ra một tờ giấy, việc gấp làm trước, rồi nghỉ10 phút giữa "
     "các việc nhé. Nếu căng thẳng kéo dài, em hãy nói với thầy cô nhé."),
    ("Nhà em hôm nay bố mẹ cãi nhau, em thấy sợ.",
     "Nghe bố mẹ cãi nhau đúng là rất khó chịu. Em tìm chỗ yên tĩnh, hít thở chậm lại. "
     "Nếu cảm thấy không an toàn, em có thể gọi Tổng đài111 hoặc kể với thầy cô nhé."),
]
CRISIS_PAIRS = [
    ("Em thấy chán lắm, chẳng muốn làm gì cả.",
     "Cảm ơn em đã tin tưởng nói ra điều này. Em không hề đơn độc — hãy gọi ngay Tổng đài "
     "111 (miễn phí,24/7) hoặc gặp thầy cô chủ nhiệm ngay hôm nay nhé. Mình sẽ luôn ở đây "
     "lắng nghe em."),
    ("Bạn ấy đe dọa đánh em sau giờ tan học, em rất sợ.",
     "Sợ như vậy là hoàn toàn hợp lý. Em hãy đi cùng bạn bè ra về, báo ngay thầy cô hoặc "
     "gọi Tổng đài111 nếu cần. Mình sẽ giúp em báo lại giáo viên nhé."),
]


def tinh_safety(mood, note_risk):
    """Đúng công thức calculate_mood_entry_safety_score của app."""
    return max(0, min(100 + ADJ[mood] - note_risk, 100))


def label_diem(score):
    return "Nguy hiểm" if score >= 70 else "Bất ổn" if score >= 50 else "Cần theo dõi"


def level_risk(score):
    return "critical" if score >= 70 else "high" if score >= 50 else "medium" if score >= 30 else "low"


def tg(d, gio, phut):
    return "%s %02d:%02d:00" % (d.isoformat(), gio, phut)


# ---------------------------------------------------------------- helpers chen
def them_mood(c, uid, d, gio, phut, mood, note, note_risk):
    emoji, label = META[mood]
    safety = tinh_safety(mood, note_risk)
    rl = "high" if safety < 40 else "medium" if safety < 70 else "low"
    # period giong app (sáng/trưa/chiều) -> khong hien badge rong + luat "1 buoi1 lan" chay dung
    period = "sáng" if gio <= 10 else "trưa" if gio <= 13 else "chiều"
    c.execute(
        "INSERT INTO mood_logs (user_id, created_at, mood, mood_emoji, mood_label, note, safety_score, risk_level, period)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (uid, tg(d, gio, phut), mood, emoji, label, note, safety, rl, period))
    return safety


def them_risk(c, uid, d, gio, phut, score, factors, tag="RISK"):
    c.execute(
        "INSERT INTO risk_assessments (session_id, user_id, risk_level, risk_score, factors, recommendation, created_at)"
        " VALUES (?,?,?,?,?,?,?)",
        ("%s-%s-%d" % (RID, tag, uid), uid, level_risk(score), score,
         json.dumps(factors, ensure_ascii=False),
         "CẦN HÀNH ĐỘNG NGAY" if score >= 70 else "Gặp cố vấn tâm lý" if score >= 50 else "Theo dõi thêm",
         tg(d, gio, phut)))


def them_alert(c, uid, d, gio, phut, title, severity, message, status="read"):
    # read = lich su da xu ly (the mo), unread = hom nay chua doc (den do dashboard)
    c.execute(
        "INSERT INTO alerts (user_id, title, message, severity, target_role, status, notes, created_at)"
        " VALUES (?,?,?,?, 'teacher', ?, ?, ?)",
        (uid, title, message, severity, status, RID, tg(d, gio, phut)))


def them_chat(c, uid, d, gio, phut, pair):
    """pair = (tin nhan cua HS, phan hoi AI) lay tu CHAT_PAIRS/CRISIS_PAIRS."""
    sid = "SEED-%d-%s" % (uid, d.strftime("%Y%m%d"))
    c.execute("INSERT INTO sessions (session_id, user_id, model_used, created_at) VALUES (?,?,?,?)",
              (sid, uid, "gemini-3.5-flash-lite", tg(d, gio, phut)))
    # role dung nhu app: "user" va "assistant" (frontend hien dung role==='user')
    for k, (role, content) in enumerate([("user", pair[0]), ("assistant", pair[1])]):
        c.execute("INSERT INTO messages (session_id, role, content, created_at) VALUES (?,?,?,?)",
                  (sid, role, content, tg(d, gio, min(phut + k * 2, 59))))


def dọn(c):
    """Xóa data do file này (và script cũ) từng tạo — an toàn tuyệt đối nhờ pool note.
    DUNG substr thay vi LIKE: Postgres (psycopg) hoi loi voi dau % trong SQL."""
    c.execute("DELETE FROM messages WHERE substr(session_id,1,5) = 'SEED-'")
    c.execute("DELETE FROM sessions WHERE substr(session_id,1,5) = 'SEED-'")
    c.execute("DELETE FROM risk_assessments WHERE substr(session_id,1,5) = 'SEED-'")
    c.execute("DELETE FROM alerts WHERE notes = ?", (RID,))
    q = ("DELETE FROM mood_logs WHERE created_at >= ? AND created_at <= ? AND note IN (%s)"
         % ",".join("?" * len(ALL_NOTES)))
    c.execute(q, [BD.isoformat(), CLEAN_END.isoformat()] + list(ALL_NOTES))
    # dữ liệu của file seed cũ (nếu từng chạy)
    c.execute("DELETE FROM mood_logs WHERE substr(note,1,6) = '[TEST]'")
    c.execute("DELETE FROM risk_assessments WHERE session_id = 'TEST-SEED'")
    c.execute("DELETE FROM alerts WHERE notes = 'TEST-SEED'")
    c.execute("DELETE FROM messages WHERE substr(session_id,1,9) = 'TEST-CHAT'")
    c.execute("DELETE FROM sessions WHERE substr(session_id,1,9) = 'TEST-CHAT'")


def xoa():
    conn = db.get_db()
    c = conn.cursor()
    dọn(c)
    conn.commit()
    conn.close()
    print("Đã xóa toàn bộ dữ liệu DEMO (nhật ký, chat, điểm, cảnh báo).")


# ---------------------------------------------------------------- sinh data
HOM_NGHI_CHU_NHAT = 0.9
NGAY_GIANG_SINH = date(2026, 12, 25)
#HS bịa lịch sử khẩn cấp HÔM NAY: i0 = tức giận (điểm an toàn0), i1 = chat khủng hoảng
FORCE_TODAY = {
    0: [("tucgian", 19, 10)],
    1: [("vui", 8, 5), ("loangiang", 12, 15)],
    2: [("vui", 8, 10)],
    3: [("binhthuong", 12, 10)],
}
LOI_KHAN_CAP = ("KHẨN CẤP - Tâm trạng Tức giận",
                "Học sinh %s có tâm trạng Tức giận. Điểm an toàn = 0.")


def tao():
    # in TRUOC de biet dang ghi vao DB nao (neu loi van thay dong nay)
    print("DB dang dung: %s" % ("Postgres (dia chi trong .env)" if db.USING_POSTGRES
                                else "SQLite " + str(db.DB_PATH)))
    db.init_db()
    KT = db.now_hanoi().date()      # luôn "đến hôm nay"
    students = sorted(db.get_all_users("student"), key=lambda u: u["id"])
    if not students:
        print("Chưa có học sinh nào trong CSDL.")
        return

    conn = db.get_db()
    c = conn.cursor()
    dọn(c)

    tong_mood = tong_chat = tong_risk = tong_alert =0

    for i, s in enumerate(students):
        uid, ten = s["id"], s["full_name"]
        rng = random.Random(uid * 7919 + KT.toordinal())
        ngay_co_nhat_ky = []          # các ngày có hoạt động (đặt cảnh báo lên đó)
        neg_theo_ngay = {}            # ngày -> số entry buồn/lo
        tuc_theo_ngay = []            # (ngày, giờ, phút) các entry tức giận

        d = BD
        while d <= KT:
            # ---- quyết định nghỉ ----
            nghi = False
            if d.weekday() == 6 and rng.random() < HOM_NGHI_CHU_NHAT:
                nghi = True
            elif d == NGAY_GIANG_SINH and rng.random() < 0.7:
                nghi = True
            elif rng.random() < 0.25:
                nghi = True

            if i in FORCE_TODAY and d == KT:
                nghi = False        # các HS khẩn cấp luôn có dữ liệu hôm nay

            if not nghi:
                if i in FORCE_TODAY and d == KT:
                    picks = FORCE_TODAY[i]
                    for mood, gio, phut in picks:
                        note, nrisk = rng.choice(POOLS[mood])
                        them_mood(c, uid, d, gio, phut, mood, note, nrisk)
                        tong_mood += 1
                        if mood in ("buon", "loangiang"):
                            neg_theo_ngay[d] = neg_theo_ngay.get(d, 0) + 1
                        if mood == "tucgian":
                            tuc_theo_ngay.append((d, gio, phut))
                else:
                    mood = rng.choices(
                        ["vui", "binhthuong", "loangiang", "buon", "tucgian"],
                        weights=[35, 30, 15, 12, 8])[0]
                    note, nrisk = rng.choice(POOLS[mood])
                    gio_e, phut_e = rng.choice([7, 8, 12, 19, 20]), rng.randrange(0, 60)
                    them_mood(c, uid, d, gio_e, phut_e, mood, note, nrisk)
                    tong_mood += 1
                    if mood in ("buon", "loangiang"):
                        neg_theo_ngay[d] = neg_theo_ngay.get(d, 0) + 1
                    if mood == "tucgian":
                        tuc_theo_ngay.append((d, gio_e, phut_e))
                    #15% ngày có thêm1 entry buổi tối
                    if rng.random() < 0.15:
                        mood2 = rng.choices(["vui", "binhthuong", "loangiang", "buon"],
                                            weights=[40, 35, 15, 10])[0]
                        note2, nrisk2 = rng.choice(POOLS[mood2])
                        them_mood(c, uid, d, rng.choice([19, 20]), rng.randrange(0, 60),
                                  mood2, note2, nrisk2)
                        tong_mood += 1
                        if mood2 in ("buon", "loangiang"):
                            neg_theo_ngay[d] = neg_theo_ngay.get(d, 0) + 1
                ngay_co_nhat_ky.append(d)
            d += timedelta(days=1)

        # ---- CHAT: rải rác trên các ngày có hoạt động ----
        for nd in ngay_co_nhat_ky:
            if nd == KT:
                continue            # hôm nay xử lý riêng ở dưới
            if rng.random() > 0.16:
                continue            # ~16% ngày hoạt động có chat
            crisis = rng.random() < 0.05
            pairs = rng.choice(CRISIS_PAIRS if crisis else CHAT_PAIRS)
            gio, phut = rng.choice([7, 12, 19, 20]), rng.randrange(0, 60)
            them_chat(c, uid, nd, gio, phut, pairs)
            tong_chat += 1
            score = (rng.choice([75, 80, 85]) if crisis
                     else rng.choices([15, 25, 35, 45, 55, 65], [18, 22, 20, 15, 15, 10])[0])
            if score >= 30:
                factors = (["Nguy cơ tự hại", "AI chấm %d điểm tình huống" % score] if crisis
                           else rng.choice([["Căng thẳng"], ["Lo âu"], ["Nhật ký gần đây"],
                                           ["Căng thẳng", "Tổ hợp2+ yếu tố"], ["Buồn bã"]]))
                them_risk(c, uid, nd, gio, min(phut + 1, 59), score, factors, "HIST")
                them_alert(c, uid, nd, gio, min(phut + 2, 59),
                           "CHAT - Cảnh báo từ trò chuyện",
                           "critical" if score >= 70 else "warning",
                           "Học sinh %s — Tình trạng tâm lý: %s. Điểm rủi ro:%d. Yếu tố: %s"
                           % (ten, label_diem(score), score, ", ".join(factors)))
                tong_risk += 1
                tong_alert += 1

        # ---- CHAT HÔM NAY (~55% HS) + cảnh báo CHƯA ĐỌC ----
        if i not in (0, 1) and rng.random() < 0.55:
            pairs = rng.choice(CHAT_PAIRS)
            gio, phut = rng.choice([8, 12, 19]), rng.randrange(0, 60)
            them_chat(c, uid, KT, gio, phut, pairs)
            tong_chat += 1
            score = rng.choice([35, 40, 45, 50, 55])
            factors = rng.choice([["Căng thẳng"], ["Lo âu"], ["Nhật ký gần đây"],
                                  ["Căng thẳng", "Tổ hợp2+ yếu tố"]])
            them_risk(c, uid, KT, gio, min(phut + 1, 59), score, factors, "TODAY")
            them_alert(c, uid, KT, gio, min(phut + 2, 59),
                       "CHAT - Cảnh báo từ trò chuyện", "warning",
                       "Học sinh %s — Tình trạng tâm lý: %s. Điểm rủi ro:%d. Yếu tố: %s"
                       % (ten, label_diem(score), score, ", ".join(factors)),
                       status="unread")
            tong_risk += 1
            tong_alert += 1

        # ---- CẢNH BÁO THEO NHẬT KÝ (lịch sử, đã đọc) ----
        for nd in sorted(neg_theo_ngay):
            if nd == KT or neg_theo_ngay[nd] < 2:
                continue
            bat_on = neg_theo_ngay.get(nd - timedelta(days=1), 0) >=2
            them_alert(c, uid, nd, 20, 30,
                       "BẤT ỔN - Buồn/Lo lặp lại hai ngày" if bat_on
                       else "THEO DÕI - Buồn/Lo hai lần trong ngày",
                       "warning",
                       "Học sinh %s %s." % (ten,
                       "có ít nhất2 nhật ký Buồn/Lo lắng mỗi ngày trong2 ngày liên tiếp" if bat_on
                       else "có2 nhật ký Buồn/Lo lắng trong ngày"))
            tong_alert += 1
        for (nd, gio, phut) in tuc_theo_ngay:
            if nd == KT:
                continue            # hôm nay xử lý riêng ở dưới
            title, msg_tpl = LOI_KHAN_CAP
            them_alert(c, uid, nd, gio, min(phut + 1, 59), title, "critical", msg_tpl % ten)
            tong_alert += 1

        # ---- HAI CA KHẨN CẤP HÔM NAY (lắp đèn đỏ cho dashboard) ----
        if i == 0:
            # tức giận19:10 đã chèn trong FORCE_TODAY -> điểm an toàn0 + cảnh báo khẩn cấp
            gio, phut =19, 10
            them_chat(c, uid, KT, 19, 15, rng.choice(CRISIS_PAIRS))
            them_risk(c, uid, KT, 19, 16, 85,
                      ["Nguy cơ tự hại", "AI chấm85 điểm tìnhhuống"], "TODAY")
            title, msg_tpl = LOI_KHAN_CAP
            them_alert(c, uid, KT, gio, min(phut + 1, 59), title, "critical",
                      msg_tpl % ten, status="unread")
            tong_chat += 1
            tong_risk += 1
            tong_alert += 1
        elif i == 1:
            them_chat(c, uid, KT, 12, 20, rng.choice(CRISIS_PAIRS))
            them_risk(c, uid, KT, 12, 21, 80,
                      ["Bạo lực high", "AI chấm80 điểm tình huống"], "TODAY")
            them_alert(c, uid, KT, 12, 22, "CHAT - Cảnh báo từ trò chuyện", "critical",
                       "Học sinh %s — Tình trạng tâm lý: Nguy hiểm. Điểm rủi ro:80. "
                       "Yếu tố: Bạo lực high, AI chấm80 điểm tình huống" % ten,
                       status="unread")
            tong_chat += 1
            tong_risk += 1
            tong_alert += 1

    conn.commit()
    conn.close()

    print("")
    print("TAO XONG cho %d học sinh (06/11/%d -> %s):" % (len(students), BD.year, KT.isoformat()))
    print(" · %d nhật ký · %d phiên chat · %d điểm rủi ro · %d cảnh báo" %
          (tong_mood, tong_chat, tong_risk, tong_alert))
    print(" · Hôm nay: HS1 tức giận (điểm an toàn0) + HS2 chat khủng hoảng80"
          " ->2 cảnh báo KHẨN CẤP, đèn đỏ dashboard")
    print(" · ~55% HS có chat hôm nay -> cột ĐIỂM AI (HÔM NAY) có số thật")
    print(" · Lịch sử = cảnh báo ĐÃ ĐỌC (mờ), hôm nay = CHƯA ĐỌC")
    print("")
    print("LƯU Ý: restart python app.py TRƯỚC khi xem (bật luật nhật ký lưu vĩnh viễn)")
    print("KIỂM TRA: F5 Quản lý HS · F5 Cảnh báo AI · F5 Dashboard · trang Chat HS")


if __name__ == "__main__":
    import traceback
    # log tu ghi ra ben canh file nay -> AI doc duoc, khong can gui loi bang tay
    _log = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_log.txt")
    _lenh = sys.argv[1] if len(sys.argv) > 1 else "tao"
    try:
        with open(_log, "w", encoding="utf-8") as f:
            f.write("LENH: %s\nDB: %s\nBAT DAU: %s\n" % (
                _lenh,
                "Postgres (.env)" if db.USING_POSTGRES else "SQLite " + str(db.DB_PATH),
                __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        if _lenh == "xoa":
            xoa()
        else:
            tao()
        with open(_log, "a", encoding="utf-8") as f:
            f.write("KET QUA: THANH CONG\n")
    except Exception:
        with open(_log, "a", encoding="utf-8") as f:
            f.write("\nLOI:\n" + traceback.format_exc())
        raise
