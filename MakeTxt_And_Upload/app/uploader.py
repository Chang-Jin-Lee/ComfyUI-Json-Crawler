import os
import time
from pathlib import Path
import threading
import paramiko
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

WATCH_PATH = Path(os.environ.get("WATCH_PATH", "/app/data/output"))
REMOTE_HOST = os.environ.get("REMOTE_HOST", "example.com")
REMOTE_PORT = int(os.environ.get("REMOTE_PORT", "22"))
REMOTE_USER = os.environ.get("REMOTE_USER", "user")
REMOTE_PATH = os.environ.get("REMOTE_PATH", "/remote/upload/path")
SSH_KEY_PATH = Path(os.environ.get("SSH_KEY_PATH", "/app/data/ssh/id_ed25519"))
UPLOAD_MAX_BYTES = int(os.environ.get("UPLOAD_MAX_BYTES", str(50 * 1024 * 1024)))

def sftp_upload(local_path: Path, remote_dir: str):
    key = None
    try:
        key = paramiko.Ed25519Key.from_private_key_file(str(SSH_KEY_PATH))
    except Exception:
        try:
            key = paramiko.RSAKey.from_private_key_file(str(SSH_KEY_PATH))
        except Exception as e:
            raise RuntimeError(f"SSH key load failed: {e}")

    transport = paramiko.Transport((REMOTE_HOST, REMOTE_PORT))
    transport.connect(username=REMOTE_USER, pkey=key)
    sftp = paramiko.SFTPClient.from_transport(transport)
    try:
        # Ensure remote_dir exists
        parts = remote_dir.strip("/").split("/")
        cur = ""
        for p in parts:
            cur += "/" + p
            try:
                sftp.listdir(cur)
            except IOError:
                try:
                    sftp.mkdir(cur)
                except Exception:
                    pass
        remote_path = remote_dir.rstrip("/") + "/" + local_path.name
        sftp.put(str(local_path), remote_path)
        print(f"[Uploader] uploaded: {local_path} -> {remote_path}")
    finally:
        sftp.close()
        transport.close()

class NewFileHandler(FileSystemEventHandler):
    def on_created(self, event):
        if event.is_directory:
            return
        path = Path(event.src_path)
        # Wait until file is ready
        for _ in range(20):
            try:
                size = path.stat().st_size
                time.sleep(0.25)
                size2 = path.stat().st_size
                if size2 == size:
                    break
            except Exception:
                time.sleep(0.25)
        try:
            size = path.stat().st_size
            if size > UPLOAD_MAX_BYTES:
                print(f"[Uploader] skip (too large): {path.name} size={size}")
                return
            sftp_upload(path, REMOTE_PATH)
        except Exception as e:
            print(f"[Uploader] upload failed: {e}")

def start_watcher_thread():
    WATCH_PATH.mkdir(parents=True, exist_ok=True)
    handler = NewFileHandler()
    observer = Observer()
    observer.schedule(handler, str(WATCH_PATH), recursive=False)
    observer.start()

    def loop():
        try:
            while True:
                time.sleep(1.0)
        finally:
            observer.stop()
            observer.join()

    t = threading.Thread(target=loop, name="uploader", daemon=True)
    t.start()
    return t




