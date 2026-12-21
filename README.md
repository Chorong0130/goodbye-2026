# 굿바이 2026 · 웰컴 2027 🎆

2027년 1월 1일 0시에 열리는 **개인용 연말 타임캡슐(롤링페이퍼)**.
친구들은 가입 없이 링크에 들어와 별·불꽃·소원등 모양의 한마디를 최대 500자까지 담아 주고,
타임캡슐 주인은 2027년 1월 1일 0시(한국시간)가 되어야 그 안에 담긴 메시지를 열어 볼 수 있습니다.

- 프론트엔드: 외부 라이브러리 없는 **단일 HTML 파일** (HTML + CSS + Vanilla JS + Canvas/SVG) + **PWA**(manifest·Service Worker·아이콘)
- 백엔드: **Python 표준 라이브러리** 기반 경량 HTTP 서버 + `cryptography` 기반 **Web Push(VAPID, RFC 8291 / RFC 8292)** 발송
- 배포 형태: 정적 프론트엔드(Cloudflare Pages `https://goodbye2026-2027.pages.dev`) + 자체 서버의 API(Cloudflare Quick Tunnel)

---

## ✨ 주요 기능

| 기능 | 설명 |
| --- | --- |
| **개인 타임캡슐 가입 · 로그인** | 아이디와 비밀번호만으로 가입하면 나만의 타임캡슐과 공유 링크가 바로 만들어집니다. 이메일·전화번호 등 개인정보는 받지 않습니다. |
| **무가입 한마디 담기** | 링크를 받은 친구는 회원가입 없이 닉네임과 한마디(최대 500자)를 적고, 8가지 별빛 모양(별·불꽃·소원등·달·별똥별·반짝임·선물·캡슐)과 8가지 색(골드·샴페인·앰버·코랄·로즈·라벤더·스카이·민트) 중 하나를 골라 담을 수 있습니다. |
| **2027-01-01 00:00 서버 측 타임캡슐 잠금** | 공개 시각(`2027-01-01T00:00:00+09:00`) 전에는 **주인에게도** 메시지 본문이 내려가지 않습니다. 응답 JSON에 `message` 필드 자체가 빠지고, 공개 시각 이후 **그 타임캡슐의 주인 세션**에만 본문이 반환됩니다. (화면 숨김 같은 클라이언트 필터가 아니라 서버가 강제) |
| **PWA (홈 화면에 추가)** | `manifest.json`·`sw.js`·아이콘 192/512·apple-touch-icon을 제공합니다. Android Chrome은 설치 배너/홈 화면 추가, iOS Safari는 **공유 → 홈 화면에 추가**로 설치해 앱처럼 쓸 수 있습니다. |
| **Web Push 알림 (VAPID)** | 타임캡슐 주인이 로그인해 `🔔 알림 켜기`를 누르면 브라우저가 Push 구독을 만들고 서버(`POST /api/xmas/push/subscribe`)가 주인의 구독 기기에 저장합니다. 누군가 그 타임캡슐에 한마디를 담는 순간(`POST /api/xmas` 성공 시) 백그라운드 스레드가 모든 유효 구독 기기로 Web Push를 보냅니다. 발송 전에는 **본문을 절대 포함하지 않습니다**. 만료된 구독(`404`/`410`)은 자동으로 삭제됩니다. |
| **1080×1350 공유 카드 PNG** | 버튼 한 번으로 타임캡슐과 모인 한마디 수를 담은 세로형(4:5) `GOODBYE 2026 · WELCOME 2027` 카드를 Canvas로 그려 PNG로 저장하거나 Web Share API로 공유할 수 있습니다. |
| **익명 오류 제보** | 페이지 하단 "문의 / 오류 제보"에서 가입 없이 의견을 보낼 수 있습니다. 현재 타임캡슐 ID는 선택적으로 자동 첨부되며, 접수 목록은 관리자 토큰을 가진 사람만 조회합니다. |
| **모바일 대응** | 좁은 화면에서도 타임캡슐·모달·공유 카드가 깨지지 않도록 반응형으로 구성되어 있으며, iOS Safari 미설치 상태에서는 알림 버튼 대신 짧은 설치 안내 문구를 보여 줍니다. |

