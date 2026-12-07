import json
import sqlite3

p = r"C:\Users\qink3\.quant-desk\quant_desk.sqlite3"
c = sqlite3.connect(p)
row = c.execute("select result_json, strategy_id from strategy_backtest order by rowid desc limit 1").fetchone()
r = json.loads(row[0])
print("strategy_id", row[1])
print("strategy", r.get("strategy"))
print("params", r.get("params"))
print("bars", r.get("bars"), "fills", len(r.get("fills") or []))
print("eq dates", r["equity_curve"][0]["date"], r["equity_curve"][-1]["date"])
c.close()
