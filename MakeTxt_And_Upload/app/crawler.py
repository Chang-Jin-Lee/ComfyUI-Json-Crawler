import os
import time
from pathlib import Path
from typing import Optional

from app.crawler_impl import run_crawl_cycle
from app.crawler_impl import run_crawl_images_cycle

DATA_DIR = Path("/app/data")
INPUT_FILE = DATA_DIR / "input.txt"
OUTPUT_DIR = DATA_DIR / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
INPUT_IMAGE_FILE = DATA_DIR / "input_image.txt"

def start_crawler_thread():
    import threading

    interval = float(os.environ.get("CRAWL_INTERVAL", "60"))
    max_items = int(os.environ.get("CRAWL_MAX_ITEMS", "20"))

    def loop():
        while True:
            try:
                run_crawl_cycle(INPUT_FILE, OUTPUT_DIR, max_items)
            except Exception as e:
                print(f"[Crawler] cycle error: {e}")
            time.sleep(max(1.0, interval))

    t = threading.Thread(target=loop, name="crawler", daemon=True)
    t.start()
    return t

def start_image_crawler_thread():
    import threading

    interval = float(os.environ.get("CRAWL_INTERVAL", "60"))
    max_items = 1  # single image

    def loop():
        while True:
            try:
                run_crawl_images_cycle(INPUT_IMAGE_FILE, OUTPUT_DIR, max_items)
            except Exception as e:
                print(f"[ImageCrawler] cycle error: {e}")
            time.sleep(max(1.0, interval))

    t = threading.Thread(target=loop, name="image_crawler", daemon=True)
    t.start()
    return t




