"""Code an evidence-review CSV in a local browser page, with automatic active-time tracking.

    python -m research_signal_pipeline.review_app REVIEW.csv --codebook codebook.json

One issue is shown at a time with its preserved title and body. Press a number to choose a theme,
Enter to save and move on. Every save is written straight back to the CSV, so closing the page
loses nothing. Active seconds per issue accumulate in the ``review_seconds`` column; time with the
page hidden or idle for over a minute is not counted. Model predictions are never shown.
"""

import argparse
import csv
import html
import json
import os
import secrets
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from research_signal_pipeline.review import csv_text

STATUSES = ("unreviewed", "reviewed", "needs_context")
TIME_FIELD = "review_seconds"
MAX_SECONDS_PER_SAVE = 3600


def load_codebook(path: Path) -> dict[str, str]:
    codebook = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(codebook, dict) or "" not in codebook or len(codebook) < 2 or any(
        not isinstance(key, str) or key != key.strip() or not isinstance(value, str)
        or not value.strip() for key, value in codebook.items()
    ):
        raise ValueError("Codebook needs theme definitions and an empty-code (\"\") definition")
    return codebook


def plain(value: str) -> str:
    """Undo the spreadsheet-safety apostrophe for display."""
    return value[1:] if value.startswith("'") and csv_text(value[1:]) == value else value


def raw_issue(row: dict[str, str], csv_dir: Path) -> dict | None:
    """Read the preserved issue record behind a review row, if it is still on disk."""
    number = row.get("source_url", "").rstrip("/").rsplit("/", 1)[-1]
    raw_run = row.get("raw_run", "")
    if not raw_run or not number.isascii() or not number.isdecimal():
        return None
    for base in (Path(raw_run), csv_dir / raw_run):
        run = base.resolve()
        path = (run / "issues" / f"{int(number)}.json").resolve()
        if path.is_relative_to(run) and path.is_file():
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            if record.get("html_url") != row.get("source_url"):
                return None
            return record
    return None


