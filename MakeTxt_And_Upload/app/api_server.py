# -*- coding: utf-8 -*-
import os
from pathlib import Path
from flask import Flask, request, jsonify
from app.crawler_impl import set_checkpoint_mode, get_checkpoint_mode, set_negative_mode, get_negative_mode
import json as _json

DATA_DIR = Path("/app/data")
INPUT_FILE = DATA_DIR / "input.txt"
INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
INPUT_IMAGE_FILE = DATA_DIR / "input_image.txt"
INPUT_IMAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR = DATA_DIR / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR = DATA_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
LORA_LOG_PATH = LOGS_DIR / "lora_download.jsonl"

app = Flask(__name__)

@app.get("/")
def index():
    # Simple landing and test form (ASCII-only to avoid encoding issues)
    return (
        """
        <html>
          <head><meta charset="utf-8"><title>MakeTxt_And_Upload</title></head>
          <body style="font-family: sans-serif; max-width: 720px; margin: 2rem auto;">
            <div id="status" style="padding:12px; border:1px solid #ddd; background:#fafafa; margin-bottom:16px">
              <div><b>Queue (models):</b> <span id="q_models">-</span></div>
              <div><b>Queue (images):</b> <span id="q_images">-</span></div>
              <div><b>Outputs total:</b> <span id="out_total">-</span> (<span id="out_models">-</span> models, <span id="out_images">-</span> images)</div>
              <div><b>Last outputs:</b></div>
              <ul id="last_out" style="margin:6px 0 0 16px"></ul>
              <div style="margin-top:8px; padding-top:8px; border-top:1px dashed #ddd">
                <label style="display:flex; align-items:center; gap:8px; cursor:pointer">
                  <input id="use_scraped" type="checkbox"/>
                  <span>Use scraped checkpoint (instead of fixed)</span>
                </label>
                <div style="font-size:12px; color:#666; margin-top:4px">
                  Fixed checkpoint: <code>DEFAULT_CHECKPOINT</code> (docker-compose env)
                </div>
                <label style="display:flex; align-items:center; gap:8px; cursor:pointer; margin-top:8px">
                  <input id="cap_neg" type="checkbox"/>
                  <span>Capture negative (write as commented)</span>
                </label>
              </div>
            </div>
            <h2>MakeTxt_And_Upload</h2>
            <p>This service enqueues URLs, periodically crawls Civitai, writes TXT to <code>/app/data/output</code>,
            and uploads new files to a remote server if size is under 50MB.</p>
            <h3>Test</h3>
            <form id="f">
              <label>URL (e.g. https://civitai.com/models/12345)</label><br/>
              <input id="u" type="text" style="width:100%; padding:8px" placeholder="https://..." />
              <button id="btn" type="submit" style="margin-top:8px">Enqueue</button>
              <span id="spin" style="display:none; margin-left:8px;">?</span>
            </form>
            <pre id="out" style="background:#f7f7f7; padding:12px; margin-top:12px"></pre>

            <h3>Single Image</h3>
            <form id="fimg">
              <label>Image URL (e.g. https://civitai.com/images/123456)</label><br/>
              <input id="ui" type="text" style="width:100%; padding:8px" placeholder="https://..." />
              <button id="btni" type="submit" style="margin-top:8px">Enqueue Image</button>
              <span id="spini" style="display:none; margin-left:8px;">?</span>
            </form>
            <pre id="outi" style="background:#f7f7f7; padding:12px; margin-top:12px"></pre>
            <script>
            async function refreshStatus() {
              try {
                const r = await fetch('/status');
                const j = await r.json();
                document.getElementById('q_models').textContent = j.pending_models;
                document.getElementById('q_images').textContent = j.pending_images;
                document.getElementById('out_total').textContent = j.outputs_total;
                document.getElementById('out_models').textContent = j.outputs_models;
                document.getElementById('out_images').textContent = j.outputs_images;
                const ul = document.getElementById('last_out');
                ul.innerHTML = '';
                (j.last_outputs || []).forEach(name => {
                  const li = document.createElement('li');
                  li.textContent = name;
                  ul.appendChild(li);
                });
              } catch (e) {
                // ignore
              }
            }
            async function refreshConfig() {
              try {
                const r = await fetch('/config');
                const j = await r.json();
                document.getElementById('use_scraped').checked = (j.checkpoint_mode === 'scraped');
                document.getElementById('cap_neg').checked = !!j.negative_mode;
              } catch (e) {}
            }
            const f = document.getElementById('f');
            const u = document.getElementById('u');
            const out = document.getElementById('out');
            const btn = document.getElementById('btn');
            const spin = document.getElementById('spin');

            const fi = document.getElementById('fimg');
            const ui = document.getElementById('ui');
            const outi = document.getElementById('outi');
            const btni = document.getElementById('btni');
            const spini = document.getElementById('spini');

            refreshStatus();
            refreshConfig();
            setInterval(refreshStatus, 2000);
            async function refreshLoraLog() {
              try {
                const r = await fetch('/logs/lora?limit=20');
                const j = await r.json();
                const ul = document.getElementById('lora_log');
                ul.innerHTML='';
                (j.items || []).forEach(it => {
                  const li = document.createElement('li');
                  li.textContent = `[${it.status||'-'}] ${it.filename||''} (ver:${it.version_id||'-'})`;
                  ul.appendChild(li);
                });
              } catch (e) {}
            }
            refreshLoraLog();
            setInterval(refreshLoraLog, 3000);

            document.getElementById('use_scraped').addEventListener('change', async (e) => {
              const mode = e.target.checked ? 'scraped' : 'fixed';
              try {
                await fetch('/config', {
                  method: 'POST',
                  headers: {'Content-Type': 'application/json'},
                  body: JSON.stringify({ checkpoint_mode: mode })
                });
              } catch (err) {}
            });

            document.getElementById('cap_neg').addEventListener('change', async (e) => {
              const flag = !!e.target.checked;
              try {
                await fetch('/config', {
                  method: 'POST',
                  headers: {'Content-Type': 'application/json'},
                  body: JSON.stringify({ negative_mode: flag })
                });
              } catch (err) {}
            });

            f.addEventListener('submit', async (e) => {
              e.preventDefault();
              out.textContent = 'requesting...';
              btn.disabled = true;
              spin.style.display = 'inline-block';
              try {
                const r = await fetch('/enqueue', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ url: u.value })
                });
                const j = await r.json();
                out.textContent = JSON.stringify(j, null, 2);
                refreshStatus();
              } catch (err) {
                out.textContent = String(err);
              } finally {
                btn.disabled = false;
                spin.style.display = 'none';
              }
            });

            fi.addEventListener('submit', async (e) => {
              e.preventDefault();
              outi.textContent = 'requesting...';
              btni.disabled = true;
              spini.style.display = 'inline-block';
              try {
                const r = await fetch('/enqueue_image', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ url: ui.value })
                });
                const j = await r.json();
                outi.textContent = JSON.stringify(j, null, 2);
                refreshStatus();
              } catch (err) {
                outi.textContent = String(err);
              } finally {
                btni.disabled = false;
                spini.style.display = 'none';
              }
            });
            </script>
            <p style="margin-top:24px">API: <code>POST /enqueue</code> body: { "urls": ["https://..."] } or { "url": "https://..." }</p>
            <p>API (image): <code>POST /enqueue_image</code> body: { "urls": ["https://..."] } or { "url": "https://..." }</p>
            <p>Health: <code>GET /health</code></p>
            <div style="margin-top:12px; padding:8px; border:1px solid #eee">
              <b>Last LoRA downloads</b>
              <ul id="lora_log" style="margin:6px 0 0 16px"></ul>
            </div>
          </body>
        </html>
        """,
        200,
        {"Content-Type": "text/html; charset=utf-8"},
    )

