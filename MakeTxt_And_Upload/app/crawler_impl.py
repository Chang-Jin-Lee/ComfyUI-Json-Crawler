# -*- coding: utf-8 -*-
import os
import re
import json
import time
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any

import requests
from contextlib import closing

import os as _os_path  # for basename utility

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service

WAIT = 11
CLICK_DELAY = 0.75
API_MODEL = "https://civitai.com/api/v1/models/{id}"
API_MODEL_VERSION = "https://civitai.com/api/v1/model-versions/{vid}"
API_KEY = os.environ.get("CIVITAI_API_KEY") or None
DEFAULT_CHECKPOINT = os.environ.get("DEFAULT_CHECKPOINT", "unholyDesireMixSinister_v50.safetensors")
DEFAULT_LORA_BASE = os.environ.get("DEFAULT_LORA_BASE", "ppw_v8_Illuv1_128.safetensors")
COOKIE_STRING = os.environ.get("CIVITAI_COOKIE") or None
CHECKPOINT_MODE = (os.environ.get("CHECKPOINT_MODE", "fixed") or "fixed").strip().lower()  # 'fixed' | 'scraped'
NEGATIVE_MODE = ((os.environ.get("NEGATIVE_MODE", "false") or "false").strip().lower() in ("1","true","yes","on"))
DL_RETRIES = int(os.environ.get("DL_RETRIES", "3") or "3")
DL_SLEEP = float(os.environ.get("DL_SLEEP", "0.8") or "0.8")

# Output directories
DATA_DIR = Path("/app/data")
MODELS_DIR = DATA_DIR / "models"
LOGS_DIR = DATA_DIR / "logs"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
LORA_LOG_PATH = LOGS_DIR / "lora_download.jsonl"

def set_checkpoint_mode(mode: str) -> None:
    global CHECKPOINT_MODE
    m = (mode or "").strip().lower()
    if m in ("fixed", "scraped"):
        CHECKPOINT_MODE = m

def get_checkpoint_mode() -> str:
    return CHECKPOINT_MODE

def set_negative_mode(flag: bool) -> None:
    global NEGATIVE_MODE
    NEGATIVE_MODE = bool(flag)

def get_negative_mode() -> bool:
    return bool(NEGATIVE_MODE)

PROMPT_CONTAINER_XPATH = "/html/body/div[last()]/div/div/div/div[1]/div[2]"
THUMB_IMG_XPATH_FMT = (
    "/html/body/div[1]/div/div/div/div[1]/div/main/div[2]/div/div[3]/div/div/div[2]/div/div[1]/div/div/div[{idx}]/div/a/div/div/img"
)
THUMB_INFO_BTN_XPATH_FMT = (
    "/html/body/div[1]/div/div/div/div[1]/div/main/div[2]/div/div[3]/div/div/div[2]/div/div[1]/div/div/div[{idx}]/div/div[3]/div/button"
)
NEXT_BTN_XPATH = "/html/body/div[1]/div/div/div/div[1]/div/main/div[2]/div/div[3]/div/div/div[2]/div/div[1]/button[2]"

def w8(drv):
    return WebDriverWait(drv, WAIT)

def safe_click(drv, el):
    drv.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    el.click()

def close_popup_if_any(drv):
    try:
        drv.switch_to.active_element.send_keys("\ue00c")  # ESC
        time.sleep(0.3)
    except Exception:
        pass

def get_prompt_from_popup(drv) -> Optional[str]:
    try:
        pop = w8(drv).until(EC.presence_of_element_located((By.XPATH, PROMPT_CONTAINER_XPATH)))
    except Exception:
        return None
    try:
        txt = pop.get_attribute("innerText") or pop.text or ""
        return " ".join(txt.split())
    except Exception:
        return None

def click_next(drv, times: int = 1):
    for _ in range(times):
        btn = w8(drv).until(EC.element_to_be_clickable((By.XPATH, NEXT_BTN_XPATH)))
        safe_click(drv, btn)
        time.sleep(CLICK_DELAY + 1.0)

def get_chrome_driver() -> webdriver.Chrome:
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1280,1024")
    options.binary_location = "/usr/bin/chromium"
    return webdriver.Chrome(service=Service("/usr/bin/chromedriver"), options=options)

def inject_civitai_cookies_if_any(drv):
    if not COOKIE_STRING:
        return
    try:
        drv.get("https://civitai.com/")
        parts = [p.strip() for p in COOKIE_STRING.split(";") if "=" in p]
        for p in parts:
            try:
                name, value = p.split("=", 1)
                drv.add_cookie({"name": name.strip(), "value": value.strip(), "path": "/"})
            except Exception:
                continue
        drv.get("https://civitai.com/")
    except Exception as e:
        print(f"[Crawler] inject cookies failed: {e}")

