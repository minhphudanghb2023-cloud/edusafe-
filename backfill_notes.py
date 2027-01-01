# Bo sung dong "ghi nhận" cho cac canh bao DA DOC tu truoc ma chua co gi ghi nhan
# Chay 1 lan:  python backfill_notes.py   (chay lai thi khong gi gi, an toan)
from database import get_db

TEXT = "✅ Đã đọc trước đó"

conn = get_db()
c = conn.cursor()
# Chi bo sung cho canh bao: da doc + chua co notes + chua co bien phap can thiep
c.execute(
    "UPDATE alerts SET notes=? WHERE status='read'"
    " AND (notes IS NULL OR notes='')"
    " AND (intervention_status IS NULL OR intervention_status='')",
    (TEXT,),
)
print("Da bo sung ghi nhan cho:", c.rowcount, "canh bao da doc")
conn.commit()
conn.close()
