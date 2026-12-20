# 📋 35 CÂU TRẢ LỜI THI — BẢN TÓM TẮT (bản 20/12, đối chiếu code · KHẢO SÁT200)
> Mỗi câu 1-2 dòng · bám code 14/12 · **SỐ THẬT, KHÔNG BỊA**
> ⚠️ 5 câu từng trả lời sai = học lại ở cuối file (PHỤ)

---

## PHẦN A — FILE2 CHUYÊN SÂU (15)

```
A1. GenZ/sai chính tả? → CÓ bỏ sót. 3 tầng: từ khóa (minh bạch,
 offline) + Gemini chấm [RISK_SCORE:NN] 0-100 (rubric 5 band, bội5)
 + nk/báo cáo. Mất mạng = còn từ khóa; AI chỉ lấy khi CAO hơn (max)

A2. RISK_SCORE vs từ khóa? → KHÔNG mâu thuẫn — lấy ĐIỂM CAO HƠN;
 thẻ bị lột khỏi câu trả lời; mất mạng = còn từ khóa (nền 24/7)

A3. Offline cứng nhắc? → Thừa nhận cứng; nhưng ĐIỂM + CẢNH BÁO
 vẫn chạy cục bộ + nhắc 111 → offline giảm trải nghiệm,
 không giảm an toàn

A4. Tức giận 1 lần→0 + đỏ: nhiễu? → Thừa nhận; nhưng ghi 1/buổi,
 GV lọc, "tiêu cực nặng hơn tích cực" (loss aversion: đau khi thua
 ~2× vui) → weights: Tức−100 · Lo−35 · Buồn−35 · Vui+50 ·
 Bình thường+30 (từ100, chặn trên100) → Vui100 · Bình thường100 ·
 Lo65 · Buồn65 · Tức0.
 ⚠️ KHÔNG có "4 ngày tức giận"! Thật (bậc thang 14/12): Tức 1 lần → 0+KHẨN · note nguy cơ≥50 →
 báo NỘI DUNG ·
 Buồn/Lo: ≥3 lần/ngày hoặc 2 ngày×2 → ≤40+BẤT ỔN · ≥2 lần/ngày →
 ≤50+THEO DÕI · 1 lần → chỉ NHẬT KÝ warning (KHÔNG đỏ, giảm nhiễu) · ≥3 nk<70 → E≥65 · ≥5 → E≥80

A5. 1h sáng GV nhận? → Web (GV tự làm mới 10s + đèn đỏ);
 CHƯA có SMS (tính tiền); 1h = HS gọi 111 ngay + critical lưu sáng
 thấy. Wed CHỈ HIỂN THỊ số 111, không nút gọi

A6. Ẩn danh mà GV mở khóa? → Chưa tuyệt đối (hạn chế 3) + 3 lớp:
 nhập mật khẩu = chủ đích · mở để HỖ TRỢ · GV liên quan → 111 +
 ban giám hiệu. Hướng: mức 0 ẩn danh / chuyển GV khác

A7. Consent? → CHƯA có popup từng lần (thừa nhận). Ranh giới =
 phân quyền: HS = riêng · GV = điểm+cảnh báo+nk 60 ký tự (Hồ sơ)
 · PH = chỉ điểm; phiếu CNS-AI (Phụ lục VI). Hướng: popup lần đầu

A8. SQLite 2k locked? → CÓ (1 file, 1 khóa ghi). ĐÃ CHUYỂN wed
 → PostgreSQL (bằng chứng admin: database_backend). 2 tầng:
 local SQLite 0đ / wed PG không mất data mỗi deploy + chốt chặn
 DATABASE_URL. Backup: bản cục bộ 4h+OneDrive, bản wed giao
 Neon (backup.py:47 tự bỏ qua khi Postgres) · NHẬ KÝ mood giữ30 NGÀY
 trong bảng chính (cũ hơn → lưu trữ) — luật "2 ngày" cần hôm qua

A9. Dò student_code? → KHÔNG được 4 tầng: API không nhận mã
 (lọc parent_id từ token) · không có ô dò · liên kết chỉ ADMIN
 (/api/admin/parent-links, 1hs 1ph) · PH thấy mỗi con số.
 Register đã tắt — "tài khoản do nhà trường cấp"

A10. Stress thắng suicide? → ĐÃ SỬA: suicide/abuse ×3, suicide
 khớp 1 từ = 99đ → LUÔN thắng + từ khóa tự hại (tự tử/tự hại/muốn chết) +50đ rủi
 ro chat + tầng điểm cũng critical

A11. "chay"/"danh" nhầm? → Có thể nhầm CHỦ ĐỀ (2 tầng tách:
 nhầm topic ≠ báo oan — chấm điểm regex riêng), khớp ranh giới
 từ; giữ từ ngắn vì sợ miss; hướng: bỏ từ đơn

A12. ai_brain = expert system? → ĐÚNG = hệ chuyên gia (rule-based);
 tên = bộ não dự phòng; Gemini = hội thoại khi có mạng, ai_brain
 = lúc lỗi/local 100%

A13. RAM restart? → Mất = mất "nhớ 1 câu", KHÔNG ảnh hưởng an toàn
 (điểm+cảnh báo lưu DB); 1 process 1 key; production = DB/Redis

A14. ≤6 từ? → ĐÃ nới ≤10 từ + phải khớp cụm _FOLLOWUP;
 fallback xoay vòng 3 câu không lặp

A15. Chat gợi ý quiz/mô phỏng? → CHƯA — hướng phát triển
 (chat PCCC → gợi ý trắc nghiệm PCCC)
```