---

## 📁 저장소 구조

```
daejin-2027/
├── frontend/
│   ├── index.html              # 단일 파일 프론트엔드 (HTML/CSS/JS + PWA·Web Push UI)
│   ├── manifest.json           # PWA 매니페스트 (name: 굿바이 2026 · 웰컴 2027)
│   ├── sw.js                   # Service Worker (캐시 · push · notificationclick, API 요청은 캐시 금지)
│   ├── icon-192.png            # PWA 아이콘 192×192
│   ├── icon-512.png            # PWA 아이콘 512×512 (maskable 겸용)
│   └── apple-touch-icon.png    # iOS 홈 화면 아이콘 180×180
├── backend/
│   ├── xmas_server.py          # 타임캡슐 전용 API + 정적 페이지 + Web Push 발송 서버 (127.0.0.1:8788)
│   ├── xmas-start.sh           # 서버 + cloudflared 퀵 터널 유지 가드 스크립트
│   ├── xmas-url.sh             # 퀵 터널의 공개 주소를 추출해 파일로 저장
│   └── systemd/
│       ├── xmas-server.service # xmas_server.py systemd 유닛
│       └── xmas-tunnel.service # cloudflared 퀵 터널 systemd 유닛
├── .gitignore
└── README.md
```

> 실행 시 서버는 자기 폴더 기준으로 아래 경로를 사용합니다. `data/` 폴더와 그 안의 파일은 모두 런타임에 자동 생성되며 **절대 커밋하지 않습니다.**
>
> - `xmas/index.html` — 서빙할 프론트엔드 파일 (`frontend/index.html` 복사)
> - `data/xmas_data.json` — 가입 계정·타임캡슐·한마디·세션 저장소
> - `data/xmas_feedback.json` — 오류 제보 저장소
> - `data/xmas_push.json` — Web Push 구독 저장소 (**0600**, `vapid_keys.json`·`xmas_push.json`는 `.gitignore`에 포함)
> - `data/vapid_keys.json` — VAPID P-256 키쌍 (**0600**, 첫 실행 때 1회 자동 생성)
> - `config.json` — 관리자 토큰 설정 (선택, 직접 생성 · 커밋 금지)

---

## 🔔 PWA + Web Push 알림 동작

### 서버 설정

- Web Push 발송에는 `cryptography` 패키지가 필요합니다. (Raspberry Pi OS 등에서는 `python3-cryptography` 또는 `pip install cryptography`)
  없으면 서버는 그대로 동작하되 `GET /api/xmas/push/key`가 `503`을 돌려주고 알림 기능만 꺼집니다.
- VAPID 키쌍은 첫 실행 때 `data/vapid_keys.json`에 **0600 권한**으로 1회 생성·보관됩니다.
  - `VAPID_SUBJECT`는 제네릭 `mailto:noreply@goodbye2026-2027.pages.dev`를 사용합니다.
  - 이 파일을 잃어버리면 기존 구독이 모두 무효가 되므로 백업해 두세요. (저장소에 커밋 금지!)
- VAPID JWT는 **ES256**(P-256, 64바이트 raw `R||S` 서명)이며 `Authorization: vapid t=<jwt>, k=<공개키>` 헤더로 보냅니다.
- 페이로드는 **RFC 8291 `aes128gcm`** 단일 레코드로 암호화합니다(ECDH P-256 + HKDF-SHA256 + AES-128-GCM).
- 알림 내용:
  - 제목: `🎆 새 메시지가 도착했어요!`
  - 본문: `누군가 내 2026·2027 타임캡슐에 한마디를 남겼어요 (현재 N개) · 1월 1일 0시에 열려요!`
  - 클릭: `https://goodbye2026-2027.pages.dev/?t=<treeId>` (이미 열린 탭이 있으면 그 탭으로 이동)
  - **1월 1일 이전에는 한마디 본문을 절대 포함하지 않습니다.**
