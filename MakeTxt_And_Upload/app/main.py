import os
import threading
import time

from app import api_server
from app.uploader import start_watcher_thread
from app.crawler import start_crawler_thread
from app.crawler import start_image_crawler_thread


def main():
    # Start uploader (always on)
    uploader_thread = start_watcher_thread()

    # Start crawler loop
    crawler_thread = start_crawler_thread()
    image_crawler_thread = start_image_crawler_thread()

    # Start API server (blocking)
    api_server.run()

    # Join threads on exit
    crawler_thread.join()
    image_crawler_thread.join()
    uploader_thread.join()


if __name__ == "__main__":
    main()


