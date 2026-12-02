import sqlite3, sys
db = sqlite3.connect(r"C:\Users\Tuilge\Desktop\码表线上化\_tests\qa\retire\data\meter.db")
db.row_factory = sqlite3.Row
for r in db.execute("SELECT id,name,provider FROM shops WHERE name LIKE '%苏州%'"):
    print(dict(r))
print("---")
for r in db.execute("SELECT u.id,u.name,u.active,u.to_day,u.machine_id,u.shop_id FROM units u WHERE u.name LIKE '%城堡%' AND u.shop_id=(SELECT id FROM shops WHERE name LIKE '%龙湖%')"):
    print(dict(r))