def scrape_with_xpath(drv, url: str, max_items: int) -> List[Tuple[str, str]]:
    drv.get(url)
    w8(drv).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    time.sleep(1.0)

    results: List[Tuple[str, str]] = []
    seen_imgs = set()

    base = 1
    while base <= max_items:
        for idx in (base, base + 1):
            if idx > max_items:
                break
            try:
                img_el = drv.find_element(By.XPATH, THUMB_IMG_XPATH_FMT.format(idx=idx))
                img_src = img_el.get_attribute("src") or ""
            except Exception:
                continue
            try:
                info_btn = drv.find_element(By.XPATH, THUMB_INFO_BTN_XPATH_FMT.format(idx=idx))
                w8(drv).until(EC.element_to_be_clickable((By.XPATH, THUMB_INFO_BTN_XPATH_FMT.format(idx=idx))))
                safe_click(drv, info_btn)
                time.sleep(CLICK_DELAY)
            except Exception:
                continue

            prompt = get_prompt_from_popup(drv) or ""
            close_popup_if_any(drv)

            if img_src and img_src not in seen_imgs:
                seen_imgs.add(img_src)
                results.append((img_src, prompt))

        base += 2
        if base <= max_items:
            try:
                click_next(drv, times=2)
            except Exception:
                break
    return results

def _sanitize_filename(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "unnamed")
    base = re.sub(r"_+", "_", base).strip("._-")
    return base or "unnamed"

def extract_model_id(url: str) -> Optional[str]:
    m = re.search(r"/models/(\d+)", url)
    return m.group(1) if m else None

def fetch_model_detail(model_id: str) -> Optional[Dict[str, Any]]:
    try:
        headers = {"Accept": "application/json"}
        if API_KEY:
            headers["Authorization"] = f"Bearer {API_KEY}"
        r = requests.get(API_MODEL.format(id=model_id), timeout=30, headers=headers)
        if r.status_code != 200:
            return None
        return r.json()
    except Exception:
        return None

def fetch_filename_for_version(version_id: str) -> Optional[str]:
    try:
        headers = {"Accept": "application/json"}
        if API_KEY:
            headers["Authorization"] = f"Bearer {API_KEY}"
        r = requests.get(API_MODEL_VERSION.format(vid=version_id), timeout=30, headers=headers)
        if r.status_code != 200:
            return None
        j = r.json()
        files = j.get("files") or []
        if not files:
            return None
        # prefer SafeTensor then others
        def score(f: Dict[str, Any]) -> tuple:
            fmt = (f.get("format") or "").strip()
            return (0 if fmt.lower() == "safetensor" or fmt.lower() == "safetensors" else 1)
        files_sorted = sorted(files, key=score)
        name = files_sorted[0].get("name")
        return name
    except Exception:
        return None

def get_version_download_candidates(version_id: str) -> Optional[Dict[str, Any]]:
    try:
        headers = {"Accept": "application/json"}
        if API_KEY:
            headers["Authorization"] = f"Bearer {API_KEY}"
        r = requests.get(API_MODEL_VERSION.format(vid=version_id), timeout=30, headers=headers)
        if r.status_code != 200:
            return None
        j = r.json()
        files = j.get("files") or []
        if not files:
            return None
        def score(f: Dict[str, Any]) -> tuple:
            fmt = (f.get("format") or "").strip()
            return (0 if fmt.lower() in ("safetensor", "safetensors") else 1)
        files_sorted = sorted(files, key=score)
        f0 = files_sorted[0]
        dl_urls = []
        if f0.get("downloadUrl"):
            dl_urls.append(f0["downloadUrl"])
        if f0.get("id"):
            fid = f0["id"]
            base = f"https://civitai.com/api/download/models/{fid}"
            dl_urls.append(base)
            t = (f0.get("type") or "").strip()
            fmt = (f0.get("format") or "").strip()
            qs = []
            if t:
                qs.append(f"type={t}")
            if fmt:
                qs.append(f"format={fmt}")
            if qs:
                dl_urls.append(base + "?" + "&".join(qs))
        return {
            "filename": f0.get("name") or "model.safetensors",
            "sizeKB": f0.get("sizeKB"),
            "sha256": (f0.get("hashes") or {}).get("SHA256"),
            "urls": dl_urls
        }
    except Exception:
        return None

CHUNK = 1024 * 256

def _cookie_header() -> Optional[str]:
    if not COOKIE_STRING:
        return None
    s = COOKIE_STRING.strip()
    return s if s else None