class ReviewSession:
    """The CSV being coded. All writes go through ``save`` and replace the file atomically."""

    def __init__(self, path: Path, codebook: dict[str, str]):
        self.path = path
        self.codebook = codebook
        self.lock = threading.Lock()
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            self.fields = list(reader.fieldnames or [])
            self.rows = list(reader)
        required = {"issue_id", "source_url", "review_status", "reviewer_theme", "evidence_notes"}
        if not required.issubset(self.fields) or any(None in row for row in self.rows):
            raise ValueError("Expected an evidence-review CSV exported by review.py")
        if TIME_FIELD not in self.fields:
            self.fields.append(TIME_FIELD)
        unknown = {row["reviewer_theme"] for row in self.rows if row["review_status"] == "reviewed"}
        unknown -= set(codebook)
        if unknown:
            raise ValueError(f"CSV uses themes missing from the codebook: {sorted(unknown)}")
        self.by_id = {row["issue_id"]: row for row in self.rows}
        if len(self.by_id) != len(self.rows):
            raise ValueError("Repeated issue IDs in the review CSV")

    def state(self) -> dict:
        items = []
        for row in self.rows:
            record = raw_issue(row, self.path.parent) or {}
            items.append({
                "issue_id": row["issue_id"],
                "source_url": row["source_url"],
                "title": record.get("title") or plain(row.get("title", "")),
                "body": record.get("body"),
                "labels": json.loads(plain(row.get("maintainer_labels_json") or "[]")),
                "created_at": row.get("created_at_utc", ""),
                "status": row["review_status"] or "unreviewed",
                "theme": row["reviewer_theme"],
                "notes": plain(row["evidence_notes"]),
                "seconds": float(row.get(TIME_FIELD) or 0),
            })
        themes = [key for key in self.codebook if key] + [""]
        return {"file": self.path.name, "items": items,
                "codebook": [{"code": key, "definition": self.codebook[key]} for key in themes]}

    def save(self, update: dict) -> dict:
        issue_id = str(update.get("issue_id", ""))
        status = update.get("status")
        theme = update.get("theme", "")
        notes = update.get("notes", "")
        seconds = update.get("add_seconds", 0)
        if issue_id not in self.by_id or status not in STATUSES:
            raise ValueError("Unknown issue or status")
        if not isinstance(theme, str) or not isinstance(notes, str) or theme not in self.codebook:
            raise ValueError("Theme must come from the codebook")
        if (not isinstance(seconds, int | float) or isinstance(seconds, bool)
                or not 0 <= seconds <= MAX_SECONDS_PER_SAVE):
            raise ValueError("Invalid elapsed time")
        with self.lock:
            row = self.by_id[issue_id]
            row["review_status"] = status
            row["reviewer_theme"] = theme if status == "reviewed" else ""
            row["evidence_notes"] = csv_text(notes.strip())
            row[TIME_FIELD] = f"{float(row.get(TIME_FIELD) or 0) + seconds:.1f}"
            self._write()
            return {"seconds": float(row[TIME_FIELD])}

    def _write(self) -> None:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8-sig", newline="",
                                             dir=self.path.parent, prefix=".review-",
                                             delete=False) as handle:
                temporary = Path(handle.name)
                writer = csv.DictWriter(handle, fieldnames=self.fields)
                writer.writeheader()
                writer.writerows({field: row.get(field, "") for field in self.fields}
                                 for row in self.rows)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def make_handler(session: ReviewSession, token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the terminal quiet
            pass

        def _allowed(self) -> bool:
            port = self.server.server_address[1]
            host_ok = self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}
            query = parse_qs(urlparse(self.path).query)
            return host_ok and secrets.compare_digest(query.get("t", [""])[0], token)

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

        def do_GET(self):
            if not self._allowed():
                return self._send(403, b"Forbidden", "text/plain")
            route = urlparse(self.path).path
            if route == "/":
                page = PAGE.replace("__TITLE__", html.escape(session.path.name))
                return self._send(200, page.encode(), "text/html; charset=utf-8")
            if route == "/api/state":
                return self._json(200, session.state())
            self._send(404, b"Not found", "text/plain")

        def do_POST(self):
            if not self._allowed() or urlparse(self.path).path != "/api/save":
                return self._send(403, b"Forbidden", "text/plain")
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= 1_000_000:
                return self._json(400, {"error": "Invalid request size"})
            try:
                result = session.save(json.loads(self.rfile.read(length)))
            except (ValueError, TypeError, AttributeError) as error:
                return self._json(400, {"error": str(error)})
            except OSError:
                return self._json(500, {"error": "Could not write the review CSV"})
            self._json(200, result)

    return Handler


