from __future__ import annotations
import csv, io, json, os
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .forecast import evaluate, forecast_product, recommendation
from .db import create_product, create_purchase_order, create_supplier, import_csv, import_history, products, purchase_orders, recommendations, save_forecast, stored_dataset, suppliers, update_recommendation, validate_csv

HTML = r'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>StockPilot</title><style>
:root{--ink:#17221d;--muted:#6d7b72;--line:#dce5df;--bg:#f4f7f4;--green:#176b4a;--card:#fff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px system-ui,-apple-system,Segoe UI,sans-serif}header{background:#123d2e;color:#fff;padding:22px max(22px,calc((100% - 1150px)/2));display:flex;justify-content:space-between}h1{margin:0;font-size:24px}.wrap{max-width:1150px;margin:28px auto;padding:0 22px}.layout{display:grid;grid-template-columns:320px 1fr;gap:22px}.card,.stat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;box-shadow:0 4px 18px #153d2b08}h2{font-size:18px;margin:0 0 14px}h3{font-size:15px;margin:22px 0 8px}input[type=file]{width:100%;margin:8px 0 4px}button{border:0;border-radius:8px;background:var(--green);color:#fff;padding:10px 15px;font-weight:650;cursor:pointer}button:disabled{opacity:.5}.hint{font-size:13px;color:var(--muted);margin:7px 0 14px}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:18px}.stat b{display:block;font-size:23px}.stat small{color:var(--muted)}.toolbar{display:flex;gap:10px;align-items:center;margin-bottom:14px}.toolbar select{padding:9px;border:1px solid var(--line);border-radius:8px;background:#fff}.toolbar button{margin-left:auto}.table{overflow:auto}table{width:100%;border-collapse:collapse;min-width:800px}th,td{text-align:left;padding:12px 9px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:12px;color:var(--muted);text-transform:uppercase}.pill{padding:4px 9px;border-radius:99px;font-size:12px;font-weight:700;background:#edf2ee}.high{background:#fdecea;color:#a63b34}.medium{background:#fff5d8;color:#886300}.low{background:#e5f3eb;color:#176b4a}.empty{padding:35px;text-align:center;color:var(--muted)}.notice{padding:12px;border-radius:8px;background:#eef5f0;color:var(--green);margin-bottom:15px}@media(max-width:850px){.layout{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,1fr)}header{display:block}header span{display:block;margin-top:5px}}
</style></head><body><header><h1>StockPilot</h1><span>Demand forecasting and inventory assistant</span></header><main class="wrap"><section class="layout"><div class="card"><h2>Import data</h2><p class="hint">Upload sales history first, then an optional inventory file.</p><label><b>Sales CSV</b><input type="file" id="sales" accept=".csv"></label><p class="hint">Required: date, product_id, quantity_sold</p><label><b>Inventory CSV</b><input type="file" id="inventory" accept=".csv"></label><p class="hint">Required: product_id, stock_on_hand. Optional: lead_time_days, reorder_multiple.</p><button id="run">Generate forecast</button><div id="message" class="hint"></div><h3>Example columns</h3><code>date,product_id,product_name,quantity_sold</code><br><br><code>product_id,stock_on_hand,lead_time_days</code></div><div><div class="stats"><div class="stat"><b id="products">0</b><small>Products</small></div><div class="stat"><b id="demand">0</b><small>14-day units</small></div><div class="stat"><b id="risks">0</b><small>At risk</small></div><div class="stat"><b id="mae">—</b><small>Holdout MAE</small></div></div><div class="card"><div class="toolbar"><b>Inventory recommendations</b><select id="risk"><option value="all">All risk levels</option><option>high</option><option>medium</option><option>low</option></select><button id="export">Export orders CSV</button></div><div class="table"><table><thead><tr><th>Product</th><th>14-day demand</th><th>Stock</th><th>Days cover</th><th>Order</th><th>Risk</th><th>Model</th></tr></thead><tbody id="rows"><tr><td class="empty" colspan="7">Upload sales data to generate recommendations.</td></tr></tbody></table></div></div></div></section></main><script>
const $=x=>document.getElementById(x);let products=[];function esc(x){return String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]))}function render(){let risk=$('risk').value;let shown=products.filter(x=>risk==='all'||x.inventory.risk===risk);$('products').textContent=products.length;$('demand').textContent=Math.round(products.reduce((a,x)=>a+x.forecast.total_demand,0));$('risks').textContent=products.filter(x=>x.inventory.risk==='high').length;$('rows').innerHTML=shown.length?shown.map(x=>`<tr><td><b>${esc(x.name)}</b><br><small>${esc(x.id)}</small></td><td>${x.forecast.total_demand}</td><td>${x.inventory.stock_on_hand}</td><td>${x.inventory.days_of_cover} days</td><td><b>${x.inventory.suggested_order}</b></td><td><span class="pill ${x.inventory.risk}">${x.inventory.risk}</span></td><td>${esc(x.forecast.model)}</td></tr>`).join(''):'<tr><td class="empty" colspan="7">No products match this filter.</td></tr>'}async function run(){let sf=$('sales').files[0];if(!sf){$('message').textContent='Choose a sales CSV first.';return}$('run').disabled=true;$('message').textContent='Calculating forecasts...';try{let inv=$('inventory').files[0];let r=await fetch('/api/forecast',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sales:await sf.text(),inventory:inv?await inv.text():''})});let data=await r.json();if(!r.ok)throw Error(data.error);products=data.products;$('mae').textContent=data.evaluation.mae??'—';render();$('message').textContent=`Generated ${products.length} product forecasts using ${data.evaluation.samples} holdout days.`}catch(e){$('message').textContent=e.message}finally{$('run').disabled=false}}$('run').onclick=run;$('risk').onchange=render;$('export').onclick=()=>{let csv='product_id,product_name,suggested_order,risk,stock_on_hand,days_of_cover\n'+products.map(x=>[x.id,x.name,x.inventory.suggested_order,x.inventory.risk,x.inventory.stock_on_hand,x.inventory.days_of_cover].map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\n');let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));a.download='stockpilot-purchase-orders.csv';a.click()};
</script></body></html>'''

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def send(self, code, body, content_type='application/json'):
        raw=body.encode() if isinstance(body,str) else body; self.send_response(code); self.send_header('Content-Type',content_type); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def json_body(self):
        return json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
    def do_GET(self):
        if self.path=='/': self.send(200,HTML,'text/html; charset=utf-8')
        elif self.path=='/api/products': self.send(200,json.dumps(products()))
        elif self.path=='/api/suppliers': self.send(200,json.dumps(suppliers()))
        elif self.path=='/api/imports': self.send(200,json.dumps(import_history()))
        elif self.path=='/api/recommendations': self.send(200,json.dumps(recommendations()))
        elif self.path=='/api/purchase-orders': self.send(200,json.dumps(purchase_orders()))
        else: self.send(404,'{}')
    def do_PATCH(self):
        if self.path.startswith('/api/recommendations/'):
            try:
                item=update_recommendation(int(self.path.rsplit('/',1)[-1]), self.json_body().get('status','reviewed'))
                self.send(200 if item else 404, json.dumps(item or {'error':'Not found'}))
            except Exception as exc: self.send(400,json.dumps({'error':str(exc)}))
        else: self.send(404,'{}')
    def do_POST(self):
        if self.path == '/api/products':
            try:
                self.send(201, json.dumps(create_product(self.json_body())))
            except Exception as exc: self.send(400, json.dumps({'error': str(exc)}))
            return
        if self.path == '/api/suppliers':
            try:
                self.send(201, json.dumps(create_supplier(self.json_body())))
            except Exception as exc: self.send(400, json.dumps({'error': str(exc)}))
            return
        if self.path == '/api/purchase-orders':
            try:
                data=self.json_body(); self.send(201, json.dumps(create_purchase_order(data.get('items', []), data.get('supplier_name', 'Unassigned'))))
            except Exception as exc: self.send(400, json.dumps({'error': str(exc)}))
            return
        if self.path == '/api/import/validate':
            try:
                length=int(self.headers.get('Content-Length',0)); data=json.loads(self.rfile.read(length)); self.send(200,json.dumps(validate_csv(data['kind'],data['content'])))
            except Exception as exc: self.send(400,json.dumps({'error':str(exc)}))
            return
        if self.path == '/api/import':
            try:
                length=int(self.headers.get('Content-Length',0)); data=json.loads(self.rfile.read(length)); self.send(201,json.dumps(import_csv(data['kind'],data['content'],data.get('filename',''))))
            except Exception as exc: self.send(400,json.dumps({'error':str(exc)}))
            return
        if self.path!='/api/forecast': self.send(404,'{}'); return
        try:
            length=int(self.headers.get('Content-Length',0)); data=json.loads(self.rfile.read(length))
            if data.get('sales'):
                sales=list(csv.DictReader(io.StringIO(data.get('sales','')))); inventory={r['product_id']:r for r in csv.DictReader(io.StringIO(data.get('inventory','')))}
            else:
                stored_sales, stored_inventory = stored_dataset(); sales=stored_sales; inventory={r['product_id']:r for r in stored_inventory}
            grouped={}
            names={}
            for row in sales:
                pid=(row.get('product_id') or '').strip()
                if not pid: continue
                grouped.setdefault(pid,[]).append((date.fromisoformat(row['date']),float(row.get('quantity_sold',0))))
                names[pid]=row.get('product_name') or pid
            if not grouped: raise ValueError('Sales CSV must contain date, product_id, and quantity_sold columns.')
            result=[]; all_eval=[]
            for pid, history in grouped.items():
                forecast=forecast_product(history); raw=inventory.get(pid,{})
                stock=float(raw.get('stock_on_hand',0) or 0); lead=int(float(raw.get('lead_time_days',7) or 7)); multiple=int(float(raw.get('reorder_multiple',1) or 1))
                result.append({'id':pid,'name':names[pid],'forecast':forecast,'inventory':recommendation(forecast,stock,lead,multiple)})
                ev=evaluate(history)
                if ev['mae'] is not None: all_eval.append(ev)
            evaluation={'mae':round(sum(x['mae'] for x in all_eval)/len(all_eval),2) if all_eval else None,'mape':round(sum(x['mape'] for x in all_eval if x['mape'] is not None)/len([x for x in all_eval if x['mape'] is not None]),2) if any(x['mape'] is not None for x in all_eval) else None,'samples':sum(x['samples'] for x in all_eval)}
            run_id=save_forecast(evaluation,result)
            self.send(200,json.dumps({'run_id':run_id,'products':result,'evaluation':evaluation}))
        except Exception as exc: self.send(400,json.dumps({'error':str(exc)}))

def run():
    port=int(os.getenv('PORT','8000')); print(f'StockPilot running at http://127.0.0.1:{port}'); ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
