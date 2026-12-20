# 📚 GIÁO ÁN VÒNG TỈNH — EduSafe AI
### Hoàn thành vòng trường (thi12/12/2026 ✓) · Vòng tiếp: **15/1/2027** (33 ngày)

**Mục tiêu vòng tỉnh:** code chỉ dòng nào nói được dòng đó · trình bày trôi30s/câu · demo wed mượt · trả lời theo **3 LỚP: TRẢ LỜI → BẰNG CHỨNG CODE → HẠN CHẾ/HƯỚNG PHÁT TRIỂN**.
**KHÔNG BỊA:** số thật =11/11 không oan ·3/9 bắt (trước sửa regex) ·200 khảo sát · tuyệt đối không nói "17/20".

---

## 🗓️ LỊCH4 TUẦN (bảng chính)

| Tuần | Ngày | Nội dung chính | Kiểm tra |
|---|---|---|---|
| **T1** | 13-19/12 | XONG NỀN: B2 nợ · B3 điểm · B4 ai_brain · B5 chat · B6 API · template kỹ | **MOCK #3** (19/12) |
| **T2** | 20-26/12 |35 câu trọn A→B→C · luyện NÓI luồng · template skim · PHỤ5 | nói2 câu/ngày |
| **T3** | 27/12-2/1 | MO #4 như thật · tra dòng ngẫu nhiên · ôn chỗ yếu · xen HSG toán/hóa | MOCK #4 (2/1) |
| **T4** | 3-11/1 | MOCK #5 quay video · chuẩn bị demo case · ôn nhẹ12-14/1 (ngủ sớm) | **MOCK #5** (11/1) |
| 🎯 | **15/1/2027** | **THI** — sáng đọc35 câu, mở code nhìn quen, thôi | — |

**Xen kẽ cả4 tuần:** HSG toán · hóa · cờ vua (1-2h/tuần — code vẫn CHÍNH).

---

## 📖 NỘI DUNG TỪNG BƯỚC (giữ nguyên checkpoint đã verify — chỉ đổi lịch)

### ✅ B1 — backup.py (XONG)
```
:15 HANOI_TZ · :22-29 config (4h, max=0 vĩnh viên) 
:47-51 ⭐ POSTGRES GUARD → "dùng Neon" (=nửa A8) 
:158 log · :170 export4 bảng · :228 import ON CONFLICT 
:330 auto thread4h · :353 trước khi update 
```

### ⏳ B2 — database.py + auth.py + login.html (CÒN NỢ —13/12)
```
database.py: :17 cờ · :18-19 RuntimeError chặn Render · 
 :23+ dịch ?→%s · :146 get_db (dict_row) · :940 ON CONFLICT seed · 
 test_database_compat10 dòng đầu 
auth.py: hash/verify bcrypt · access24h + refresh7 ngày(cấp sẵn) · 
 decode → None · require_role2 bước (401/403) · ROLES4 vai trò 
login.html: KHÔNG đăng ký ("tài khoản nhà trường cấp") · 
 doLogin POST /api/auth/login · token→localStorage · 
 redirect theo role4 nhánh · localStorage.clear() đầu script 
```
**Nợ:**3 câu login +2 câu database (get_db trả gì? seed trùng → sao?)

### ⏳ B3 — app.py PHẦN ĐIỂM :122-179 (14/12) 🔥 NHIỀU HỎI NHẤT
```
:122-144 calculate_risk_score: 
 bạo lực critical100/high70/medium35/low10 · 
 từ khóa15/15/12/12 · tự hại+30 (trần100) · 
 factors = GIẢI THÍCH · ngưỡng70/50/30 → critical→low 
:147-179 assess_student_state: 
 E = max(R,100−TB5nk, mặc định85) · ≥3nk<70→E≥65 · ≥5→E≥80 
 weights nk: Vui+50/Bình thường+30/Buồn−50/Lo−75/Tức−100 
 luật0: Tức giận1 lần · ≥2 Buồn/Lo trong4 
 ngưỡng E:30 lưu ·50 báo ·70 khẩn 
⚠️2 BẢNG ĐIỂM KHÁC NHAU: chat(15/12) vs nk(50/30/−50/−75/−100) — TRỘN = CHẾT 
```
**CA TAY còn nợ:** R=0 ·3nk<70 → E=?