def serve(session: ReviewSession, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    token = secrets.token_urlsafe(16)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(session, token))
    return server, f"http://127.0.0.1:{server.server_address[1]}/?t={token}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Code an evidence-review CSV in your browser.")
    parser.add_argument("csv", type=Path, help="Review CSV from research_signal_pipeline.review")
    parser.add_argument("--codebook", type=Path, required=True)
    parser.add_argument("--port", type=int, default=0, help="Local port (default: any free port)")
    parser.add_argument("--no-browser", action="store_true", help="Print the link only")
    args = parser.parse_args()
    try:
        session = ReviewSession(args.csv, load_codebook(args.codebook))
    except (ValueError, OSError, csv.Error) as error:
        parser.exit(2, f"{error}\n")
    server, url = serve(session, args.port)
    print(f"Reviewing {args.csv} — open {url}\nEvery save is written to the CSV. Ctrl+C to stop.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Review · __TITLE__</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--muted:#6b6b66;--line:#e4e4df;--accent:#2f5d50;
--accent-soft:#e6efeb;--warn:#9a6b12;--warn-soft:#f6eedc}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif}
header{display:flex;align-items:center;gap:16px;padding:12px 24px;border-bottom:1px solid var(--line);
background:var(--card);position:sticky;top:0;z-index:2}
header b{font-weight:600}.bar{flex:1;height:6px;background:var(--line);border-radius:3px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--accent);transition:width .2s}
.muted{color:var(--muted)}.timer{font-variant-numeric:tabular-nums}
main{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:20px;padding:20px 24px;max-width:1280px;margin:auto}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px}
h1{font-size:20px;line-height:1.3;margin:0 0 8px}a{color:var(--accent)}
.meta{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;font-size:13px;margin-bottom:14px}
.chip{background:var(--bg);border:1px solid var(--line);border-radius:99px;padding:1px 8px;font-size:12px}
pre{white-space:pre-wrap;word-wrap:break-word;font-size:15px;line-height:1.6;font-family:inherit;
margin:0;max-height:calc(100vh - 230px);overflow:auto;background:var(--bg);border-radius:8px;padding:14px}
aside{display:flex;flex-direction:column;gap:12px;position:sticky;top:70px;align-self:start}
.themes{display:flex;flex-direction:column;gap:6px}
.theme{display:flex;gap:10px;text-align:left;width:100%;border:1px solid var(--line);background:var(--card);
border-radius:8px;padding:8px 10px;cursor:pointer;font:inherit;color:inherit}
.theme:hover{border-color:var(--accent)}.theme.on{border-color:var(--accent);background:var(--accent-soft)}
.key{flex:none;width:22px;height:22px;border-radius:5px;background:var(--bg);border:1px solid var(--line);
display:grid;place-items:center;font-size:12px;font-weight:600}
.theme.on .key{background:var(--accent);color:#fff;border-color:var(--accent)}
.code{font-weight:600;font-size:14px}.def{font-size:12px;color:var(--muted);line-height:1.35}
textarea{width:100%;min-height:76px;border:1px solid var(--line);border-radius:8px;padding:8px 10px;
font:inherit;resize:vertical}textarea:focus{outline:2px solid var(--accent-soft);border-color:var(--accent)}
.row{display:flex;gap:8px}button.act{flex:1;border:0;border-radius:8px;padding:10px;font:inherit;
font-weight:600;cursor:pointer}.primary{background:var(--accent);color:#fff}.primary:disabled{opacity:.4;cursor:default}
.ghost{background:var(--bg);color:var(--ink);border:1px solid var(--line)!important}
.status{font-size:12px;padding:2px 8px;border-radius:99px}.s-reviewed{background:var(--accent-soft);color:var(--accent)}
.s-needs_context{background:var(--warn-soft);color:var(--warn)}.s-unreviewed{background:var(--bg);color:var(--muted)}
.hint{font-size:12px;color:var(--muted)}kbd{font:11px ui-monospace,monospace;border:1px solid var(--line);
border-radius:4px;padding:0 4px;background:var(--card)}
.toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:var(--ink);color:#fff;
padding:8px 14px;border-radius:8px;font-size:13px;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.show{opacity:1}.done{max-width:560px;margin:60px auto;text-align:center}
.done h1{font-size:26px}.stats{display:flex;justify-content:center;gap:28px;margin:22px 0}
.stats b{display:block;font-size:26px}
@media (max-width:860px){main{grid-template-columns:1fr}aside{position:static}pre{max-height:none}}
</style></head><body>
<header><b>Evidence review</b><span class="muted" id="file"></span><div class="bar"><i id="bar"></i></div>
<span id="count" class="muted"></span><span class="timer muted" title="Active time on this issue">⏱ <span id="timer">0:00</span></span></header>
<div id="app"></div><div class="toast" id="toast"></div>
<script>
const T=new URLSearchParams(location.search).get('t');
let S=null,i=0,active=0,lastInput=Date.now(),lastTick=Date.now(),draft=null;
const $=id=>document.getElementById(id);
const fmt=s=>{s=Math.round(s);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
function toast(m){const t=$('toast');t.textContent=m;t.classList.add('show');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('show'),1400)}
async function api(path,body){const r=await fetch(path+'?t='+encodeURIComponent(T),body?{method:'POST',
 headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});const d=await r.json();
 if(!r.ok)throw new Error(d.error||'Request failed');return d}
function el(tag,attrs={},...kids){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs)){
 if(k==='class')e.className=v;else if(k.startsWith('on'))e.addEventListener(k.slice(2),v);else e.setAttribute(k,v)}
 for(const k of kids)e.append(k);return e}