- 발송 결과가 `404`/`410`인 구독은 만료된 것으로 보고 `data/xmas_push.json`에서 자동 삭제합니다.

### 사용자가 알림을 켜는 방법

1. **Android (Chrome 등)**: 링크를 열고 로그인 → 내 타임캡슐 화면의 `🔔 알림 켜기` 버튼 → 알림 권한 **허용**.
2. **iPhone (iOS 16.4+ Safari)**: `공유 → 홈 화면에 추가`로 설치한 뒤, 홈 화면 아이콘으로 열어 로그인 → `🔔 알림 켜기` → **허용**. (설치 전에는 버튼 대신 "공유 → 홈 화면에 추가 후 켜면 알림이 와요" 안내가 표시됩니다.)
3. **PC (Chrome·Edge·Firefox)**: 주소창의 알림 권한을 허용하고 `🔔 알림 켜기` 클릭. `🔔 알림 켜짐` 상태에서 다시 누르면 알림이 꺼집니다.

---

## 🚀 실행 방법

### 1) 로컬에서 빠르게 띄워 보기

Python 3.10 이상 + `cryptography`가 있으면 바로 실행됩니다.

```bash
# 1. 서버가 찾는 위치에 프론트엔드를 둡니다.
mkdir -p backend/xmas
cp frontend/index.html backend/xmas/index.html

# 2. 서버 실행 (기본 127.0.0.1:8788)
cd backend
python3 xmas_server.py
```

- 브라우저에서 `http://127.0.0.1:8788/xmas/` 로 접속하면 됩니다.
- 같은 출처에서 열면 프론트엔드가 상대 경로(`/api/xmas`)로 API를 호출하므로 별도 설정이 필요 없습니다.
  (단, Service Worker는 정적 호스팅 루트에서 동작하도록 설계되어 로컬 `/xmas/` 경로에서는 등록이 생략됩니다.)
- 포트를 바꾸고 싶으면 환경 변수 `XMAS_PORT`를 지정하세요. (예: `XMAS_PORT=9000 python3 xmas_server.py`)
- 상태 확인: `GET http://127.0.0.1:8788/healthz` → `{"ok": true, "service": "xmas", "time": "...", "unlock_at": "2027-01-01T00:00:00+09:00"}`

### 2) 프론트엔드를 Cloudflare Pages로 배포할 때

1. `frontend/` 폴더의 6개 파일(`index.html`, `manifest.json`, `sw.js`, `icon-192.png`, `icon-512.png`, `apple-touch-icon.png`)을
   Cloudflare Pages 프로젝트(예: `goodbye2026-2027` → `https://goodbye2026-2027.pages.dev`)에 Direct Upload 합니다.
   (폴더를 zip으로 묶어 업로드할 수도 있습니다. zip 안에 파일이 루트에 바로 오도록 묶으세요.)
2. 파일 안의 `PAGES_API_ORIGIN` 값을 **본인 백엔드가 노출된 터널 주소**로 바꿉니다.

   ```js
   // frontend/index.html — 기본값은 예시 주소이므로 반드시 교체하세요.
   var PAGES_API_ORIGIN = "https://YOUR-TUNNEL-URL.trycloudflare.com";
   ```

3. 다른 오리진에서 프론트를 열어도 API가 호출되도록, 백엔드 `xmas_server.py`의 `ALLOWED_ORIGINS`에
   실제 프론트 오리진을 추가하세요. (예: `"https://goodbye2026-2027.pages.dev"` — 기본값으로 들어 있습니다.)
4. 푸시 알림 클릭 주소(`PUSH_CLICK_BASE`)와 `VAPID_SUBJECT`도 사용하는 도메인에 맞춰 주세요.

### 3) 라즈베리파이(또는 상시 켜 두는 리눅스 서버)에서 실행할 때