### ⏳ B4 — ai_brain.py (15/12)
```
:143/:170 "chay" ngắn (2 tầng tách) · :273 _FOLLOWUP≤10 từ · 
 :297-300 suicide×3 →99 luôn thắng · :315-320 FALLBACKS3 câu xoay · 
22 chủ đề · expert system (A12)
```

### ⏳ B5 — app.py CHAT :477-546 (16/12) + student_chat + student_quiz 🔴
```
keyword chấm trước → Gemini [RISK_SCORE] :661-669 (max, tag lột) → 
 độ nhạy :682-685 (3 nấc dict, chỉ cộng khi≥15: Ít−15/Tiêu chuẩn0/Nhạy+15) → 
 ≥30 lưu · ≥50 báo ·70 khẩn 
student_quiz 🔴: KHÔNG gọi POST /api/quiz/score (endpoint~:1140 CÓ) 
 → "chưa lưu, là việc tiếp"
```

### ⏳ B6 — app.py API (17/12) + parent + admin + teacher_students
```
:642-658 /api/admin/parent-links (admin only, guard đã liên kết) 
:1200-1211 /api/parent/children — parent_id từ TOKEN (A9!) 
:1342/:1429 database_backend → wed hiện "postgresql" 
:1326-14316 route backup admin (UI chưa gọi = "API có sẵn, mở rộng") 
 KHÔNG có register endpoint 
parent.html: badge70/40 · hasData → "Chưa có nhật ký" xám · TB loại null 
teacher_students viewProfile: nk60ký tự + email/SĐT (GV XEM được — PHỤ3) 
```

### ⏳ B7 — TỔNG ÔN (tuần2 + trước thi)
```
skim5 file15'/file ·8 template kỹ +7 skim · đọc35-CAU2 lần/tuần 
```

---

## 🎤 KỸ THUẬT VÒNG TỈNH (mới — luyện mỗi ngày)

```
1. CẤU TRÚC3 LỚP: trả lời → bằng chứng (tên hàm/dòng) → 
 hạn chế + hướng phát triển (đúng văn phong B9/C9) 
2. KỂ LUỒNG30s cho MỖI trang (login đã có — mood, chat, admin 
 tự kể1 lần/ngày) 
3. TRA DÒNG NGẪU NHIÊN5'/ngày: mở1 file, chỉ1 dòng →30s nói 
4. DEMO CASE SẴN (trên wed có dữ liệu thật139HS): 
 —1 chat khủng hoảng (R99 → báo GV) 
 —1 nhật ký Tức giận (E0 → CẢNH BÁO KHẨN) 
 — admin:8 thẻ + biểu đồ + database_backend=postgresql 
5. CÂU "3 THÁNG": chia nhỏ · học dự án thật · AI hỗ trợ nhưng 
 phải hiểu · nói đúng thực tế 
6. SỐ THẬT:200 ·11/11+3/9 ·9/9+11/11 nk ·0/9 vui ·8/8 chat 
 — KHÔNG BAO GIỜ "17/20" 
```

---

## 🔗 FILE CÒN LẠI (không đổi)

```
35-CAU-TRA-LOI-THI.md = bản chữa35 câu (A/B/C + PHỤ5) 
DOCX3 file = câu hỏi gốc (File2 chuyên sâu · File3 dự đoán · File4 vòng ngoài) 
Bao_cao_tom_tat = báo cáo (cô đã biết cácfix) 
```

**Học theo tuần → báo thầy "T1 xong" khi MOCK #3 chạy!** 🐔