def _download_with_validation(urls: List[str], dest: Path, expect_sha256: Optional[str] = None, sizeKB: Optional[float] = None) -> Dict[str, Any]:
    rec: Dict[str, Any] = {"ok": False, "filename": dest.name, "reason": None, "status": None}
    try:
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        sess = requests.Session()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
            "Accept": "*/*",
        }
        ck = _cookie_header()
        if ck:
            headers["Cookie"] = ck
        for u in (urls or []):
            for attempt in range(max(1, DL_RETRIES)):
                try:
                    with closing(sess.get(u, stream=True, timeout=60, allow_redirects=True, headers=headers)) as r:
                        rec["status"] = r.status_code
                        if r.status_code in (429, 500, 502, 503, 504):
                            rec["reason"] = f"http_{r.status_code}"
                            time.sleep(DL_SLEEP * (attempt + 1))
                            continue
                        if r.status_code != 200:
                            rec["reason"] = f"http_{r.status_code}"
                            break
                        with open(tmp, "wb") as f:
                            for chunk in r.iter_content(chunk_size=CHUNK):
                                if not chunk:
                                    continue
                                f.write(chunk)
                        # size check (best-effort)
                        if sizeKB:
                            got = tmp.stat().st_size
                            exp = int(float(sizeKB) * 1024)
                            if abs(got - exp) > max(4096, int(0.05 * exp)):  # 5% or 4KB tolerance
                                # don't fail hard; just warn
                                rec["reason"] = "size_mismatch_warn"
                        # sha256 check
                        if expect_sha256:
                            import hashlib
                            h = hashlib.sha256()
                            with open(tmp, "rb") as f:
                                for block in iter(lambda: f.read(1024 * 1024), b""):
                                    h.update(block)
                            if h.hexdigest().lower() != str(expect_sha256).lower():
                                rec["reason"] = "sha_mismatch"
                                tmp.unlink(missing_ok=True)
                                time.sleep(DL_SLEEP * (attempt + 1))
                                continue
                        os.replace(tmp, dest)
                        rec["ok"] = True
                        rec["reason"] = None
                        return rec
                except requests.RequestException as e:
                    rec["reason"] = f"req_err:{type(e).__name__}"
                    time.sleep(DL_SLEEP * (attempt + 1))
                    continue
                except Exception as e:
                    rec["reason"] = f"err:{type(e).__name__}"
                    time.sleep(DL_SLEEP * (attempt + 1))
                    continue
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        return rec
    except Exception as e:
        rec["reason"] = f"fatal:{type(e).__name__}"
        return rec

