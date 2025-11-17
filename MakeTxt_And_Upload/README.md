## MakeTxt_And_Upload

URL을 던지면 Civitai에서 프롬프트를 크롤링해 TXT로 저장하고, 지정한 폴더를 감시하여 50MB 이하의 파일만 원격 서버(SFTP)로 업로드하는 도커 패키지입니다.

### 구성
- `app/api_server.py`: HTTP API (`POST /enqueue`)로 URL 큐에 추가
- `app/crawler.py`: 큐의 URL을 주기적으로 처리, `data/output`에 TXT 저장
- `app/uploader.py`: `data/output` 폴더 감시 후 50MB 이하 파일만 업로드(SFTP)
- `app/crawler_impl.py`: Selenium + Chromium headless로 실제 크롤링 수행

### 빠른 시작
1) SSH 키 배치 (업로드용)
```
MakeTxt_And_Upload/
  data/
    ssh/
      id_ed25519        # 개인키 (권한 600)
```

2) (선택) 환경변수 편집: `docker-compose.yml`
```yaml
    environment:
      - WATCH_PATH=/app/data/output
      - REMOTE_HOST=example.com
      - REMOTE_PORT=22
      - REMOTE_USER=user
      - REMOTE_PATH=/remote/upload/path
      - SSH_KEY_PATH=/app/data/ssh/id_ed25519
      - UPLOAD_MAX_BYTES=52428800   # 50MB
      - CRAWL_INTERVAL=60           # 크롤링 주기(초)
      - CRAWL_MAX_ITEMS=20          # 썸네일 최대 처리 개수
      - API_HOST=0.0.0.0
      - API_PORT=8080
      - CHECKPOINT_MODE=fixed       # 또는 scraped (리소스의 체크포인트 사용)
      - DEFAULT_CHECKPOINT=unholyDesireMixSinister_v50.safetensors
      - DEFAULT_LORA_BASE=ppw_v8_Illuv1_128.safetensors
```

3) 실행 (Windows 1-클릭)

더블클릭: `run.bat` (또는 `run.ps1`을 우클릭 → PowerShell로 실행)
```bash
docker compose up -d --build
```

### 사용법
- HTTP로 URL 추가:
```bash
curl -X POST http://localhost:8080/enqueue \
  -H "Content-Type: application/json" \
  -d '{"urls": ["https://civitai.com/models/12345"]}'
```
- 결과 파일 위치: `MakeTxt_And_Upload/data/output/*.txt`
- 업로드: 새 파일 생성 시 50MB 이하만 자동 업로드(SFTP)

### 디렉터리
- `data/input.txt`: API/디스코드에서 추가된 URL 큐
- `data/output/`: 크롤링 결과 TXT 저장 및 업로드 감시 폴더
- `data/ssh/id_ed25519`: SSH 개인키

### 참고 코드
- 원본 로직은 다음을 참고해 단순화/도커화했습니다:
  - `Crawler/civitai_crawl_prompts_and_lora.py`
  - `window_server/cron_server.ps1` (폴더 감시/업로드 아이디어)
  - `Crawler/discord_input_bridge.py` (참고만, 본 패키지에는 미포함)

### 배포 아이디어(선택)
- Docker Hub/ GHCR 이미지로 공개 배포 시 (예: `ghcr.io/yourname/maketxt_and_upload:latest`):
```bash
docker run -d --name maketxt_and_upload ^
  -p 8080:8080 ^
  -v "%cd%\data":/app/data ^
  -e WATCH_PATH=/app/data/output ^
  -e REMOTE_HOST=example.com -e REMOTE_PORT=22 -e REMOTE_USER=user ^
  -e REMOTE_PATH=/remote/upload/path -e SSH_KEY_PATH=/app/data/ssh/id_ed25519 ^
  -e UPLOAD_MAX_BYTES=52428800 ^
  ghcr.io/yourname/maketxt_and_upload:latest
```

### 주의
- 헤드리스 크롬(Chromium)을 사용하므로 약간의 리소스 사용이 있습니다.
- SFTP 업로드 실패 시 콘솔 로그로만 남깁니다.


