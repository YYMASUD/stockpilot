from __future__ import annotations
import csv
import io
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("STOCKPILOT_DB", Path.home() / ".stockpilot" / "stockpilot.db"))


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS businesses (id INTEGER PRIMARY KEY, name TEXT NOT NULL, currency TEXT NOT NULL DEFAULT 'USD', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), email TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'owner', UNIQUE(business_id, email));
    CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), sku TEXT NOT NULL, name TEXT NOT NULL, category TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1, UNIQUE(business_id, sku));
    CREATE TABLE IF NOT EXISTS suppliers (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), name TEXT NOT NULL, lead_time_days INTEGER NOT NULL DEFAULT 7, minimum_order_quantity INTEGER NOT NULL DEFAULT 1, order_multiple INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS sales (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), product_id INTEGER NOT NULL REFERENCES products(id), sale_date TEXT NOT NULL, quantity REAL NOT NULL, unit_price REAL, promotion INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL DEFAULT 'csv', UNIQUE(business_id, product_id, sale_date, source));
    CREATE TABLE IF NOT EXISTS inventory (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), product_id INTEGER NOT NULL REFERENCES products(id), snapshot_date TEXT NOT NULL, stock_on_hand REAL NOT NULL, incoming_stock REAL NOT NULL DEFAULT 0, reserved_stock REAL NOT NULL DEFAULT 0, UNIQUE(business_id, product_id, snapshot_date));
    CREATE TABLE IF NOT EXISTS imports (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), kind TEXT NOT NULL, filename TEXT NOT NULL DEFAULT '', rows_total INTEGER NOT NULL, rows_imported INTEGER NOT NULL, errors TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS forecast_runs (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), horizon_days INTEGER NOT NULL, model_summary TEXT NOT NULL, evaluation TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS recommendations (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), forecast_run_id INTEGER REFERENCES forecast_runs(id), product_id INTEGER NOT NULL REFERENCES products(id), recommended_quantity REAL NOT NULL, risk TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new', reason TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS purchase_orders (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id), supplier_name TEXT NOT NULL DEFAULT 'Unassigned', status TEXT NOT NULL DEFAULT 'draft', items TEXT NOT NULL, created_at TEXT NOT NULL);
    """)
    row = conn.execute("SELECT id FROM businesses ORDER BY id LIMIT 1").fetchone()
    if not row:
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute("INSERT INTO businesses (name, created_at) VALUES (?, ?)", ("My Business", now))
        conn.execute("INSERT INTO users (business_id, email) VALUES (?, ?)", (cur.lastrowid, "owner@localhost"))
        conn.commit()
    return conn


def business_id() -> int:
    conn = connect(); value = conn.execute("SELECT id FROM businesses ORDER BY id LIMIT 1").fetchone()[0]; conn.close(); return value


def products() -> list[dict]:
    conn = connect(); rows = [dict(x) for x in conn.execute("SELECT * FROM products WHERE business_id=? AND active=1 ORDER BY name", (business_id(),))]; conn.close(); return rows


def suppliers() -> list[dict]:
    conn = connect(); rows = [dict(x) for x in conn.execute("SELECT * FROM suppliers WHERE business_id=? ORDER BY name", (business_id(),))]; conn.close(); return rows


def create_product(data: dict) -> dict:
    conn = connect(); bid = business_id()
    cur = conn.execute("INSERT INTO products (business_id, sku, name, category) VALUES (?, ?, ?, ?)", (bid, data["sku"].strip(), data.get("name", data["sku"]).strip(), data.get("category", "").strip()))
    conn.commit(); row = dict(conn.execute("SELECT * FROM products WHERE id=?", (cur.lastrowid,)).fetchone()); conn.close(); return row


def create_supplier(data: dict) -> dict:
    conn = connect(); bid = business_id()
    cur = conn.execute("INSERT INTO suppliers (business_id, name, lead_time_days, minimum_order_quantity, order_multiple) VALUES (?, ?, ?, ?, ?)", (bid, data["name"].strip(), int(data.get("lead_time_days", 7)), int(data.get("minimum_order_quantity", 1)), int(data.get("order_multiple", 1))))
    conn.commit(); row = dict(conn.execute("SELECT * FROM suppliers WHERE id=?", (cur.lastrowid,)).fetchone()); conn.close(); return row


def validate_csv(kind: str, content: str) -> dict:
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    headers = set(reader.fieldnames or [])
    required = {"sales": {"date", "product_id", "quantity_sold"}, "inventory": {"product_id", "stock_on_hand"}}[kind]
    missing = sorted(required - headers); errors=[]; rows=list(reader)
    if missing: errors.append({"row": 1, "message": f"Missing required columns: {', '.join(missing)}"})
    for number, row in enumerate(rows, start=2):
        try:
            if kind == "sales":
                from datetime import date
                date.fromisoformat((row.get("date") or "").strip())
                if float(row.get("quantity_sold", "")) < 0: raise ValueError("quantity cannot be negative")
            elif float(row.get("stock_on_hand", "")) < 0: raise ValueError("stock cannot be negative")
        except Exception as exc: errors.append({"row": number, "message": f"Invalid {kind} row: {exc}"})
    return {"kind": kind, "headers": sorted(headers), "rows_total": len(rows), "valid_rows": max(0, len(rows)-len(errors)), "errors": errors[:100]}


def import_csv(kind: str, content: str, filename: str = "") -> dict:
    report=validate_csv(kind,content); conn=connect(); bid=business_id(); imported=0
    for row in csv.DictReader(io.StringIO(content.lstrip("\ufeff"))):
        try:
            sku=(row.get("product_id") or "").strip(); name=(row.get("product_name") or sku).strip()
            product=conn.execute("SELECT id FROM products WHERE business_id=? AND sku=?",(bid,sku)).fetchone()
            if not product:
                cur=conn.execute("INSERT INTO products (business_id,sku,name,category) VALUES (?,?,?,?)",(bid,sku,name,row.get("category",""))); product_id=cur.lastrowid
            else: product_id=product[0]
            if kind=="sales": conn.execute("INSERT OR REPLACE INTO sales (business_id,product_id,sale_date,quantity,unit_price,promotion) VALUES (?,?,?,?,?,?)",(bid,product_id,row["date"],float(row["quantity_sold"]),float(row.get("price") or 0),int(str(row.get("promotion","0")).lower() in ("1","true","yes"))))
            else: conn.execute("INSERT OR REPLACE INTO inventory (business_id,product_id,snapshot_date,stock_on_hand,incoming_stock,reserved_stock) VALUES (?,?,date('now'),?,?,?)",(bid,product_id,float(row["stock_on_hand"]),float(row.get("incoming_stock") or 0),float(row.get("reserved_stock") or 0)))
            imported+=1
        except (ValueError,KeyError): continue
    now=datetime.now(timezone.utc).isoformat(); conn.execute("INSERT INTO imports (business_id,kind,filename,rows_total,rows_imported,errors,created_at) VALUES (?,?,?,?,?,?,?)",(bid,kind,filename,report["rows_total"],imported,json.dumps(report["errors"]),now)); conn.commit(); conn.close(); report["rows_imported"]=imported; return report


def import_history() -> list[dict]:
    conn=connect(); rows=[dict(x) for x in conn.execute("SELECT id,kind,filename,rows_total,rows_imported,errors,created_at FROM imports ORDER BY id DESC LIMIT 20")]; conn.close(); return rows


def stored_dataset() -> tuple[list[dict], list[dict]]:
    conn=connect(); bid=business_id()
    sales=[dict(x) for x in conn.execute("SELECT s.sale_date date,p.sku product_id,p.name product_name,s.quantity quantity_sold FROM sales s JOIN products p ON p.id=s.product_id WHERE s.business_id=? ORDER BY s.sale_date",(bid,))]
    inventory=[dict(x) for x in conn.execute("SELECT p.sku product_id,p.name product_name,i.stock_on_hand,i.incoming_stock,i.reserved_stock,7 lead_time_days,1 reorder_multiple FROM inventory i JOIN products p ON p.id=i.product_id WHERE i.business_id=? AND i.snapshot_date=(SELECT MAX(i2.snapshot_date) FROM inventory i2 WHERE i2.product_id=i.product_id)",(bid,))]
    conn.close(); return sales,inventory


def save_forecast(evaluation: dict, result: list[dict], horizon: int = 14) -> int:
    conn=connect(); bid=business_id(); now=datetime.now(timezone.utc).isoformat(); models=','.join(sorted({x['forecast']['model'] for x in result})); cur=conn.execute("INSERT INTO forecast_runs (business_id,horizon_days,model_summary,evaluation,created_at) VALUES (?,?,?,?,?)",(bid,horizon,models,json.dumps(evaluation),now)); run_id=cur.lastrowid
    for item in result:
        inv=item['inventory']; reason=f"{inv['days_of_cover']} days of cover versus {inv['lead_time_days']} day lead time; reorder point is {inv['reorder_point']} units."
        pid=conn.execute("SELECT id FROM products WHERE business_id=? AND sku=?",(bid,item['id'])).fetchone()[0]
        conn.execute("INSERT INTO recommendations (business_id,forecast_run_id,product_id,recommended_quantity,risk,reason,created_at) VALUES (?,?,?,?,?,?,?)",(bid,run_id,pid,inv['suggested_order'],inv['risk'],reason,now))
    conn.commit(); conn.close(); return run_id


def recommendations(status='all') -> list[dict]:
    conn=connect(); q="SELECT r.*,p.sku,p.name AS product_name FROM recommendations r JOIN products p ON p.id=r.product_id WHERE r.business_id=?"; args=[business_id()]
    if status!='all': q+=" AND r.status=?"; args.append(status)
    q+=" ORDER BY r.id DESC"; rows=[dict(x) for x in conn.execute(q,args)]; conn.close(); return rows


def update_recommendation(item_id: int, status: str) -> dict | None:
    conn=connect(); conn.execute("UPDATE recommendations SET status=? WHERE id=? AND business_id=?",(status,item_id,business_id())); conn.commit(); row=conn.execute("SELECT * FROM recommendations WHERE id=?",(item_id,)).fetchone(); conn.close(); return dict(row) if row else None


def create_purchase_order(items: list[dict], supplier_name='Unassigned') -> dict:
    conn=connect(); now=datetime.now(timezone.utc).isoformat(); cur=conn.execute("INSERT INTO purchase_orders (business_id,supplier_name,items,created_at) VALUES (?,?,?,?)",(business_id(),supplier_name,json.dumps(items),now)); conn.commit(); row=dict(conn.execute("SELECT * FROM purchase_orders WHERE id=?",(cur.lastrowid,)).fetchone()); conn.close(); return row


def purchase_orders() -> list[dict]:
    conn=connect(); rows=[dict(x) for x in conn.execute("SELECT * FROM purchase_orders WHERE business_id=? ORDER BY id DESC",(business_id(),))]; conn.close(); return rows