def _append_lora_log(rec: Dict[str, Any]) -> None:
    try:
        with open(LORA_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass

def pick_latest_file_name(model_json: Dict[str, Any]) -> Optional[str]:
    try:
        versions = model_json.get("modelVersions") or []
        if not versions:
            return None
        versions_sorted = sorted(versions, key=lambda v: (v.get("publishedAt") or v.get("updatedAt") or ""), reverse=True)
        files = (versions_sorted[0].get("files") or [])
        if not files:
            return None
        name = files[0].get("name") or None
        return name
    except Exception:
        return None

def save_prompts_txt(pairs: List[Tuple[str, str]], url: str, out_dir: Path) -> Path:
    slug = url.rstrip("/").split("/")[-1]
    out_path = out_dir / f"civitai_prompts_{_sanitize_filename(slug)}.txt"

    def _clean(s: str) -> str:
        s = (s or "").replace("Show less", "")
        return " ".join(s.split())

    # Build header line (best-effort)
    header_name = None
    mid = extract_model_id(url)
    if mid:
        mj = fetch_model_detail(mid)
        if mj:
            header_name = pick_latest_file_name(mj)
    if not header_name:
        header_name = f"{_sanitize_filename(slug)}.safetensors"

    with open(out_path, "w", encoding="utf-8") as f:
        # Header: similar to original format
        f.write(
            f"name : {header_name} ,steps : 40, cfg : 9.0, sampler : euler_ancestral, "
            f"scheduler : karras, checkpoint : {DEFAULT_CHECKPOINT}, "
            f"lora : {{ {DEFAULT_LORA_BASE} : 0.70, {header_name} : 1.00 }}\n\n"
        )
        f.write("# Civitai URL: " + url + "\n")
        for i, (img_url, prompt) in enumerate(pairs, start=1):
            f.write(f"# {i}. image\n")
            f.write(_clean(prompt) + "\n\n")
    print(f"[Crawler] saved: {out_path}")
    return out_path

def run_crawl_cycle(input_file: Path, out_dir: Path, max_items: int):
    out_dir.mkdir(parents=True, exist_ok=True)
    urls: List[str] = []
    if input_file.exists():
        with open(input_file, "r", encoding="utf-8") as f:
            urls = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
    if not urls:
        return

    try:
        drv = get_chrome_driver()
    except Exception as e:
        print(f"[Crawler] Chrome init failed: {e}")
        return

    try:
        # Optional cookie-based login for R18 visibility
        inject_civitai_cookies_if_any(drv)
        for url in urls:
            try:
                pairs = scrape_with_xpath(drv, url, max_items)
                save_prompts_txt(pairs, url, out_dir)
            except Exception as e:
                print(f"[Crawler] failed url={url}: {e}")
    finally:
        try:
            drv.quit()
        except Exception:
            pass

    # Clear processed
    try:
        input_file.unlink(missing_ok=True)
    except Exception:
        pass

def extract_image_id(url: str) -> Optional[str]:
    m = re.search(r"/images/(\d+)", url)
    return m.group(1) if m else None

def fetch_image_detail(image_id: str) -> Optional[Dict[str, Any]]:
    try:
        headers = {"Accept": "application/json"}
        if API_KEY:
            headers["Authorization"] = f"Bearer {API_KEY}"
        r = requests.get(f"https://civitai.com/api/v1/images/{image_id}", timeout=30, headers=headers)
        if r.status_code != 200:
            return None
        return r.json()
    except Exception:
        return None

def build_header_from_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    # Meta keys vary; use best-effort extraction
    steps = None
    cfg = None
    sampler = None
    scheduler = "karras"
    checkpoint = DEFAULT_CHECKPOINT
    name = None
    loras: List[Tuple[str, float]] = []

    if meta:
        steps = meta.get("steps") or meta.get("Steps") or meta.get("stepsCount")
        cfg = meta.get("cfg") or meta.get("CFG") or meta.get("cfgScale")
        sampler = meta.get("sampler") or meta.get("Sampler")
        name = meta.get("model") or meta.get("Model")
        # loras may appear as list objects or embedded text; skip complex parsing here
    try:
        steps = int(steps) if steps is not None else 40
    except Exception:
        steps = 40
    try:
        cfg = float(cfg) if cfg is not None else 9.0
    except Exception:
        cfg = 9.0
    sampler = (sampler or "euler_ancestral")
    name = (name or "image_model.safetensors")
    return {
        "name": name,
        "steps": steps,
        "cfg": cfg,
        "sampler": sampler,
        "scheduler": scheduler,
        "checkpoint": checkpoint,
        "loras": loras,
    }

def scrape_image_page(drv, url: str) -> Dict[str, Any]:
    drv.get(url)
    w8(drv).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    time.sleep(0.8)
    body = drv.find_element(By.TAG_NAME, "body")
    text = (body.get_attribute("innerText") or body.text or "")

    def rex(pattern, flags=0):
        m = re.search(pattern, text, flags)
        return m.group(1).strip() if m else None

    prompt = None
    negative = None
    # naive extractions; site structure varies
    # Try common labels
    for pat in [r"Prompt\s*[:\uFF1A]\s*(.+?)\n", r"prompt\s*[:\uFF1A]\s*(.+?)\n"]:
        prompt = rex(pat, re.I)
        if prompt:
            break
    for pat in [r"Negative\s*prompt\s*[:\uFF1A]\s*(.+?)\n", r"Negative\s*[:\uFF1A]\s*(.+?)\n"]:
        negative = rex(pat, re.I)
        if negative:
            break

    meta = {}
    # Try to find numbers
    steps = rex(r"Steps\s*[:\uFF1A]\s*(\d+)", re.I)
    cfg = rex(r"(?:CFG|CFG\s*Scale)\s*[:\uFF1A]\s*([\d.]+)", re.I)
    sampler = rex(r"Sampler\s*[:\uFF1A]\s*([^\n]+)", re.I)
    model = rex(r"Model\s*[:\uFF1A]\s*([^\n]+)", re.I)

    if steps: meta["steps"] = steps
    if cfg: meta["cfg"] = cfg
    if sampler: meta["sampler"] = sampler
    if model: meta["model"] = model

    return {"prompt": prompt, "negative": negative, "meta": meta}

def find_generation_text(drv) -> Optional[str]:
    # Try a set of XPaths; return the second <p> text if present, else full text
    xp_list = [
        "/html/body/div[1]/div/div/div[2]/div/div/section/div/div/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[1]/p[2]",
        "/html/body/div[1]/div/div/div[2]/div/div/section/div/div/div/div/div[2]/div[2]/div/div/div/div[3]/div[1]/p[2]",
        "/html/body/div[1]/div/div/div/div[1]/div/main/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[1]/p[2]",
    ]
    for xp in xp_list:
        try:
            el = drv.find_element(By.XPATH, xp)
            t = el.get_attribute("innerText") or el.text or ""
            if t.strip():
                return t
        except Exception:
            continue
    # fallback: whole body
    try:
        body = drv.find_element(By.TAG_NAME, "body")
        t = (body.get_attribute("innerText") or body.text or "").strip()
        return t if t else None
    except Exception:
        return None

def get_text_by_xpath(drv, xpath: str) -> Optional[str]:
    try:
        el = drv.find_element(By.XPATH, xpath)
        # Try to expand within container first
        click_show_more_in(drv, el)
        # JS to clone and remove 'Show more' overlays, then get textContent
        t = drv.execute_script(
            """
            const el = arguments[0].cloneNode(true);
            // remove 'Show more' blocks
            el.querySelectorAll('span').forEach(s => {
              const txt = (s.textContent || '').trim().toLowerCase();
              if (txt === 'show more' || txt === 'show less') {
                s.remove();
              }
            });
            // also remove trailing ellipsis containers if any
            el.querySelectorAll('span').forEach(s => {
              if (s.className && s.className.toString().includes('absolute')) {
                s.remove();
              }
            });
            return el.textContent;
            """,
            el,
        ) or (el.get_attribute("innerText") or el.text or "")
        # normalize whitespace but keep commas
        t = re.sub(r"[ \t]+", " ", t).replace(" ,", ",").strip(" \n\t.,")
        return t if t else None
    except Exception:
        return None

def find_generation_card(drv):
    # find the card that contains "Generation data" header
    xps = [
        "//*[normalize-space()='Generation data']/ancestor::div[contains(@class,'Card-root')][1]",
        "//*[normalize-space()='Generation data']/ancestor::div[contains(@class,'Paper-root')][1]",
        "//*[normalize-space()='Generation data']/ancestor::div[1]/ancestor::div[1]",
    ]
    for xp in xps:
        try:
            return drv.find_element(By.XPATH, xp)
        except Exception:
            continue
    try:
        return drv.find_element(By.TAG_NAME, "body")
    except Exception:
        return None

def extract_section_text_by_label(drv, card, label_text: str) -> Optional[str]:
    if card is None:
        return None
    # Locate the label element (Prompt / Negative prompt)
    lbl = None
    try:
        lbl = card.find_element(By.XPATH, ".//*[self::p or self::div][normalize-space()=$L]", {"L": label_text})
    except Exception:
        try:
            lower = label_text.lower()
            lbl = card.find_element(By.XPATH, ".//*[self::p or self::div][contains(translate(normalize-space(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), $L)]", {"L": lower})
        except Exception:
            lbl = None
    if lbl is None:
        return None
    try:
        container = lbl.find_element(By.XPATH, "./ancestor::div[1]/following-sibling::div[1]")
        click_show_more_in(drv, container)
        t = drv.execute_script(
            """
            const el = arguments[0].cloneNode(true);
            el.querySelectorAll('span').forEach(s => {
              const txt = (s.textContent || '').trim().toLowerCase();
              if (txt === 'show more' || txt === 'show less') s.remove();
              if (s.className && s.className.toString().includes('absolute')) s.remove();
            });
            return el.textContent;
            """,
            container,
        ) or (container.get_attribute("innerText") or container.text or "")
        t = re.sub(r"[ \t]+", " ", t).replace(" ,", ",").strip(" \n\t.,")
        return t if t else None
    except Exception:
        return None

def parse_resources_used_in_card(drv, card) -> Optional[Dict[str, Any]]:
    if card is None:
        return None
    try:
        label = card.find_element(By.XPATH, ".//*[self::p or self::div][normalize-space()='Resources used']")
    except Exception:
        return None
    try:
        container = label.find_element(By.XPATH, "./ancestor::div[1]/following-sibling::div[1]")
    except Exception:
        container = card
    try:
        click_show_more_in(drv, container)
    except Exception:
        pass
    try:
        items = container.find_elements(By.XPATH, ".//ul/li")
    except Exception:
        items = []
    checkpoint_name = None
    loras: List[Tuple[str, float]] = []
    loras_meta: List[Dict[str, Any]] = []
    for li in items:
        try:
            badges = [b.text.strip() for b in li.find_elements(By.XPATH, ".//span[contains(@class,'Badge-label')]")]
            rtype = None
            weight = None
            for b in badges:
                lb = b.lower()
                if "checkpoint" in lb:
                    rtype = "checkpoint"
                elif "lora" in lb:
                    rtype = "lora"
                elif re.fullmatch(r"[0-9.]+", b):
                    try:
                        weight = float(b)
                    except Exception:
                        pass
            href = None
            try:
                a = li.find_element(By.XPATH, ".//a[@href]")
                href = a.get_attribute("href") or a.get_attribute("data-href") or None
            except Exception:
                href = None
            version_id = None
            if href:
                m = re.search(r"modelVersionId=(\d+)", href)
                version_id = m.group(1) if m else None
            fname = None
            if version_id:
                fname = fetch_filename_for_version(version_id)
            title = None
            try:
                title = li.find_element(By.XPATH, ".//p").text.strip()
            except Exception:
                pass
            if rtype == "checkpoint":
                checkpoint_name = fname or title or checkpoint_name
            elif rtype == "lora":
                nm = fname or title
                if nm:
                    wv = (weight if weight is not None else 1.0)
                    loras.append((nm, wv))
                    loras_meta.append({"name": nm, "weight": wv, "version_id": version_id})
        except Exception:
            continue
    if checkpoint_name is None and not loras:
        return None
    # Dedup loras
    seen = set()
    dedup: List[Tuple[str, float]] = []
    for nm, wt in loras:
        key = (nm or "").lower()
        if key in seen:
            continue
        dedup.append((nm, wt))
        seen.add(key)
    return {"checkpoint": checkpoint_name, "loras": dedup, "loras_meta": loras_meta}

def click_show_more_in(drv, root):
    try:
        els = root.find_elements(By.XPATH, ".//*[self::button or self::p or self::div][contains(normalize-space(),'Show') and contains(normalize-space(),'more')]")
        for e in els[:4]:
            try:
                e.click()
                time.sleep(0.2)
            except Exception:
                continue
    except Exception:
        pass

RES_POS_XPATHS = [
    "/html/body/div[1]/div/div/div[2]/div/div/section/div/div/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[4]/div[2]",
    "/html/body/div[1]/div/div/div/div[1]/div/main/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[4]/div[2]",
    "/html/body/div[1]/div/div/div/div[1]/div/main/div/div/div[2]/div[2]/div[1]/div/div/div[5]/div[4]/div[2]",
]
RES_NEG_XPATHS = [
    "/html/body/div[1]/div/div/div[2]/div/div/section/div/div/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[5]/div[2]",
    "/html/body/div[1]/div/div/div/div[1]/div/main/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[5]/div[2]",
    "/html/body/div[1]/div/div/div/div[1]/div/main/div/div/div[2]/div[2]/div[1]/div/div/div[5]/div[5]/div[2]",
]
RES_USED_XPATHS = [
    "/html/body/div[1]/div/div/div[2]/div/div/section/div/div/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[2]",
    "/html/body/div[1]/div/div/div/div[1]/div/main/div/div/div[2]/div[2]/div[1]/div/div/div[4]/div[2]",
    "/html/body/div[1]/div/div/div/div[1]/div/main/div/div/div[2]/div[2]/div[1]/div/div/div[5]/div[2]",
]

def parse_resources_used(drv) -> Dict[str, Any]:
    checkpoint_name = None
    loras: List[Tuple[str, float]] = []
    loras_meta: List[Dict[str, Any]] = []
    for xp in RES_USED_XPATHS:
        try:
            container = drv.find_element(By.XPATH, xp)
        except Exception:
            continue
        # expand hidden items if any
        click_show_more_in(drv, container)
        try:
            items = container.find_elements(By.XPATH, ".//ul/li")
        except Exception:
            items = []
        for li in items:
            try:
                # type badges
                badges = [b.text.strip() for b in li.find_elements(By.XPATH, ".//span[contains(@class,'Badge-label')]")]
                rtype = None
                weight = None
                for b in badges:
                    lb = b.lower()
                    if "checkpoint" in lb:
                        rtype = "checkpoint"
                    elif "lora" in lb:
                        rtype = "lora"
                    elif re.fullmatch(r"[0-9.]+", b):
                        try:
                            weight = float(b)
                        except Exception:
                            pass
                # link
                href = None
                try:
                    a = li.find_element(By.XPATH, ".//a[@href]")
                    href = a.get_attribute("href") or a.get_attribute("data-href") or None
                except Exception:
                    href = None
                version_id = None
                if href:
                    m = re.search(r"modelVersionId=(\d+)", href)
                    version_id = m.group(1) if m else None
                fname = None
                if version_id:
                    fname = fetch_filename_for_version(version_id)
                title = None
                try:
                    title = li.find_element(By.XPATH, ".//p").text.strip()
                except Exception:
                    pass
                if rtype == "checkpoint":
                    checkpoint_name = fname or title or checkpoint_name
                elif rtype == "lora":
                    nm = fname or title
                    if nm:
                        wv = (weight if weight is not None else 1.0)
                        loras.append((nm, wv))
                        loras_meta.append({"name": nm, "weight": wv, "version_id": version_id})
            except Exception:
                continue
        break
    # deduplicate loras by name preserving order
    seen = set()
    dedup: List[Tuple[str, float]] = []
    for nm, wt in loras:
        key = nm.lower()
        if key in seen:
            continue
        dedup.append((nm, wt))
        seen.add(key)
    return {"checkpoint": checkpoint_name, "loras": dedup, "loras_meta": loras_meta}

def parse_generation_text(gen: str) -> Dict[str, Any]:
    # Normalize line endings
    s = (gen or "").replace("\r\n", "\n").replace("\r", "\n")
    # Extract positive and negative blocks
    neg_idx = s.lower().find("negative prompt:")
    pos_text = s[:neg_idx].strip() if neg_idx >= 0 else s.strip()
    neg_text = s[neg_idx + len("negative prompt:"):].strip() if neg_idx >= 0 else None

    # Meta tail after steps/cfg etc. Often after the negative section
    tail = s[neg_idx:] if neg_idx >= 0 else s

    # Extract lora tags from pos_text: <lora:NAME:WEIGHT>
    loras: List[Tuple[str, float]] = []
    def lora_repl(m):
        name = (m.group(1) or "").strip()
        try:
            w = float((m.group(2) or "1").strip())
        except Exception:
            w = 1.0
        if name:
            loras.append((name, w))
        return ""  # remove tag from prompt
    pos_clean = re.sub(r"<lora:\s*([^:>]+)\s*:\s*([0-9.]+)\s*>", lora_repl, pos_text, flags=re.I)
    # Also remove extra double spaces/commas
    pos_clean = re.sub(r"\s+,", ",", pos_clean)
    pos_clean = re.sub(r",\s*,", ", ", pos_clean)
    pos_clean = re.sub(r"\s{2,}", " ", pos_clean).strip(" ,\n\t")

    # Steps
    m = re.search(r"\bSteps\s*[:\uFF1A]\s*(\d+)", tail, re.I)
    steps = int(m.group(1)) if m else 40
    # CFG
    m = re.search(r"\b(?:CFG(?:\s*scale)?|Guidance)\s*[:\uFF1A]\s*([0-9.]+)", tail, re.I)
    try:
        cfg = float(m.group(1)) if m else 9.0
    except Exception:
        cfg = 9.0
    # Sampler
    m = re.search(r"\bSampler\s*[:\uFF1A]\s*([^\n,]+)", tail, re.I)
    sampler = (m.group(1).strip() if m else "euler_ancestral")
    # Scheduler
    m = re.search(r"\bSchedule\s*type\s*[:\uFF1A]\s*([^\n,]+)", tail, re.I)
    scheduler = (m.group(1).strip() if m else "karras")
    # Model / baseModel
    m = re.search(r"\bModel\s*[:\uFF1A]\s*([^\n,]+)", tail, re.I)
    model_name = (m.group(1).strip() if m else None)
    if not model_name:
        m = re.search(r"\bbaseModel\s*[:\uFF1A]\s*([^\n,]+)", tail, re.I)
        model_name = (m.group(1).strip() if m else None)
    if not model_name:
        model_name = "image_model.safetensors"

    return {
        "prompt": pos_clean,
        "negative": neg_text.strip() if neg_text else None,
        "steps": steps,
        "cfg": cfg,
        "sampler": sampler,
        "scheduler": scheduler,
        "model": model_name,
        "loras": loras,
    }

def run_crawl_images_cycle(input_file: Path, out_dir: Path, max_items: int):
    out_dir.mkdir(parents=True, exist_ok=True)
    urls: List[str] = []
    if input_file.exists():
        with open(input_file, "r", encoding="utf-8") as f:
            urls = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
    if not urls:
        return

    try:
        drv = get_chrome_driver()
    except Exception as e:
        print(f"[ImageCrawler] Chrome init failed: {e}")
        return

    try:
        inject_civitai_cookies_if_any(drv)
        for url in urls:
            try:
                # Go to page
                drv.get(url)
                w8(drv).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
                time.sleep(0.6)
                # Attempt to expand "Show more" globally to reveal long texts
                try:
                    body = drv.find_element(By.TAG_NAME, "body")
                    click_show_more_in(drv, body)
                except Exception:
                    pass

                # Prefer text-driven search inside the 'Generation data' card
                prompt = extract_section_text_by_label(drv, find_generation_card(drv), "Prompt")
                negative = extract_section_text_by_label(drv, find_generation_card(drv), "Negative prompt") if get_negative_mode() else None
                # Fallbacks to explicit xpaths
                if not prompt:
                    for xp in RES_POS_XPATHS:
                        prompt = get_text_by_xpath(drv, xp)
                        if prompt:
                            break
                if get_negative_mode() and not negative:
                    for xp in RES_NEG_XPATHS:
                        negative = get_text_by_xpath(drv, xp)
                        if negative:
                            break

                # Resources used -> checkpoint & loras via API filenames
                card = find_generation_card(drv)
                res = parse_resources_used_in_card(drv, card) or parse_resources_used(drv)
                checkpoint_from_res = res.get("checkpoint")
                loras = res.get("loras") or []
                loras_meta = res.get("loras_meta") or []

                # Also collect <lora:...:...> tags inside prompt if present, and strip them
                if prompt:
                    def _lora_collect(m):
                        nm = (m.group(1) or "").strip()
                        try:
                            wt = float((m.group(2) or "1").strip())
                        except Exception:
                            wt = 1.0
                        if nm and all(nm.lower() != x[0].lower() for x in loras):
                            loras.append((nm, wt))
                        return ""  # remove from prompt
                    prompt = re.sub(r"<lora:\s*([^:>]+)\s*:\s*([0-9.]+)\s*>", _lora_collect, prompt, flags=re.I).strip(" ,")

                # Meta fallback (steps/cfg/sampler/scheduler/model)
                parsed_meta = {"steps": 40, "cfg": 9.0, "sampler": "euler_ancestral", "scheduler": "karras", "model": None}
                gtext = find_generation_text(drv)
                if gtext:
                    pm = parse_generation_text(gtext)
                    parsed_meta = {
                        "steps": pm.get("steps") or 40,
                        "cfg": pm.get("cfg") or 9.0,
                        "sampler": pm.get("sampler") or "euler_ancestral",
                        "scheduler": pm.get("scheduler") or "karras",
                        "model": pm.get("model"),
                    }
                    # also merge loras detected in prompt if any
                    for nm, wt in (pm.get("loras") or []):
                        if all(nm.lower() != x[0].lower() for x in loras):
                            loras.append((nm, wt if wt is not None else 1.0))
                    # Clean prompt if not provided
                    if not prompt and pm.get("prompt"):
                        prompt = pm.get("prompt")
                    if not negative and pm.get("negative"):
                        negative = pm.get("negative")

                # ---------- Normalize LoRA filenames and de-duplicate
                def _norm_safetensors(nm: str) -> str:
                    base = _os_path.path.basename(nm or "").strip()
                    base = re.sub(r"[^\w\.\-\+]+", "_", base)
                    if not base.lower().endswith(".safetensors"):
                        base = (base or "model") + ".safetensors"
                    return base
                norm_seen = set()
                norm_loras: List[Tuple[str, float]] = []
                for nm, wt in (loras or []):
                    norm = _norm_safetensors(nm)
                    key = norm.lower().rsplit(".", 1)[0]
                    if key in norm_seen:
                        continue
                    norm_loras.append((norm, wt if wt is not None else 1.0))
                    norm_seen.add(key)
                loras = norm_loras

                header_info = {
                    "name": (parsed_meta.get("model") or checkpoint_from_res or "image_model.safetensors"),
                    "steps": parsed_meta.get("steps") or 40,
                    "cfg": parsed_meta.get("cfg") or 9.0,
                    "sampler": parsed_meta.get("sampler") or "euler_ancestral",
                    "scheduler": parsed_meta.get("scheduler") or "karras",
                    "checkpoint": (checkpoint_from_res if (CHECKPOINT_MODE == "scraped" and checkpoint_from_res) else DEFAULT_CHECKPOINT),
                }

                slug = url.rstrip("/").split("/")[-1]
                out_path = out_dir / f"civitai_prompts_image_{_sanitize_filename(slug)}.txt"
                with open(out_path, "w", encoding="utf-8") as f:
                    # Build lora block: base + detected loras
                    lora_items = [(DEFAULT_LORA_BASE, 0.70)]
                    # prevent base duplicate if same
                    def _key_nm(nm: str) -> str:
                        return (nm.lower().rsplit(".", 1)[0] if nm else "")
                    base_key = _key_nm(DEFAULT_LORA_BASE)
                    for nm, wt in (loras or []):
                        # Avoid duplicates by name
                        if _key_nm(nm) == base_key:
                            continue
                        if all(_key_nm(nm) != _key_nm(x[0]) for x in lora_items):
                            lora_items.append((nm, wt if wt is not None else 1.0))
                    lora_str = ", ".join([f"{n} : {wt:.2f}" for n, wt in lora_items])
                    f.write(
                        f"name : {header_info['name']} ,steps : {header_info['steps']}, cfg : {header_info['cfg']}, "
                        f"sampler : {header_info['sampler']}, scheduler : {header_info['scheduler']}, "
                        f"checkpoint : {header_info['checkpoint']}, "
                        f"lora : {{ {lora_str} }}\n\n"
                    )
                    f.write("# Civitai Image URL: " + url + "\n")
                    if prompt:
                        f.write(prompt + "\n")
                    # optional negative output (commented) controlled by config
                    if negative and get_negative_mode():
                        one_line_neg = re.sub(r"[\r\n]+", " ", negative).strip()
                        if one_line_neg:
                            f.write("\n# negative: " + one_line_neg + "\n")
                print(f"[ImageCrawler] saved: {out_path}")

                # Download LoRAs to models directory (Resources used items only)
                for meta in (loras_meta or []):
                    vid = meta.get("version_id")
                    if not vid:
                        continue
                    info = get_version_download_candidates(vid)
                    if not info or not info.get("urls"):
                        _append_lora_log({"time": time.time(), "url": url, "version_id": vid, "status": "no_urls"})
                        continue
                    filename = info.get("filename") or (meta.get("name") or "model.safetensors")
                    dest = (MODELS_DIR / filename)
                    res = _download_with_validation(info.get("urls"), dest, expect_sha256=info.get("sha256"), sizeKB=info.get("sizeKB"))
                    _append_lora_log({
                        "time": time.time(),
                        "url": url,
                        "version_id": vid,
                        "filename": filename,
                        "status": ("ok" if res.get("ok") else "fail"),
                        "reason": res.get("reason"),
                        "http_status": res.get("status"),
                    })
                    # be gentle to API
                    time.sleep(DL_SLEEP)
            except Exception as e:
                print(f"[ImageCrawler] failed url={url}: {e}")
    finally:
        try:
            drv.quit()
        except Exception:
            pass

    try:
        input_file.unlink(missing_ok=True)
    except Exception:
        pass