---

## PHẦN B — FILE3 DỰ ĐOÁN (10)

```
B1. Đề tài? → 200 người (176HS88% ·14GV7% ·10QL5%) ·61% HS tự giữ
 kín khi khó khăn ·51% chưa biết cách chia sẻ kín đáo ·84% cần web
 bảo mật ·85% thấy AI nhận diện hữu ích → tâm sự an toàn + GV biết sớm

B2. Xử lý tin? → bỏ dấu → từ khóa = R · E = max(R, 100−TB5nk,
 mặc định 85) · ≥3nk<70 → E≥65, ≥5 → E≥80 · AI cao hơn thì lấy ·
 TỔ HỢP ≥2 nhóm tiêu cực (từ khóa+bạo lực) → R≥30 · từ khóa mở
 rộng: Cô đơn · Kiệt sức · ĐỘ NHẠY 3 nấc (chỉ khuếch đại khi điểm≥15):
 Ít−15 · Tiêu chuẩn=0 (đ) · Nhạy+15 · ≥30 lưu + Theo dõi (cảnh báo) · ≥70 khẩn

B3. Sao không AI chấm? → từ khóa minh bạch+giải thích+offline;
 AI khó thành điểm + mạng/hạn mức → Bảng 3 chọn phương án D

B4. Gemini lỗi? → ai_brain 22 chủ đề + 111; ĐIỂM+CẢNH BÁO vẫn chạy

B5. Ẩn danh thật? → Chỉ trên danh sách; GV nhập mk thấy liên hệ;
 chưa tuyệt đối (3.3)

B6. Bảo vệ? → JWT 24h · bcrypt · phân quyền 4 vai trò · khóa API
 server · sao lưu · wed=PostgreSQL/local=SQLite · chưa tuyệt đối

B7. Đúng bao nhiêu? → 20 câu đơn: 11/11 KHÔNG oan, 3/9 BẮT (trước
 sửa regex) · nk tiêu cực: 9/9 bắt nhưng 11/11 cũng báo · vui: 0/9 ·
 điểm nk 100/100/65/65/0 (Vui/Bình/Lo/Buồn/Tức) → hỗ trợ, GV quyết định

B8. 200 đáng tin? → tự nguyện:176HS(88%)+14GV(7%)+10QL(5%),
 L6=27/L7=35/L8=41/L9=73; hạn chế: tự đánh giá, mẫu 1 trường,
 không ngẫu nhiên → bước đầu

B9. Em làm gì? → khảo sát-thiết kế-thử-báo cáo · NĐ80/2017, Luật GD,
 docs · dùng AI hỗ trợ = nói thật + hiểu từng phần

B10. Làm thêm? → xin phép · bảo mật · mở rộng từ khóa · lưu điểm
 quiz/sim lên server · chuyên gia tâm lý · DB đã Postgres · SMS/Zalo

🔴 BẪY B:
 ① biểu đồ ĐÃ số thật (F5) — báo cáo 3.3(6) đã cập nhật
 ② KHÔNG nói "mã hóa 100%/ẩn danh 100%" (UI không có chữ đó)
 ③ quiz API có sẵn NHƯNG trang chưa gọi → "chưa lưu, là việc tiếp";
 sim = trình duyệt
```