systemd 유닛과 가드 스크립트는 `cloudflared` 퀵 터널과 함께 24시간 유지하는 구성을 가정합니다.
유닛 파일과 스크립트에 적힌 경로(`/home/pi/pickle-home-server`, 사용자 `pi`)는 예시이므로 **본인 환경에 맞게 수정**하세요.

```bash
# 디렉터리 예시
sudo mkdir -p /home/pi/pickle-home-server/xmas
sudo cp backend/xmas_server.py backend/xmas-start.sh backend/xmas-url.sh /home/pi/pickle-home-server/
sudo cp frontend/index.html /home/pi/pickle-home-server/xmas/index.html
sudo chmod +x /home/pi/pickle-home-server/xmas-start.sh /home/pi/pickle-home-server/xmas-url.sh

# cloudflared 가 필요합니다. (예: /usr/local/bin/cloudflared)
# Web Push 암호화에 cryptography 가 필요합니다. (예: sudo apt install python3-cryptography)

# systemd 등록
sudo cp backend/systemd/xmas-server.service backend/systemd/xmas-tunnel.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now xmas-server.service xmas-tunnel.service

# 터널 주소 확인
/home/pi/pickle-home-server/xmas-url.sh
```

- `xmas-tunnel.service`는 `cloudflared tunnel --url http://127.0.0.1:8788`로 **8788 포트 전용** 퀵 터널을 열고,
  시작 직후 `xmas-url.sh`가 공개 주소를 `xmas-tunnel-url.txt`에 기록합니다.
- 퀵 터널 주소는 재시작할 때마다 바뀔 수 있습니다. 주소가 바뀌면 `frontend/index.html`의 `PAGES_API_ORIGIN`도
  함께 갱신해서 다시 배포하세요.
- systemd를 쓰지 않고 crontab으로만 돌리고 싶다면 `xmas-start.sh`를 `@reboot`과 매분 가드 크론에서 호출하면 됩니다.
  (스크립트가 서버와 터널 프로세스가 없을 때만 각각을 다시 띄웁니다.)

### 4) 관리자 토큰 설정 (선택)

제보 조회(`GET /api/xmas/feedback`), 타임캡슐·한마디 강제 삭제(`DELETE /api/xmas/trees/<tree_id>`, `DELETE /api/xmas/<id>`)에
쓰는 관리자 토큰은 저장소에 들어 있지 않습니다. 서버 폴더의 `config.json`에 직접 넣어 주세요.

```json
{
  "api_token": "충분히-길고-무작위인-문자열"
}
```

파일이 바뀌면 서버가 다음 요청 때 다시 읽습니다. `config.json`은 `.gitignore`에 포함되어 있습니다.

---

## 🌐 API 요약

모든 응답은 JSON이며, 실패 시 `{"ok": false, "error": "<코드>", "message": "<안내>"}` 형태로 내려갑니다.
관리자 인증과 푸시 구독 API는 `Authorization: Bearer <세션 토큰 | api_token>` 헤더를 사용합니다.

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| `GET` | `/`, `/xmas`, `/xmas/` | 프론트엔드 페이지(`xmas/index.html`) |
| `GET` | `/healthz` | 헬스 체크 (`unlock_at` 포함) |
| `POST` | `/api/xmas/auth/register` | 가입 + 개인 타임캡슐 생성 + 세션 토큰 발급 |
| `POST` | `/api/xmas/auth/login` | 로그인 + 새 세션 토큰 발급 |
| `POST` | `/api/xmas/auth/logout` | 로그아웃(세션 폐기) |
| `GET` | `/api/xmas/auth/me` | 내 정보(아이디·타임캡슐 ID·타임캡슐 정보) |
| `GET` | `/api/xmas?tree=<tree_id>` | 타임캡슐 정보 + 한마디 목록 (잠금 규칙은 아래 참고) |
| `POST` | `/api/xmas` | 한마디 담기 — 무가입 공개, 성공 시 주인 구독 기기로 Web Push 발송 |
| `DELETE` | `/api/xmas/<item_id>` | 한마디 삭제 — 해당 타임캡슐 주인 세션 또는 관리자 |
| `DELETE` | `/api/xmas/trees/<tree_id>` | 타임캡슐 + 소유 계정 + 푸시 구독 삭제 — 관리자 전용 |
| `GET` | `/api/xmas/push/key` | Web Push VAPID 공개키 (`{"ok": true, "publicKey": "<base64url 65바이트>", "enabled": true}`) |
| `POST` | `/api/xmas/push/subscribe` | 알림 구독 저장 — 타임캡슐 주인 세션 필요, `{tree_id, subscription: {endpoint, keys: {p256dh, auth}}}` |
| `DELETE` | `/api/xmas/push/subscribe` | 알림 구독 해제 — 타임캡슐 주인 세션 필요, `{tree_id, endpoint}` |
| `POST` | `/api/xmas/feedback` | 문의·오류 제보 접수 — 무가입 공개 |
| `GET` | `/api/xmas/feedback` | 제보 목록 조회 — 관리자 전용 |