@app.get("/health")
def health():
    return jsonify({"ok": True})

def _count_file_lines(p: Path) -> int:
    try:
        with open(p, "r", encoding="utf-8") as f:
            return sum(1 for ln in f if ln.strip() and not ln.strip().startswith("#"))
    except Exception:
        return 0

def _scan_outputs():
    try:
        files = sorted([x.name for x in OUTPUT_DIR.glob("civitai_prompts*.txt")], reverse=True)
        total = len(files)
        models = len([x for x in files if x.startswith("civitai_prompts_") and not x.startswith("civitai_prompts_image_")])
        images = len([x for x in files if x.startswith("civitai_prompts_image_")])
        return total, models, images, files[:10]
    except Exception:
        return 0, 0, 0, []

@app.get("/status")
def status():
    pending_models = _count_file_lines(INPUT_FILE)
    pending_images = _count_file_lines(INPUT_IMAGE_FILE)
    total, models, images, last = _scan_outputs()
    return jsonify({
        "pending_models": pending_models,
        "pending_images": pending_images,
        "outputs_total": total,
        "outputs_models": models,
        "outputs_images": images,
        "last_outputs": last,
    })

@app.get("/config")
def get_config():
    return jsonify({"checkpoint_mode": get_checkpoint_mode(), "negative_mode": get_negative_mode()})

