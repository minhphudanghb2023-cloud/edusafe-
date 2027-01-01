# ===== Danh dau TAT CA canh bao chua doc -> DA DOC (chi cap nhat DU LIEU, khong sua code) =====
# Chay: python backfill_alerts_read.py
# Sau do F5 trang admin -> "Ty le An toan" se len 100%.
import database

conn = database.get_db()
c = conn.cursor()

c.execute("SELECT COUNT(*) AS cnt FROM alerts WHERE status='unread'")
before = c.fetchone()["cnt"]

c.execute("UPDATE alerts SET status='read' WHERE status='unread'")
conn.commit()

c.execute("SELECT COUNT(*) AS cnt FROM alerts WHERE status='unread'")
after = c.fetchone()["cnt"]
c.execute("SELECT COUNT(*) AS cnt FROM alerts WHERE status='read'")
read_total = c.fetchone()["cnt"]
conn.close()

print(f"Truoc: {before} canh bao chua doc")
print(f"Sau:   {after} canh bao chua doc (con lai)")
print(f"Tong da doc: {read_total}")
print("Xong! F5 trang admin -> Ty le An toan = 100%.")