위 경로 외의 요청은 모두 404를 돌려줍니다.

### 타임캡슐 잠금 규칙 (`GET /api/xmas?tree=<tree_id>`)

- `2027-01-01 00:00 KST` 이전: 누구에게나(타임캡슐 주인 포함) `items[]`에 `id`, `ornament`, `color`, `author`, `created_at`만 포함되고
  **`message` 키는 아예 존재하지 않습니다.**
- `2027-01-01 00:00 KST` 이후: **그 타임캡슐의 주인 세션**으로 요청했을 때만 `message`가 포함됩니다. 다른 사람에게는 계속 비공개입니다.
- 관리자 토큰으로 요청하면 잠금 여부와 관계없이 본문까지 조회할 수 있습니다.
- Web Push 알림에도 동일한 원칙이 적용되어, 공개 전에는 본문 없이 개수(`현재 N개`)만 알립니다.

---

## 🔒 보안 설계

- **계정 최소 수집**: 아이디(영문·숫자·`_`, 3~16자)와 비밀번호(4~64자)만 받습니다. 이메일·전화번호·실명 등은 수집하지 않습니다.
- **비밀번호 저장**: 사용자마다 16바이트 랜덤 salt를 만들고 `PBKDF2-HMAC-SHA256` 100,000회로 해시해 저장합니다.
  비교는 상수 시간(`hmac.compare_digest`)으로 합니다.
- **세션 토큰**: `secrets.token_urlsafe(32)`로 발급하며, 서버에는 토큰 원문이 아니라 SHA-256 해시만 저장합니다.
  유효기간은 30일이고, 만료 세션은 요청 시 정리합니다.
- **관리자 토큰**: `config.json`의 `api_token`과 `hmac.compare_digest`로 비교합니다. 토큰이 비어 있으면 관리자 기능은 모두 거부됩니다.
  토큰은 저장소·코드·로그에 기록되지 않습니다.
- **서버 측 잠금**: 타임캡슐 공개 여부는 오직 서버 시각과 세션(소유자 여부)으로만 판단합니다.
  잠금 상태 응답에는 본문을 담지 않으므로 클라이언트를 조작해도 미리 볼 수 없습니다.
- **푸시 구독 보호**: 구독 저장/해제는 **그 타임캡슐의 주인 세션**만 할 수 있습니다. 엔드포인트는 `https`만 허용하고
  `p256dh`(P-256 비압축점 65바이트)와 `auth`(16바이트) 형식을 검증합니다. 타임캡슐당 최대 10대까지 저장하며 같은 엔드포인트는 중복 저장하지 않습니다.
  `data/vapid_keys.json`·`data/xmas_push.json`은 **0600 권한**으로 저장되고 `.gitignore`에 포함되어 있습니다.
  알림 페이로드는 서버에서 생성한 고정 문구(제목·개수·링크)뿐이며 사용자 입력(메시지·닉네임)을 싣지 않습니다.