['keydown','mousemove','mousedown','scroll','wheel','touchstart'].forEach(ev=>addEventListener(ev,()=>{lastInput=Date.now()},{passive:true}));
setInterval(()=>{const now=Date.now();if(document.visibilityState==='visible'&&document.hasFocus()&&now-lastInput<60000&&draft)
 active+=(now-lastTick)/1000;lastTick=now;if(draft)$('timer').textContent=fmt(draft.seconds+active)},500);
function keyFor(n){const c=S.codebook;const idx=c.findIndex(x=>x.code===n);return n===''?'0':(idx<9?String(idx+1):'')}
function progress(){const done=S.items.filter(x=>x.status!=='unreviewed').length;$('bar').style.width=(100*done/S.items.length)+'%';
 $('count').textContent=done+' / '+S.items.length+' coded'}
async function flush(status){if(!draft)return;const it=S.items[i];const add=Math.min(active,3600);
 const body={issue_id:it.issue_id,status:status||it.status,theme:draft.theme??'',notes:$('notes')?$('notes').value:it.notes,add_seconds:add};
 const r=await api('/api/save',body);active=0;it.status=body.status;it.theme=body.status==='reviewed'?body.theme:'';
 it.notes=body.notes;it.seconds=r.seconds;draft.seconds=r.seconds;progress()}
function render(){progress();const app=$('app');app.replaceChildren();
 if(i>=S.items.length)return renderDone();
 const it=S.items[i];draft={theme:it.status==='reviewed'?it.theme:null,seconds:it.seconds};active=0;lastTick=Date.now();
 const left=el('section',{class:'card'},
  el('div',{class:'meta'},el('span',{class:'status s-'+it.status},it.status.replace('_',' ')),
   el('span',{class:'muted'},'#'+(i+1)+' of '+S.items.length),
   el('a',{href:it.source_url,target:'_blank',rel:'noopener noreferrer'},'Open on GitHub ↗'),
   el('span',{class:'muted'},(it.created_at||'').slice(0,10)),...it.labels.map(l=>el('span',{class:'chip'},l))),
  el('h1',{},it.title),
  it.body?el('pre',{},it.body):el('p',{class:'muted'},it.body===null?'No body text. Open the issue on GitHub if the title is not enough.':'Body not found locally — open the issue on GitHub.'));
 const themes=el('div',{class:'themes'});
 for(const c of S.codebook){const b=el('button',{class:'theme'+(draft.theme===c.code?' on':''),onclick:()=>pick(c.code)},
  el('span',{class:'key'},keyFor(c.code)||'·'),el('span',{},el('div',{class:'code'},c.code===''?'No supported theme':c.code),
  el('div',{class:'def'},c.definition)));b.dataset.code=c.code;themes.append(b)}
 const notes=el('textarea',{id:'notes',placeholder:'Evidence note: which sentence supports this code? (optional)'});notes.value=it.notes;
 const save=el('button',{class:'act primary',id:'save',onclick:()=>next('reviewed')},'Save & next ↵');
 save.disabled=draft.theme===null;
 const right=el('aside',{},el('div',{class:'card'},el('div',{class:'hint',style:'margin-bottom:8px'},'Theme — code what the reporter describes, not the cause you suspect'),themes),
  el('div',{class:'card'},notes,el('div',{class:'row',style:'margin-top:10px'},save,
   el('button',{class:'act ghost',onclick:()=>next('needs_context')},'Needs context')),
   el('div',{class:'hint',style:'margin-top:10px'},'Keys: ',el('kbd',{},'1–9'),' theme · ',el('kbd',{},'0'),' none · ',el('kbd',{},'↵'),' save · ',
   el('kbd',{},'X'),' needs context · ',el('kbd',{},'N'),' note · ',el('kbd',{},'←'),el('kbd',{},'→'),' move · ',el('kbd',{},'Esc'),' leave note')));
 app.append(el('main',{},left,right));$('timer').textContent=fmt(draft.seconds)}
