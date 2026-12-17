"""Read-only local forecast monitor. Uses only the Python standard library."""
import argparse
import csv
import json
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1] / "data/predictions/open_10d"


def rows(folder, file):
    path = folder / file
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def table(data, fields):
    if not data:
        return "<p>No observations available for this run.</p>"
    def fmt(value):
        try:
            return f"{float(value):,.2f}"
        except (ValueError, TypeError):
            return escape(str(value or ""))
    return ("<div><table><tr>" + "".join("<th>"+escape(k.replace("_"," "))+"</th>" for k in fields)
            + "</tr>" + "".join("<tr>"+"".join("<td>"+fmt(r.get(k))+"</td>" for k in fields)
                                 +"</tr>" for r in data)+"</table></div>")


def render(requested):
    runs = {}
    for folder in sorted(ROOT.glob("gold_open_*"),reverse=True):
        if folder.is_dir():
            try:
                runs[folder.name] = json.loads((folder/"metadata.json").read_text(encoding="utf-8"))
            except (FileNotFoundError, ValueError):
                runs[folder.name] = {"status":"Unconfirmed"}
    body = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
    <title>Gold forecast monitor</title><style>body{font:16px system-ui;background:#faf9f5;color:#182c35;max-width:1200px;margin:auto;padding:2rem}
    h1{font-size:2.4rem}h2{margin-top:2rem}div{overflow:auto}table{border-collapse:collapse;background:white;width:100%}
    th,td{padding:.55rem;border-bottom:1px solid #ddd;text-align:left}th{background:#183844;color:white}select{max-width:100%;padding:.6rem}</style>
    <h1>Gold forecast monitor</h1>"""
    if not runs:
        return body+"<p>Waiting for the first forecast.</p>"
    selected = requested if requested in runs else next((k for k,v in runs.items() if v.get("status")=="completed"),next(iter(runs)))
    meta = runs[selected]
    folder = ROOT/selected
    body += '<form><label>Forecast run <select name="run" onchange="this.form.submit()">'
    for key,value in runs.items():
        body += '<option '+('selected ' if key==selected else '')+'value="'+escape(key)+'">'+escape(key+" / "+value.get("status","unknown"))+'</option>'
    body += '</select></label> <button>View</button></form>'
    body += table([meta],["status","as_of_date","selected_model","duration_seconds","peak_rss_mb"])
    realized = rows(folder,"realized.csv")
    if realized:
        rmse = (sum(float(r["error"])**2 for r in realized)/len(realized))**.5
        body += f"<p>Realized RMSE {rmse:,.2f} USD/oz across {len(realized)}/10 sessions.</p>"
    for title,file,fields in [
        ("Ten-session outlook · USD/oz","open_predictions.csv",["forecast_date","reference_close","predicted_open","predicted_change_pct","forecast_direction","lower_80","upper_80"]),
        ("Realized performance","realized.csv",["forecast_step","date","predicted_open","gold_open","absolute_error","direction_correct"]),
        ("Rolling validation","leaderboard.csv",["model","cv_rmse","cv_mae","cv_mape","cv_direction_accuracy"]),
        ("Model explanations","open_predictions.csv",["forecast_step","explanation_method","top_reason_1","top_reason_2","top_reason_3"])]:
        body += "<h2>"+title+"</h2>"+table(rows(folder,file),fields)
    return body


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/":
            return self.send_error(404)
        payload = render(parse_qs(url.query).get("run",[""])[0]).encode()
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8501)
    args = parser.parse_args()
    ThreadingHTTPServer((args.host,args.port),Handler).serve_forever()