---

## PHẦN C — FILE4 VÒNG NGOÀI (10)

```
C1. Vì sao mở app trường? → 24/7+ẩn danh+không phán xét · nối
 người THẬT (GV) · như hộp cứu thương · 80,2% đã dùng thử

C2. Bấm "Vui" cho xong? → Thừa nhận (hạn chế 2) · nk KHÔNG thay
 điểm chat (E=max) · tổ hợp ≥2/4 → ≤50 · ≥3/4 hoặc 2 ngày → ≤40 · Tức →0 · thiên lệch ghi (hạn chế 7)

C3. Retention? → streak + chỉ số an toàn + 3 buổi 1-2 phút · THỪA NHẬN
 chưa có số retention (không bịa) → thử nghiệm thực tế

C4. 40-50 cảnh báo GV quá tải? → KHÔNG 40-50 đỏ: ≥30 đã LƯU + CẢNH BÁO Theo dõi · ≥70 mới KHẨN;
 14đg → 12medium+2critical; phân loại = TIẾT KIỆM cho GV + cột ĐIỂM AI THEO NGÀY (không chat hôm nay = chưa có — bạo lực nhanh, 1 ngày đủ);
 tech hỗ trợ, không thay chuyên môn

C5. Báo ngược GV/PH? → Rủi ro thật; giảm: không phụ thuộc 1 người
 (AI+111+cẩm nang) + ẩn danh + mk; hướng: kênh riêng BCH;
 hệ thống đưa tín hiệu, người quyết định

C6. AI khuyên sai ai chịu? → AI KHÔNG tư vấn trực tiếp (chỉ lắng
 nghe+chuyển hướng 111); nhóm=sản phẩm · trường=quy trình ·
 Google=mô hình; hỗ trợ, không thay chuyên gia 💎

C7. Sao không ChatGPT/111? → 3: nối NHÀ TRƯỜNG (cảnh báo GV vài giây)
 · từ khóa offline giải thích được · quy trình nk-điểm-cảnh báo;
 111 = bổ sung khi ≥70 💎

C8. 100 trường? → chi phí (free chỉ đủ demo) · nhân sự · đào tạo GV
 (+xin phép, bảo mật); thí điểm 1-2 trường 💎

C9. Test bao nhiêu? → 200 khảo sát · 20 câu: 11/11 không oan+3/9
 (trước sửa regex, đã chạy lại) · chê: báo oan câu vui+trả lời
 chưa tự nhiên → đã sửa · không nói to hơn thực tế 💎

C10. Khó khăn lớn nhất? → KỸ THUẬT: tiếng Việt có dấu + nhúng AI
 (IndentationError) → docs+hỏi thầy+chia việc+test · thứ 2: thu 200
 phiếu · mới: chuyển PostgreSQL 💎
```

---

## ⚠️ PHỤ — 5 CÂU TỪNG TRẢ LỜI SAI (học lại cho thuộc!)

```
1. "Gemini không cảnh báo" → SAI (A2: AI chấm [RISK_SCORE] soi)
2. "4 ngày tức giận" → KHÔNG CÓ (A4: thật = 1 lần→0,
 Tức→0+KHẨN, ≥3 lần hoặc 2 ngày×2→≤40, ≥2 lần→≤50, ≥3nk<70→E≥65, ≥5→E≥80)
3. "GV không xem nhật ký" → SAI (A7: GV thấy nk 60 ký tự ở Hồ sơ)
4. "Wed gọi 111 trực tiếp" → chỉ HIỂN THỊ số (A5)
5. "17/20" → số THẬT = 11/11 không oan + 3/9 bắt (B7)
```

---

*File này = bản tóm tắt đối chiếu code 14/12 · dùng kèm GIAO-AN-HOC-CODE.md*