- **레이트 리밋**: IP 기준으로 한마디 담기 5초, 가입 10초, 제보 15초 쿨다운. 같은 IP+아이디로 5분 안에 로그인 8회 실패 시 잠시 차단합니다.
  IP는 `CF-Connecting-IP`(없으면 `X-Forwarded-For`/소켓 주소)에서 읽어 메모리 내 제한 용도로만 쓰고 저장하지 않습니다.
- **용량 상한**: 사용자 300명, 타임캡슐 300개, 타임캡슐당 한마디 200개, 전체 2,000개, 제보 200건, 요청 본문 16KB.
- **입력 검증**: 아이디·타임캡슐 ID·모양·색상은 허용 목록(정규식·상수 집합)으로 검사하고, 제어문자를 제거한 뒤 길이를 제한합니다.
- **CORS**: `ALLOWED_ORIGINS`에 명시된 오리진(기본 `https://goodbye2026-2027.pages.dev`)에만 허용 헤더를 붙입니다.
- **보안 헤더**: CSP(`default-src 'self'; script-src 'self' 'unsafe-inline'; ...; frame-ancestors 'none'`),
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.
  Service Worker는 `/api/` 요청과 교차 출처 요청을 캐시하지 않습니다.
- **최소 공격면**: 이 서버는 타임캡슐 기능(`/`, `/xmas`, `/api/xmas*`, `/healthz`)만 제공하며, 다른 경로는 404입니다.
  서버는 `127.0.0.1:8788`에만 바인딩되므로 외부에는 터널(또는 리버스 프록시)을 통해서만 노출됩니다.

---

## ⚙️ 설정값 한눈에 보기

| 위치 | 이름 | 기본값 / 설명 |
| --- | --- | --- |
| 환경 변수 | `XMAS_PORT` | `8788` — 서버가 바인딩할 로컬 포트 |
| `backend/xmas_server.py` | `UNLOCK_AT` / `UNLOCK_AT_ISO` | `2027-01-01 00:00:00 KST` — 타임캡슐 공개 시각 |
| `backend/xmas_server.py` | `ORNAMENTS` / `COLORS` | 별빛 모양 8종 / 색상 8종 |
| `backend/xmas_server.py` | `ALLOWED_ORIGINS` | CORS 허용 오리진 목록 (기본 `https://goodbye2026-2027.pages.dev`) |
| `backend/xmas_server.py` | `VAPID_SUBJECT` | `mailto:noreply@goodbye2026-2027.pages.dev` |
| `backend/xmas_server.py` | `PUSH_CLICK_BASE` | `https://goodbye2026-2027.pages.dev/?t=` — 알림 클릭 시 이동 주소 |
| `backend/xmas_server.py` | `PUSH_TITLE` / `PUSH_BODY_FMT` | `🎆 새 메시지가 도착했어요!` / `누군가 내 2026·2027 타임캡슐에 한마디를 남겼어요 (현재 {count}개) · 1월 1일 0시에 열려요!` |
| `backend/xmas_server.py` | `MAX_USERS` / `MAX_TREES` / `MAX_TREE_ITEMS` / `MAX_TOTAL_ITEMS` / `MAX_FEEDBACK` | `300` / `300` / `200` / `2000` / `200` |
| `backend/xmas_server.py` | `MAX_PUSH_SUBS_PER_TREE` / `PUSH_TTL` | `10`대 / `86400`초(24시간) |
| `frontend/index.html` | `PAGES_API_ORIGIN` | Pages 등 다른 오리진에서 열 때 호출할 백엔드 주소 (예시값을 반드시 교체) |
| `config.json` | `api_token` | 관리자 Bearer 토큰 (저장소에 포함되지 않음) |
| `data/vapid_keys.json` | VAPID 키쌍 | 서버 첫 실행 때 0600으로 자동 생성 (저장소에 포함되지 않음) |