@app.post("/config")
def set_config():
    data = request.get_json(silent=True) or {}
    mode = (data.get("checkpoint_mode") or "").strip().lower()
    neg_flag = data.get("negative_mode")
    if mode:
        if mode not in ("fixed", "scraped"):
            return jsonify({"ok": False, "error": "checkpoint_mode must be 'fixed' or 'scraped'"}), 400
        set_checkpoint_mode(mode)
    if neg_flag is not None:
        set_negative_mode(bool(neg_flag))
    return jsonify({"ok": True, "checkpoint_mode": get_checkpoint_mode(), "negative_mode": get_negative_mode()})

@app.post("/enqueue")
def enqueue():
    data = request.get_json(silent=True) or {}
    urls = data.get("urls")
    url = data.get("url")
    if url and not urls:
        urls = [url]
    if not urls or not isinstance(urls, list):
        return jsonify({"ok": False, "error": "url(s) required"}), 400
    added = 0
    existing = set()
    if INPUT_FILE.exists():
        with open(INPUT_FILE, "r", encoding="utf-8") as f:
            existing = {ln.strip() for ln in f if ln.strip()}
    with open(INPUT_FILE, "a", encoding="utf-8") as f:
        for u in urls:
            s = (u or "").strip()
            if not s or s in existing:
                continue
            f.write(s + "\n")
            added += 1
    return jsonify({"ok": True, "added": added})

@app.post("/enqueue_image")
def enqueue_image():
    data = request.get_json(silent=True) or {}
    urls = data.get("urls")
    url = data.get("url")
    if url and not urls:
        urls = [url]
    if not urls or not isinstance(urls, list):
        return jsonify({"ok": False, "error": "url(s) required"}), 400
    added = 0
    existing = set()
    if INPUT_IMAGE_FILE.exists():
        with open(INPUT_IMAGE_FILE, "r", encoding="utf-8") as f:
            existing = {ln.strip() for ln in f if ln.strip()}
    with open(INPUT_IMAGE_FILE, "a", encoding="utf-8") as f:
        for u in urls:
            s = (u or "").strip()
            if not s or s in existing:
                continue
            f.write(s + "\n")
            added += 1
    return jsonify({"ok": True, "added": added})

@app.get("/logs/lora")
def logs_lora():
    limit = 50
    try:
        q = int(request.args.get("limit", "50"))
        if 1 <= q <= 500:
            limit = q
    except Exception:
        pass
    rows = []
    try:
        lp = OUTPUT_DIR.parent / "logs" / "lora_download.jsonl"
        if lp.exists():
            with open(lp, "r", encoding="utf-8") as f:
                lines = f.readlines()
            for ln in lines[-limit:]:
                try:
                    rows.append(_json.loads(ln))
                except Exception:
                    continue
    except Exception:
        rows = []
    return jsonify({"items": rows})
def run():
    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT", "8080"))
    app.run(host=host, port=port, debug=False)