function pick(code){draft.theme=code;document.querySelectorAll('.theme').forEach(b=>b.classList.toggle('on',b.dataset.code===code));$('save').disabled=false}
async function next(status){if(status==='reviewed'&&draft.theme===null)return toast('Pick a theme first');
 try{await flush(status);toast(status==='reviewed'?'Saved':'Marked needs context')}catch(e){return toast(e.message)}
 const after=S.items.findIndex((x,k)=>k>i&&x.status==='unreviewed');i=after>=0?after:S.items.findIndex(x=>x.status==='unreviewed');
 if(i<0)i=S.items.length;render()}
async function go(d){try{await flush()}catch(e){return toast(e.message)}i=Math.max(0,Math.min(S.items.length-1,i+d));render()}
function renderDone(){draft=null;const rev=S.items.filter(x=>x.status==='reviewed');const total=S.items.reduce((a,x)=>a+x.seconds,0);
 const avg=rev.length?rev.reduce((a,x)=>a+x.seconds,0)/rev.length:0;
 $('app').append(el('div',{class:'card done'},el('h1',{},'All issues coded'),el('p',{class:'muted'},'Everything is saved in '+S.file+'.'),
  el('div',{class:'stats'},el('div',{},el('b',{},String(rev.length)),'reviewed'),
   el('div',{},el('b',{},String(S.items.filter(x=>x.status==='needs_context').length)),'need context'),
   el('div',{},el('b',{},fmt(total)),'active time'),el('div',{},el('b',{},Math.round(avg)+'s'),'per reviewed issue')),
  el('button',{class:'act ghost',onclick:()=>{i=0;render()}},'Revisit from the start')))}
addEventListener('keydown',e=>{if(!draft)return;const typing=e.target.tagName==='TEXTAREA';
 if(typing){if(e.key==='Escape')e.target.blur();else if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)){e.preventDefault();next('reviewed')}return}
 if(e.metaKey||e.ctrlKey||e.altKey)return;
 if(/^[0-9]$/.test(e.key)){const c=e.key==='0'?S.codebook.find(x=>x.code===''):S.codebook.filter(x=>x.code)[+e.key-1];if(c)pick(c.code)}
 else if(e.key==='Enter'){e.preventDefault();next('reviewed')}else if(e.key==='x'||e.key==='X')next('needs_context')
 else if(e.key==='n'||e.key==='N'){e.preventDefault();$('notes').focus()}
 else if(e.key==='ArrowRight')go(1);else if(e.key==='ArrowLeft')go(-1)});
addEventListener('pagehide',()=>{if(!draft||active<1)return;const it=S.items[i];navigator.sendBeacon('/api/save?t='+encodeURIComponent(T),
 new Blob([JSON.stringify({issue_id:it.issue_id,status:it.status,theme:it.status==='reviewed'?it.theme:'',notes:$('notes').value,add_seconds:Math.min(active,3600)})],{type:'application/json'}))});
api('/api/state').then(d=>{S=d;$('file').textContent=d.file;const k=S.items.findIndex(x=>x.status==='unreviewed');
 i=k>=0?k:S.items.length;render()}).catch(e=>{$('app').textContent='Could not load: '+e.message});
</script></body></html>
"""


if __name__ == "__main__":
    main()
