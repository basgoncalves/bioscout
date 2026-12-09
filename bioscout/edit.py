"""bioscout edit <file> (2026-12-08): edit a text file (session.yaml, setup .xml, settings ...) in a small window.

A local page opens in the browser (the same way BioScout Live does; the desktop GUI was removed in Oct 2026, so
there is no Tk window). Buttons: Save (writes the file, the old one kept as <file>.bak) and Save copy (a new file
next to it). YAML / XML / JSON are parsed before saving: a broken file is refused with the parser's message.
Ctrl+S saves. The server stops when the page is closed (or Ctrl+C in the terminal).

    bioscout edit example_data/charite/setupFiles/engines01.yaml
"""
import json
import os
import shutil
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs


def _check(path, text):
    """None if the text parses for its extension, else the parser's message."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in (".yaml", ".yml"):
            import yaml
            yaml.safe_load(text)
        elif ext in (".xml", ".osim"):
            import xml.etree.ElementTree as ET
            ET.fromstring(text.encode("utf-8"))
        elif ext == ".json":
            json.loads(text)
    except Exception as e:                                       # noqa: BLE001
        return f"{type(e).__name__}: {e}"
    return None


def _copy_name(path):
    stem, ext = os.path.splitext(path)
    k = 1
    while os.path.exists(f"{stem}_copy{'' if k == 1 else k}{ext}"):
        k += 1
    return f"{stem}_copy{'' if k == 1 else k}{ext}"


PAGE = r"""<!doctype html><html lang="en" data-theme="dark"><head><meta charset="utf-8"><title>edit · __NAME__</title>
<style>
:root{--bg:#f6f7f9;--fg:#1d1f24;--card:#fff;--line:#d5d8de;--mute:#6b7080;--btn:#eef0f3}
html[data-theme=dark]{--bg:#16181d;--fg:#e4e6eb;--card:#1f2228;--line:#353a44;--mute:#9aa0aa;--btn:#2a2e36}
body{margin:0;height:100vh;display:flex;flex-direction:column;background:var(--bg);color:var(--fg);font:13px system-ui,Segoe UI,sans-serif}
header{display:flex;gap:8px;align-items:center;padding:6px 12px;border-bottom:1px solid var(--line)}
header b{font-size:14px}.p{color:var(--mute);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:55vw}
button{font:inherit;background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
button:hover{border-color:#4c9be8}#msg{margin-left:8px;color:var(--mute)}#msg.err{color:#e05252}#msg.ok{color:#52c98b}
textarea{flex:1;margin:0;border:0;padding:10px 14px;resize:none;outline:none;background:var(--card);color:var(--fg);
 font:13px/1.45 Consolas,"Cascadia Mono",monospace;tab-size:2;white-space:pre}
</style></head><body>
<header><b>bioscout edit</b><span class="p" title="__PATH__">__PATH__</span><span style="flex:1"></span>
<button id="save" title="Save (Ctrl+S); the old file is kept as .bak">💾 Save</button>
<button id="copy" title="Save as a new file next to this one">📄 Save copy</button>
<button id="theme" title="light / dark">🌙</button><span id="msg"></span></header>
<textarea id="t" spellcheck="false"></textarea>
<script>
const t=document.getElementById("t"),msg=document.getElementById("msg");let saved="";
const say=(s,c)=>{msg.textContent=s;msg.className=c||"";};
fetch("/text").then(r=>r.json()).then(d=>{t.value=saved=d.text;say(d.lines+" lines");});
t.addEventListener("keydown",e=>{if(e.key==="Tab"){e.preventDefault();const s=t.selectionStart;t.setRangeText("  ",s,t.selectionEnd,"end");}});
t.addEventListener("input",()=>say(t.value===saved?"":"● unsaved"));
async function save(asCopy){
  let name="";if(asCopy){name=prompt("Save a copy as (file name, same folder):",DEF);if(!name)return;}
  const r=await (await fetch("/save",{method:"POST",body:JSON.stringify({text:t.value,copy:asCopy,name})})).json();
  if(r.error)say("not saved -- "+r.error,"err");else{if(!asCopy)saved=t.value;say("saved "+r.path,"ok");}}
const DEF=__DEFCOPY__;
document.getElementById("save").onclick=()=>save(false);document.getElementById("copy").onclick=()=>save(true);
document.addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key==="s"){e.preventDefault();save(false);}});
const th=document.getElementById("theme");let dark=true;try{dark=localStorage.getItem("bs_edit_theme")!=="light";}catch(e){}
const app=()=>{document.documentElement.dataset.theme=dark?"dark":"light";th.textContent=dark?"☀️":"🌙";};app();
th.onclick=()=>{dark=!dark;try{localStorage.setItem("bs_edit_theme",dark?"dark":"light");}catch(e){}app();};
window.addEventListener("beforeunload",e=>{if(t.value!==saved){e.preventDefault();e.returnValue="";}});
setInterval(()=>fetch("/alive").catch(()=>{}),2000);
</script></body></html>"""


def edit(path, port=0, open_browser=True):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        open(path, "a", encoding="utf-8").close()                # a new file: start empty
    last = [time.time()]

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype="application/json"):
            b = body.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def do_GET(self):
            u = urlparse(self.path).path
            last[0] = time.time()
            if u == "/text":
                txt = open(path, encoding="utf-8", errors="replace").read()
                return self._send(json.dumps({"text": txt, "lines": txt.count("\n") + 1}))
            if u == "/alive":
                return self._send("{}")
            page = (PAGE.replace("__NAME__", os.path.basename(path)).replace("__PATH__", path.replace("&", "&amp;").replace("<", "&lt;"))
                    .replace("__DEFCOPY__", json.dumps(os.path.basename(_copy_name(path)))))
            return self._send(page, "text/html")

        def do_POST(self):
            last[0] = time.time()
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            text = d.get("text", "")
            dst = path
            if d.get("copy"):
                name = os.path.basename(str(d.get("name") or "")).strip()
                if not name:
                    return self._send(json.dumps({"error": "no file name"}))
                dst = os.path.join(os.path.dirname(path), name)
                if os.path.exists(dst):
                    return self._send(json.dumps({"error": f"{name} already exists"}))
            err = _check(dst, text)
            if err:
                return self._send(json.dumps({"error": err}))
            if dst == path and os.path.isfile(path):
                shutil.copy2(path, path + ".bak")
            with open(dst, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            print(f"[edit] saved {dst}")
            return self._send(json.dumps({"path": dst}))

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"[edit] {path}\n[edit] {url}  (closes when the page is closed; Ctrl+C to stop)")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if open_browser:
        try:                                                     # a small app-like window where Chrome / Edge allow it
            import subprocess
            for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
                if os.path.isfile(exe):
                    subprocess.Popen([exe, f"--app={url}", "--window-size=1000,800"])
                    break
            else:
                webbrowser.open(url)
        except Exception:                                        # noqa: BLE001
            webbrowser.open(url)
    try:
        while time.time() - last[0] < 15:                        # the page pings every 2 s
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    srv.shutdown()
    print("[edit] closed")
    return 0
