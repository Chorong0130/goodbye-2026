#!/usr/bin/env python3
"""
굿바이 2026 · 웰컴 2027 — 연말 타임캡슐 전용 경량 서버 (127.0.0.1:8788)

개인 타임캡슐(멀티 캡슐) 플랫폼 · 계정은 초간단 아이디+비밀번호만(이메일·전화번호 수집 없음)

  - GET  /, /xmas, /xmas/              → xmas/index.html (정적 페이지)
  - POST /api/xmas/auth/register       → 가입 + 개인 타임캡슐 자동 생성 + 세션 토큰(30일)
  - POST /api/xmas/auth/login          → 로그인 (새 세션 토큰)
  - POST /api/xmas/auth/logout         → 로그아웃(세션 폐기)
  - GET  /api/xmas/auth/me             → 내 정보(username, tree_id, tree)
  - GET  /api/xmas?tree=<id>           → 타임캡슐 정보 + 한마디 목록
                                          * 2027-01-01 00:00 KST 이전: 주인 포함 아무에게도 message 미노출
                                          * 2027-01-01 00:00 KST 이후: 해당 캡슐 주인 세션에만 message 반환
  - POST /api/xmas                     → 한마디 담기 — 무가입 공개(IP당 5초 쿨다운,
                                          캡슐당 200개·전체 2,000개 상한) → 주인 구독 기기로 Web Push
  - DELETE /api/xmas/<id>              → 해당 캡슐 주인 세션 또는 관리자(Bearer)만 가능
  - DELETE /api/xmas/trees/<tree_id>   → 관리자(Bearer) 전용 캡슐(+소유 계정) 삭제
  - GET  /api/xmas/push/key            → Web Push VAPID 공개키
  - POST /api/xmas/push/subscribe      → 알림 구독 저장 (캡슐 id + 주인 세션 토큰, data/xmas_push.json 0600)
  - DELETE /api/xmas/push/subscribe    → 알림 구독 해제
  - POST /api/xmas/feedback            → 문의/오류 제보 (IP당 15초 쿨다운, 총 200건)
  - GET  /api/xmas/feedback            → 제보 목록 (관리자 Bearer 전용)
  - OPTIONS                            → CORS 사전 요청 204
그 밖의 모든 경로(/api/status, /api/dash, /api/shell 등)는 존재하지 않으며 404를 돌려준다.
다른 서버(server.py, 8787)와는 완전히 분리된 포트에서 돈다.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import struct
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HOST = "127.0.0.1"
PORT = int(os.environ.get("XMAS_PORT", "8788"))

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "xmas_data.json"
FEEDBACK_FILE = ROOT / "data" / "xmas_feedback.json"
PUSH_FILE = ROOT / "data" / "xmas_push.json"
VAPID_FILE = ROOT / "data" / "vapid_keys.json"
INDEX_FILE = ROOT / "xmas" / "index.html"
CONFIG_FILE = ROOT / "config.json"

KST = timezone(timedelta(hours=9))
UNLOCK_AT = datetime(2027, 1, 1, 0, 0, 0, tzinfo=KST)
UNLOCK_AT_ISO = "2027-01-01T00:00:00+09:00"

# Web Push (VAPID) — 공개 주소/제목은 모두 새 Pages 주소(goodbye2026-2027) 기준
VAPID_SUBJECT = "mailto:noreply@goodbye2026-2027.pages.dev"
PUSH_CLICK_BASE = "https://goodbye2026-2027.pages.dev/?t="
PUSH_ICON_URL = "https://goodbye2026-2027.pages.dev/icon-192.png"
PUSH_TITLE = "🎆 새 메시지가 도착했어요!"
PUSH_BODY_FMT = "누군가 내 2026·2027 타임캡슐에 한마디를 남겼어요 (현재 {count}개) · 1월 1일 0시에 열려요!"
PUSH_TTL = 24 * 3600
MAX_PUSH_SUBS_PER_TREE = 10

MAX_USERS = 300
MAX_TREES = 300
MAX_TREE_ITEMS = 200
MAX_TOTAL_ITEMS = 2000
MAX_FEEDBACK = 200
MAX_BODY_BYTES = 16 * 1024

POST_COOLDOWN_SEC = 5.0
REGISTER_COOLDOWN_SEC = 10.0
FEEDBACK_COOLDOWN_SEC = 15.0

PBKDF2_ITERS = 100_000
SESSION_DAYS = 30

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")
PASSWORD_MIN = 4
PASSWORD_MAX = 64
TREE_TITLE_MAX = 20
GREETING_MAX = 60
AUTHOR_MAX = 20
MESSAGE_MAX = 500
FEEDBACK_MAX = 400
FEEDBACK_NOTE_MAX = 80
DEFAULT_AUTHOR = "익명의 친구"

ORNAMENTS = ("star", "firework", "lantern", "moon", "comet", "spark", "gift", "capsule")
COLORS = ("#f6c453", "#ffe08a", "#ffb84d", "#ff7a6b", "#ff9fc7", "#b9a7ff", "#7fb8ff", "#7fe0c3")

# CORS 허용 오리진: Cloudflare Pages 프로젝트(goodbye2026-2027)만 허용
ALLOWED_ORIGINS = (
    "https://goodbye2026-2027.pages.dev",
)

ID_RE = re.compile(r"^[a-f0-9]{6,32}$")
TREE_ID_RE = re.compile(r"^[a-z0-9]{2,32}$")

LOCK = threading.Lock()
RATE_LOCK = threading.Lock()
PUSH_LOCK = threading.Lock()
_vapid_cache = {"mtime_ns": None, "keys": None}
_vapid_lock = threading.Lock()
LAST_POST = {}       # ip -> monotonic (ornament)
LAST_REGISTER = {}   # ip -> monotonic (register)
LAST_FEEDBACK = {}   # ip -> monotonic (feedback)
LOGIN_FAILS = {}     # ip|username -> [monotonic timestamps]

STATIC_PATHS = {"/", "/xmas", "/xmas/", "/index.html", "/xmas/index.html"}

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_token_cache = {"mtime": None, "token": ""}
_token_lock = threading.Lock()


def now_kst():
    return datetime.now(KST)


def now_iso():
    return now_kst().isoformat(timespec="seconds")


def api_token():
    """config.json 의 api_token 을 읽는다(파일이 바뀌면 다시 읽음). 관리자 전용 토큰."""
    with _token_lock:
        try:
            st = CONFIG_FILE.stat()
        except OSError:
            return ""
        if _token_cache["mtime"] != st.st_mtime_ns:
            try:
                cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                tok = cfg.get("api_token") if isinstance(cfg, dict) else ""
                _token_cache["token"] = tok if isinstance(tok, str) else ""
                _token_cache["mtime"] = st.st_mtime_ns
            except (OSError, ValueError):
                return ""
        return _token_cache["token"]


def origin_allowed(origin):
    if not origin:
        return False
    return origin.strip() in ALLOWED_ORIGINS


# ---------------------------------------------------------------- storage


def new_store():
    return {"users": {}, "trees": {}, "sessions": {}}


def _atomic_write_json(path, payload_obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    payload = json.dumps(payload_obj, ensure_ascii=False, indent=2)
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    try:
        dfd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


def normalize_store(data):
    if not isinstance(data, dict):
        data = {}
    users = data.get("users") if isinstance(data.get("users"), dict) else {}
    trees = data.get("trees") if isinstance(data.get("trees"), dict) else {}
    sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}

    clean_users = {}
    for name, u in users.items():
        if not isinstance(name, str) or not isinstance(u, dict):
            continue
        clean_users[name] = u

    clean_trees = {}
    for tid, t in trees.items():
        if not isinstance(tid, str) or not TREE_ID_RE.match(tid) or not isinstance(t, dict):
            continue
        items = t.get("items")
        items = [it for it in items if isinstance(it, dict)] if isinstance(items, list) else []
        clean_trees[tid] = {
            "id": tid,
            "title": str(t.get("title") or "")[:80],
            "greeting": str(t.get("greeting") or "")[:200],
            "owner": str(t.get("owner") or ""),
            "created_at": str(t.get("created_at") or now_iso()),
            "items": items,
        }

    clean_sessions = {}
    for key, s in sessions.items():
        if isinstance(key, str) and isinstance(s, dict):
            clean_sessions[key] = s

    return {"users": clean_users, "trees": clean_trees, "sessions": clean_sessions}


def load_store():
    try:
        raw = DATA_FILE.read_text(encoding="utf-8")
        try:
            return normalize_store(json.loads(raw))
        except ValueError:
            return new_store()
    except FileNotFoundError:
        store = new_store()
        try:
            _atomic_write_json(DATA_FILE, store)
        except OSError:
            pass
        return store
    except OSError:
        return new_store()


def save_store(store):
    _atomic_write_json(DATA_FILE, store)


def load_feedback():
    try:
        data = json.loads(FEEDBACK_FILE.read_text(encoding="utf-8"))
        return [it for it in data if isinstance(it, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_feedback(items):
    _atomic_write_json(FEEDBACK_FILE, items)


# ---------------------------------------------------------------- web push

def _atomic_write_text_private(path, text):
    """0600 권한으로 원자적 쓰기 (VAPID 키·푸시 구독 파일 전용)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_push():
    try:
        data = json.loads(PUSH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"trees": {}}
    trees = data.get("trees") if isinstance(data, dict) else None
    clean = {}
    if isinstance(trees, dict):
        for tid, arr in trees.items():
            if not isinstance(tid, str) or not isinstance(arr, list):
                continue
            subs = [
                s for s in arr
                if isinstance(s, dict)
                and isinstance(s.get("endpoint"), str)
                and isinstance(s.get("keys"), dict)
            ]
            if subs:
                clean[tid] = subs
    return {"trees": clean}


def save_push(push):
    _atomic_write_text_private(PUSH_FILE, json.dumps(push, ensure_ascii=False, indent=2))


def remove_push_for_tree(tree_id):
    with PUSH_LOCK:
        push = load_push()
        if tree_id in push["trees"]:
            push["trees"].pop(tree_id, None)
            try:
                save_push(push)
            except OSError:
                pass


def _b64url_encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text):
    if not isinstance(text, str):
        raise ValueError("not str")
    s = text.strip()
    if not s or len(s) > 1024 or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", s):
        raise ValueError("bad base64url")
    s += "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s.encode("ascii"))


def _load_or_create_vapid():
    """data/vapid_keys.json(0600)에서 VAPID P-256 키쌍을 읽거나 없으면 1회 생성한다."""
    try:
        from cryptography.hazmat.primitives import serialization  # noqa: F401
        from cryptography.hazmat.primitives.asymmetric import ec
    except Exception:  # noqa: BLE001
        return None

    try:
        data = json.loads(VAPID_FILE.read_text(encoding="utf-8"))
        priv_bytes = _b64url_decode(data["private_key"])
        pub_bytes = _b64url_decode(data["public_key"])
        if len(priv_bytes) != 32 or len(pub_bytes) != 65 or pub_bytes[0] != 4:
            raise ValueError("bad key shape")
        priv = ec.derive_private_key(int.from_bytes(priv_bytes, "big"), ec.SECP256R1())
        nums = priv.public_key().public_numbers()
        expect = b"\x04" + nums.x.to_bytes(32, "big") + nums.y.to_bytes(32, "big")
        if expect != pub_bytes:
            raise ValueError("key mismatch")
        return {"private_key": priv, "public_bytes": pub_bytes, "public_b64": _b64url_encode(pub_bytes)}
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError):
        pass

    priv = ec.generate_private_key(ec.SECP256R1())
    priv_bytes = priv.private_numbers().private_value.to_bytes(32, "big")
    nums = priv.public_key().public_numbers()
    pub_bytes = b"\x04" + nums.x.to_bytes(32, "big") + nums.y.to_bytes(32, "big")
    payload = {
        "kty": "EC",
        "crv": "P-256",
        "public_key": _b64url_encode(pub_bytes),
        "private_key": _b64url_encode(priv_bytes),
        "created_at": now_iso(),
    }
    try:
        _atomic_write_text_private(VAPID_FILE, json.dumps(payload, ensure_ascii=False, indent=2))
    except OSError as exc:
        print(f"  [warn] VAPID 키 저장 실패: {exc}", flush=True)
    return {"private_key": priv, "public_bytes": pub_bytes, "public_b64": _b64url_encode(pub_bytes)}


def get_vapid_keys():
    with _vapid_lock:
        try:
            st = VAPID_FILE.stat()
        except OSError:
            st = None
        if st is not None and _vapid_cache["keys"] is not None and _vapid_cache["mtime_ns"] == st.st_mtime_ns:
            return _vapid_cache["keys"]
        keys = _load_or_create_vapid()
        if keys is not None:
            try:
                _vapid_cache["mtime_ns"] = VAPID_FILE.stat().st_mtime_ns
            except OSError:
                _vapid_cache["mtime_ns"] = None
            _vapid_cache["keys"] = keys
        return keys


def _vapid_auth_header(endpoint):
    """RFC 8292 VAPID JWT (ES256) — Authorization: vapid t=<jwt>, k=<pub>"""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    keys = get_vapid_keys()
    if keys is None:
        raise RuntimeError("vapid unavailable")
    parsed = urlsplit(endpoint)
    aud = f"{parsed.scheme}://{parsed.netloc}"
    claims = {"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": VAPID_SUBJECT}
    header = {"typ": "JWT", "alg": "ES256"}
    signing_input = ".".join((
        _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
        _b64url_encode(json.dumps(claims, separators=(",", ":")).encode("utf-8")),
    ))
    der_sig = keys["private_key"].sign(signing_input.encode("ascii"), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der_sig)
    sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    jwt = signing_input + "." + _b64url_encode(sig)
    return f"vapid t={jwt}, k={keys['public_b64']}"


def encrypt_push_payload(payload, p256dh_b64, auth_b64):
    """RFC 8291 aes128gcm 단일 레코드 암호화 → HTTP 본문 바이트."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF, HKDFExpand

    ua_pub = _b64url_decode(p256dh_b64)
    auth_secret = _b64url_decode(auth_b64)
    if len(ua_pub) != 65 or ua_pub[0] != 4:
        raise ValueError("bad p256dh")
    if len(auth_secret) != 16:
        raise ValueError("bad auth")
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    as_priv = ec.generate_private_key(ec.SECP256R1())
    nums = as_priv.public_key().public_numbers()
    as_pub = b"\x04" + nums.x.to_bytes(32, "big") + nums.y.to_bytes(32, "big")
    ecdh_secret = as_priv.exchange(ec.ECDH(), ua_key)

    # RFC 8291 §3.3 — IKM = HKDF(salt=auth_secret, ikm=ecdh_secret, info="WebPush: info\0" || ua_pub || as_pub)
    ikm = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=auth_secret,
        info=b"WebPush: info\x00" + ua_pub + as_pub,
    ).derive(ecdh_secret)
    salt = os.urandom(16)
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    cek = HKDFExpand(algorithm=hashes.SHA256(), length=16, info=b"Content-Encoding: aes128gcm\x00").derive(prk)
    nonce = HKDFExpand(algorithm=hashes.SHA256(), length=12, info=b"Content-Encoding: nonce\x00").derive(prk)

    records = payload + b"\x02"
    ciphertext = AESGCM(cek).encrypt(nonce, records, None)
    rs = 4096
    return salt + struct.pack(">I", rs) + bytes([len(as_pub)]) + as_pub + ciphertext


def _web_push_send(subscription, payload_obj):
    """구독 1개로 푸시 발송. HTTP 상태코드 반환(네트워크 오류는 0)."""
    endpoint = subscription.get("endpoint", "")
    keys = subscription.get("keys") or {}
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.netloc:
        return 400
    body = encrypt_push_payload(
        json.dumps(payload_obj, ensure_ascii=False).encode("utf-8"),
        keys.get("p256dh", ""),
        keys.get("auth", ""),
    )
    req = urllib.request.Request(
        endpoint, data=body, method="POST",
        headers={
            "Authorization": _vapid_auth_header(endpoint),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(PUSH_TTL),
            "Urgency": "normal",
            "Content-Length": str(len(body)),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:  # noqa: BLE001
        return 0


def notify_tree_owner(tree_id, count):
    """새 한마디 저장 직후 백그라운드 스레드에서 호출 — 404/410 만료 구독 자동 삭제."""
    try:
        with PUSH_LOCK:
            push = load_push()
            subs = list(push["trees"].get(tree_id, []))
        if not subs:
            return
        payload = {
            "title": PUSH_TITLE,
            "body": PUSH_BODY_FMT.format(count=count),
            "url": PUSH_CLICK_BASE + tree_id,
            "icon": PUSH_ICON_URL,
            "tag": "welcome-2027-" + tree_id,
        }
        sent = 0
        failed = 0
        dead = []
        for sub in subs:
            status = _web_push_send(sub, payload)
            if status in (200, 201, 202, 204):
                sent += 1
            elif status in (404, 410):
                dead.append(sub.get("endpoint"))
            else:
                failed += 1
        if dead:
            with PUSH_LOCK:
                push = load_push()
                arr = push["trees"].get(tree_id, [])
                kept = [s for s in arr if s.get("endpoint") not in dead]
                if kept:
                    push["trees"][tree_id] = kept
                else:
                    push["trees"].pop(tree_id, None)
                try:
                    save_push(push)
                except OSError:
                    pass
        print(
            f"[{now_iso()}] [push] tree={tree_id} count={count} sent={sent} failed={failed} removed={len(dead)}",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[{now_iso()}] [push] error tree={tree_id}: {exc}", flush=True)


def validate_subscription(sub):
    if not isinstance(sub, dict):
        return None
    endpoint = sub.get("endpoint")
    keys = sub.get("keys")
    if not isinstance(endpoint, str) or not isinstance(keys, dict):
        return None
    endpoint = endpoint.strip()
    if not endpoint or len(endpoint) > 1024:
        return None
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.netloc or len(parsed.netloc) > 255:
        return None
    p256dh = keys.get("p256dh")
    auth = keys.get("auth")
    try:
        p256 = _b64url_decode(p256dh)
        a = _b64url_decode(auth)
    except ValueError:
        return None
    if len(p256) != 65 or p256[0] != 4:
        return None
    if len(a) != 16:
        return None
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh.strip(), "auth": auth.strip()}}


def prune_sessions(store):
    now = now_iso()
    sessions = store.get("sessions", {})
    expired = [k for k, v in sessions.items() if not isinstance(v, dict) or str(v.get("expires_at", "")) <= now]
    for k in expired:
        sessions.pop(k, None)


def total_ornaments(store):
    return sum(len(t.get("items", [])) for t in store["trees"].values())


def gen_tree_id(existing):
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    for _ in range(80):
        tid = "".join(secrets.choice(alphabet) for _ in range(7))
        if tid not in existing:
            return tid
    return uuid.uuid4().hex[:8]


def token_key(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(store, username):
    token = secrets.token_urlsafe(32)
    now = now_kst()
    store["sessions"][token_key(token)] = {
        "username": username,
        "created_at": now.isoformat(timespec="seconds"),
        "expires_at": (now + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds"),
    }
    return token


def session_user(store, token):
    if not token or len(token) > 200:
        return ""
    sess = store.get("sessions", {}).get(token_key(token))
    if not isinstance(sess, dict):
        return ""
    if str(sess.get("expires_at", "")) <= now_iso():
        return ""
    uname = sess.get("username")
    if not isinstance(uname, str) or uname not in store.get("users", {}):
        return ""
    return uname


def hash_password(password, salt_bytes, iterations=PBKDF2_ITERS):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt_bytes, iterations
    ).hex()


def tree_public(tree):
    return {
        "id": tree.get("id"),
        "title": tree.get("title", ""),
        "greeting": tree.get("greeting", ""),
        "created_at": tree.get("created_at", ""),
    }


def user_public(username, tree_id):
    return {"username": username, "tree_id": tree_id}


def public_item(item, include_message):
    """공개 응답용 항목. 잠금 상태(include_message=False)에서는 'message' 키 자체가 없어야 한다."""
    out = {
        "id": item.get("id"),
        "ornament": item.get("ornament"),
        "color": item.get("color"),
        "author": item.get("author"),
        "created_at": item.get("created_at"),
    }
    if include_message:
        out["message"] = item.get("message", "")
    return out


def build_get_payload(store, tree_id, now, user="", admin=False):
    tree = store["trees"].get(tree_id)
    if tree is None:
        return None
    unlocked = now >= UNLOCK_AT
    is_owner = bool(user and tree.get("owner") == user)
    owner_only = not (is_owner or admin)
    include_message = admin or (unlocked and is_owner)
    items = [public_item(it, include_message) for it in tree.get("items", [])]
    payload = {
        "ok": True,
        "unlocked": unlocked,
        "unlock_at": UNLOCK_AT_ISO,
        "server_now": now.isoformat(timespec="seconds"),
        "tree": tree_public(tree),
        "is_owner": is_owner,
        "owner_only": owner_only,
        "count": len(items),
        "items": items,
    }
    if admin:
        payload["admin"] = True
    return payload


def clean_single_line(value):
    if not isinstance(value, str):
        return ""
    return _CONTROL_RE.sub("", value).replace("\r", " ").replace("\n", " ").strip()


def clean_message(value):
    if not isinstance(value, str):
        return ""
    text = _CONTROL_RE.sub("", value)
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return text


def client_ip(handler):
    cf = handler.headers.get("CF-Connecting-IP")
    if cf:
        return cf.strip()[:64]
    xff = handler.headers.get("X-Forwarded-For")
    if xff:
        return xff.split(",")[0].strip()[:64]
    try:
        return handler.client_address[0]
    except Exception:  # noqa: BLE001
        return "unknown"


def _rate_allow(table, ip, cooldown):
    now = time.monotonic()
    with RATE_LOCK:
        last = table.get(ip)
        if last is not None and (now - last) < cooldown:
            return False, cooldown - (now - last)
        if len(table) > 5000:
            cutoff = now - 600
            for key in [k for k, v in table.items() if v < cutoff]:
                table.pop(key, None)
        table[ip] = now
        return True, 0.0


def _login_allowed(key):
    now = time.monotonic()
    with RATE_LOCK:
        arr = [t for t in LOGIN_FAILS.get(key, []) if now - t < 300]
        if arr:
            LOGIN_FAILS[key] = arr
        else:
            LOGIN_FAILS.pop(key, None)
        if len(arr) >= 8:
            return False
    return True


def _login_record_fail(key):
    now = time.monotonic()
    with RATE_LOCK:
        arr = [t for t in LOGIN_FAILS.get(key, []) if now - t < 300]
        arr.append(now)
        LOGIN_FAILS[key] = arr[-20:]


def _login_clear(key):
    with RATE_LOCK:
        LOGIN_FAILS.pop(key, None)


class XmasHandler(BaseHTTPRequestHandler):
    server_version = "TimeCapsule/4.0"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def setup(self):
        super().setup()
        try:
            self.connection.settimeout(20)
        except OSError:
            pass

    # ----- helpers -----

    def path_only(self):
        return urlsplit(getattr(self, "path", "") or "").path

    def query(self):
        try:
            qs = urlsplit(getattr(self, "path", "") or "").query
            return parse_qs(qs, keep_blank_values=True, max_num_fields=20)
        except ValueError:
            return {}

    def log_message(self, fmt, *args):  # noqa: A003
        pass

    def log_request(self, code="-", size="-"):
        try:
            print(
                f"[{now_iso()}] {getattr(self, 'command', '-')} "
                f"{self.path_only() or '-'} -> {code}",
                flush=True,
            )
        except Exception:  # noqa: BLE001
            pass

    def cors_headers(self):
        origin = self.headers.get("Origin")
        if not origin_allowed(origin):
            return {}
        return {
            "Access-Control-Allow-Origin": origin.strip(),
            "Vary": "Origin",
            "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, Authorization",
            "Access-Control-Max-Age": "86400",
            "Access-Control-Expose-Headers": "Retry-After",
        }

    def send_common_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")

    def send_json(self, status, data, extra_headers=None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_common_headers()
            for k, v in self.cors_headers().items():
                self.send_header(k, v)
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if getattr(self, "command", "") != "HEAD":
                self.wfile.write(body)
                self.wfile.flush()
        except OSError:
            self.close_connection = True

    def send_error_json(self, status, code, message, extra_headers=None):
        self.send_json(
            status, {"ok": False, "error": code, "message": message}, extra_headers
        )

    def send_html(self, body_bytes):
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.send_common_headers()
            for k, v in self.cors_headers().items():
                self.send_header(k, v)
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; "
                "frame-ancestors 'none'",
            )
            self.end_headers()
            if getattr(self, "command", "") != "HEAD":
                self.wfile.write(body_bytes)
                self.wfile.flush()
        except OSError:
            self.close_connection = True

    def read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None, (400, "bad_request", "요청 형식이 올바르지 않아요.")
        if length <= 0:
            return None, (400, "bad_request", "요청 내용이 비어 있어요.")
        if length > MAX_BODY_BYTES:
            return None, (413, "too_large", "요청이 너무 커요.")
        try:
            raw = self.rfile.read(length)
        except OSError:
            return None, (400, "bad_request", "요청을 읽지 못했어요.")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None, (400, "bad_request", "JSON 형식이 올바르지 않아요.")
        if not isinstance(data, dict):
            return None, (400, "bad_request", "JSON 객체가 필요해요.")
        return data, None

    def bearer(self):
        auth = self.headers.get("Authorization") or ""
        if auth.startswith("Bearer "):
            return auth[7:].strip()
        return ""

    def is_admin_token(self, token):
        if not token:
            return False
        expected = api_token()
        if not expected:
            return False
        return hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8"))

    # ----- web push endpoints -----

    def handle_push_key(self):
        keys = get_vapid_keys()
        if keys is None:
            self.send_error_json(503, "push_unavailable", "지금은 알림 기능을 사용할 수 없어요.")
            return
        self.send_json(200, {"ok": True, "publicKey": keys["public_b64"], "enabled": True})

    def _push_owner_tree(self, data, token):
        """세션 토큰으로 캡슐 주인을 확인한다. (tree_id, None) 또는 (None, err) 반환."""
        if not token:
            return None, (401, "unauthorized", "로그인이 필요해요.")
        tree_id = data.get("tree_id") if isinstance(data, dict) else None
        tid = tree_id.strip().lower() if isinstance(tree_id, str) else ""
        if not TREE_ID_RE.match(tid):
            return None, (404, "tree_not_found", "타임캡슐을 찾을 수 없어요.")
        with LOCK:
            store = load_store()
            uname = session_user(store, token)
            user = store["users"].get(uname) if uname else None
            tree = store["trees"].get(tid)
        if not uname or not isinstance(user, dict):
            return None, (401, "unauthorized", "로그인이 필요해요.")
        if tree is None:
            return None, (404, "tree_not_found", "타임캡슐을 찾을 수 없어요.")
        if user.get("tree_id") != tid or tree.get("owner") != uname:
            return None, (403, "forbidden", "이 타임캡슐의 주인만 알림을 켤 수 있어요.")
        return tid, None

    def handle_push_subscribe(self, data):
        token = self.bearer()
        sub_raw = data.get("subscription") if isinstance(data.get("subscription"), dict) else data
        sub = validate_subscription(sub_raw)
        if sub is None:
            self.send_error_json(400, "bad_subscription", "알림 구독 정보가 올바르지 않아요.")
            return
        tid, err = self._push_owner_tree(data, token)
        if err:
            self.send_error_json(err[0], err[1], err[2])
            return
        entry = {
            "endpoint": sub["endpoint"],
            "keys": sub["keys"],
            "ua": clean_single_line(str(self.headers.get("User-Agent") or ""))[:200],
            "created_at": now_iso(),
        }
        with PUSH_LOCK:
            push = load_push()
            arr = [s for s in push["trees"].get(tid, []) if s.get("endpoint") != sub["endpoint"]]
            while len(arr) >= MAX_PUSH_SUBS_PER_TREE:
                arr.pop(0)
            arr.append(entry)
            push["trees"][tid] = arr
            try:
                save_push(push)
            except OSError:
                self.send_error_json(500, "save_failed", "알림 설정을 저장하지 못했어요.")
                return
            count = len(arr)
        self.send_json(200, {"ok": True, "count": count})

    def handle_push_unsubscribe(self):
        token = self.bearer()
        data, err = self.read_json_body()
        if err:
            self.send_error_json(err[0], err[1], err[2])
            return
        endpoint = data.get("endpoint")
        endpoint = endpoint.strip() if isinstance(endpoint, str) else ""
        if not endpoint or len(endpoint) > 1024:
            self.send_error_json(400, "bad_request", "구독 주소가 필요해요.")
            return
        tid, err = self._push_owner_tree(data, token)
        if err:
            self.send_error_json(err[0], err[1], err[2])
            return
        with PUSH_LOCK:
            push = load_push()
            arr = push["trees"].get(tid, [])
            kept = [s for s in arr if s.get("endpoint") != endpoint]
            if kept:
                push["trees"][tid] = kept
            else:
                push["trees"].pop(tid, None)
            try:
                save_push(push)
            except OSError:
                pass
            count = len(kept)
        self.send_json(200, {"ok": True, "count": count})

    # ----- verbs -----

    def do_OPTIONS(self):
        try:
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Allow", "GET, POST, DELETE, OPTIONS")
            self.send_common_headers()
            for k, v in self.cors_headers().items():
                self.send_header(k, v)
            self.end_headers()
        except OSError:
            self.close_connection = True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path_only()

        if path in STATIC_PATHS:
            try:
                body = INDEX_FILE.read_bytes()
            except OSError:
                self.send_error_json(500, "index_missing", "페이지를 불러오지 못했어요.")
                return
            self.send_html(body)
            return

        if path == "/favicon.ico":
            try:
                self.send_response(204)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
            except OSError:
                self.close_connection = True
            return

        if path == "/healthz":
            self.send_json(
                200,
                {"ok": True, "service": "xmas", "time": now_iso(), "unlock_at": UNLOCK_AT_ISO},
            )
            return

        if path == "/api/xmas/push/key":
            self.handle_push_key()
            return

        if path == "/api/xmas":
            qs = self.query()
            tree_id = ""
            for key in ("tree", "t"):
                vals = qs.get(key)
                if vals and vals[0].strip():
                    tree_id = vals[0].strip().lower()
                    break
            if not tree_id:
                # 공용 타임캡슐 없음 — 개인 타임캡슐 전용 모드
                self.send_json(200, {"ok": True, "mode": "personal_only"})
                return
            if not TREE_ID_RE.match(tree_id):
                self.send_error_json(404, "tree_not_found", "타임캡슐을 찾을 수 없어요.")
                return

            token = self.bearer()
            admin = self.is_admin_token(token)
            with LOCK:
                store = load_store()
                user = "" if admin else session_user(store, token)
                payload = build_get_payload(store, tree_id, now_kst(), user=user, admin=admin)
            if payload is None:
                self.send_error_json(404, "tree_not_found", "타임캡슐을 찾을 수 없어요.")
                return
            self.send_json(200, payload)
            return

        if path == "/api/xmas/auth/me":
            token = self.bearer()
            if not token:
                self.send_error_json(401, "unauthorized", "로그인이 필요해요.")
                return
            with LOCK:
                store = load_store()
                uname = session_user(store, token)
                user = store["users"].get(uname) if uname else None
                tree = store["trees"].get(user.get("tree_id")) if isinstance(user, dict) else None
            if not isinstance(user, dict) or tree is None:
                self.send_error_json(401, "unauthorized", "로그인이 필요해요.")
                return
            self.send_json(
                200,
                {
                    "ok": True,
                    "user": user_public(uname, tree["id"]),
                    "tree": tree_public(tree),
                },
            )
            return

        if path == "/api/xmas/feedback":
            token = self.bearer()
            if not token:
                self.send_error_json(401, "unauthorized", "관리자 인증이 필요해요.")
                return
            if not self.is_admin_token(token):
                self.send_error_json(403, "forbidden", "권한이 없어요.")
                return
            with LOCK:
                items = load_feedback()
            self.send_json(200, {"ok": True, "count": len(items), "items": items})
            return

        self.send_error_json(404, "not_found", "not found")

    # ----- POST handlers -----

    def handle_register(self, data):
        raw_username = data.get("username")
        username = raw_username.strip().lower() if isinstance(raw_username, str) else ""
        password = data.get("password")
        title = clean_single_line(data.get("title") if data.get("title") is not None else data.get("owner_name"))
        greeting = clean_single_line(data.get("greeting"))

        if not USERNAME_RE.match(username):
            self.send_error_json(
                400, "bad_username", "아이디는 영문·숫자·_ 를 섞어 3~16자로 정해 주세요."
            )
            return
        if not isinstance(password, str) or len(password) < PASSWORD_MIN or len(password) > PASSWORD_MAX:
            self.send_error_json(
                400, "bad_password", f"비밀번호는 {PASSWORD_MIN}~{PASSWORD_MAX}자로 정해 주세요."
            )
            return
        if not title:
            self.send_error_json(400, "title_required", "타임캡슐 이름을 적어 주세요.")
            return
        if len(title) > TREE_TITLE_MAX:
            self.send_error_json(
                400, "title_too_long", f"타임캡슐 이름은 {TREE_TITLE_MAX}자 이하로 써 주세요."
            )
            return
        if len(greeting) > GREETING_MAX:
            self.send_error_json(
                400, "greeting_too_long", f"인사는 {GREETING_MAX}자 이하로 써 주세요."
            )
            return

        ip = client_ip(self)
        allowed, wait = _rate_allow(LAST_REGISTER, ip, REGISTER_COOLDOWN_SEC)
        if not allowed:
            secs = max(1, int(wait + 0.999))
            self.send_error_json(
                429,
                "too_many_requests",
                f"너무 빨라요! {secs}초 뒤에 다시 시도해 주세요.",
                {"Retry-After": str(secs)},
            )
            return

        with LOCK:
            store = load_store()
            prune_sessions(store)
            if username in store["users"]:
                self.send_error_json(409, "username_taken", "이미 사용 중인 아이디예요.")
                return
            if len(store["users"]) >= MAX_USERS or len(store["trees"]) >= MAX_TREES:
                self.send_error_json(
                    409,
                    "capacity_full",
                    "지금은 새 타임캡슐을 만들 수 없어요. 잠시 후 다시 시도해 주세요.",
                )
                return

            salt = secrets.token_bytes(16)
            pwhash = hash_password(password, salt, PBKDF2_ITERS)
            tid = gen_tree_id(store["trees"])
            created = now_iso()
            user = {
                "username": username,
                "salt": salt.hex(),
                "password_hash": pwhash,
                "iterations": PBKDF2_ITERS,
                "tree_id": tid,
                "created_at": created,
            }
            tree = {
                "id": tid,
                "title": title,
                "greeting": greeting,
                "owner": username,
                "created_at": created,
                "items": [],
            }
            store["users"][username] = user
            store["trees"][tid] = tree
            token = create_session(store, username)
            try:
                save_store(store)
            except OSError:
                self.send_error_json(
                    500, "save_failed", "저장하지 못했어요. 잠시 후 다시 시도해 주세요."
                )
                return

        self.send_json(
            201,
            {
                "ok": True,
                "token": token,
                "user": user_public(username, tid),
                "tree": tree_public(tree),
            },
        )

    def handle_login(self, data):
        raw_username = data.get("username")
        username = raw_username.strip().lower() if isinstance(raw_username, str) else ""
        password = data.get("password")
        if not username or not isinstance(password, str) or not password:
            self.send_error_json(400, "bad_request", "아이디와 비밀번호를 입력해 주세요.")
            return

        ip = client_ip(self)
        fail_key = ip + "|" + username
        if not _login_allowed(fail_key):
            self.send_error_json(
                429,
                "too_many_requests",
                "로그인 시도가 너무 많아요. 잠시 후 다시 시도해 주세요.",
                {"Retry-After": "60"},
            )
            return

        with LOCK:
            store = load_store()
            prune_sessions(store)
            user = store["users"].get(username)
            ok = False
            if isinstance(user, dict):
                try:
                    salt = bytes.fromhex(str(user.get("salt", "")))
                    iterations = int(user.get("iterations", PBKDF2_ITERS))
                    calc = hash_password(password, salt, iterations)
                    ok = hmac.compare_digest(calc, str(user.get("password_hash", "")))
                except (ValueError, TypeError):
                    ok = False
            if not ok:
                _login_record_fail(fail_key)
                self.send_error_json(401, "invalid_credentials", "아이디 또는 비밀번호가 올바르지 않아요.")
                return
            _login_clear(fail_key)
            tree = store["trees"].get(user.get("tree_id"))
            if tree is None:
                self.send_error_json(401, "invalid_credentials", "아이디 또는 비밀번호가 올바르지 않아요.")
                return
            token = create_session(store, username)
            try:
                save_store(store)
            except OSError:
                self.send_error_json(
                    500, "save_failed", "저장하지 못했어요. 잠시 후 다시 시도해 주세요."
                )
                return

        self.send_json(
            200,
            {
                "ok": True,
                "token": token,
                "user": user_public(username, tree["id"]),
                "tree": tree_public(tree),
            },
        )

    def handle_logout(self):
        token = self.bearer()
        if token:
            with LOCK:
                store = load_store()
                if store["sessions"].pop(token_key(token), None) is not None:
                    try:
                        save_store(store)
                    except OSError:
                        pass
        self.send_json(200, {"ok": True})

    def handle_add_ornament(self, data):
        author = clean_single_line(data.get("author"))
        message = clean_message(data.get("message"))
        ornament = data.get("ornament")
        color = data.get("color")
        tree_id = data.get("tree_id")
        if not isinstance(tree_id, str) or not tree_id.strip():
            self.send_error_json(404, "tree_required", "타임캡슐 주소가 필요해요.")
            return
        tree_id = tree_id.strip().lower()
        if not TREE_ID_RE.match(tree_id):
            self.send_error_json(404, "tree_not_found", "타임캡슐을 찾을 수 없어요.")
            return

        if not author:
            author = DEFAULT_AUTHOR
        if len(author) > AUTHOR_MAX:
            self.send_error_json(
                400, "author_too_long", f"닉네임은 {AUTHOR_MAX}자 이하로 써 주세요."
            )
            return
        if not message:
            self.send_error_json(400, "message_required", "한마디를 적어 주세요.")
            return
        if len(message) > MESSAGE_MAX:
            self.send_error_json(
                400, "message_too_long", f"한마디는 {MESSAGE_MAX}자 이하로 써 주세요."
            )
            return
        if not isinstance(ornament, str) or ornament not in ORNAMENTS:
            self.send_error_json(400, "bad_ornament", "허용되지 않은 모양이에요.")
            return
        if not isinstance(color, str):
            self.send_error_json(400, "bad_color", "허용되지 않은 색상이에요.")
            return
        color = color.strip().lower()
        if color not in COLORS:
            self.send_error_json(400, "bad_color", "허용되지 않은 색상이에요.")
            return

        ip = client_ip(self)
        allowed, wait = _rate_allow(LAST_POST, ip, POST_COOLDOWN_SEC)
        if not allowed:
            secs = max(1, int(wait + 0.999))
            self.send_error_json(
                429,
                "too_many_requests",
                f"너무 빨라요! {secs}초 뒤에 다시 달아 주세요.",
                {"Retry-After": str(secs)},
            )
            return

        with LOCK:
            store = load_store()
            tree = store["trees"].get(tree_id)
            if tree is None:
                self.send_error_json(404, "tree_not_found", "타임캡슐을 찾을 수 없어요.")
                return
            if len(tree["items"]) >= MAX_TREE_ITEMS:
                self.send_error_json(
                    409,
                    "tree_full",
                    "이 타임캡슐에 한마디가 가득 찼어요. 더 이상 담을 수 없어요.",
                )
                return
            if total_ornaments(store) >= MAX_TOTAL_ITEMS:
                self.send_error_json(
                    409,
                    "xmas_full",
                    "전체 타임캡슐이 가득 찼어요. 더 이상 담을 수 없어요.",
                )
                return
            item = {
                "id": uuid.uuid4().hex[:12],
                "ornament": ornament,
                "color": color,
                "author": author,
                "message": message,
                "created_at": now_iso(),
            }
            tree["items"].append(item)
            try:
                save_store(store)
            except OSError:
                self.send_error_json(
                    500, "save_failed", "저장하지 못했어요. 잠시 후 다시 시도해 주세요."
                )
                return
            count_after = len(tree["items"])

        self.send_json(201, {"ok": True, "item": public_item(item, False)})
        try:
            threading.Thread(
                target=notify_tree_owner, args=(tree_id, count_after), daemon=True
            ).start()
        except Exception:  # noqa: BLE001
            pass

    def handle_feedback(self, data):
        message = clean_message(data.get("message"))
        if not message:
            self.send_error_json(400, "message_required", "내용을 적어 주세요.")
            return
        if len(message) > FEEDBACK_MAX:
            self.send_error_json(
                400, "message_too_long", f"내용은 {FEEDBACK_MAX}자 이하로 적어 주세요."
            )
            return
        tree_id = data.get("tree_id")
        tid = tree_id.strip().lower() if isinstance(tree_id, str) else ""
        if not TREE_ID_RE.match(tid):
            tid = ""
        reply_note = clean_single_line(data.get("reply_note"))
        if len(reply_note) > FEEDBACK_NOTE_MAX:
            self.send_error_json(
                400, "note_too_long", f"메모는 {FEEDBACK_NOTE_MAX}자 이하로 적어 주세요."
            )
            return

        ip = client_ip(self)
        allowed, wait = _rate_allow(LAST_FEEDBACK, ip, FEEDBACK_COOLDOWN_SEC)
        if not allowed:
            secs = max(1, int(wait + 0.999))
            self.send_error_json(
                429,
                "too_many_requests",
                f"너무 빨라요! {secs}초 뒤에 다시 보내 주세요.",
                {"Retry-After": str(secs)},
            )
            return

        with LOCK:
            items = load_feedback()
            if len(items) >= MAX_FEEDBACK:
                self.send_error_json(
                    409,
                    "feedback_full",
                    "지금은 제보를 받을 수 없어요. 잠시 후 다시 시도해 주세요.",
                )
                return
            entry = {
                "id": uuid.uuid4().hex[:12],
                "message": message,
                "tree_id": tid,
                "reply_note": reply_note,
                "created_at": now_iso(),
            }
            items.append(entry)
            try:
                save_feedback(items)
            except OSError:
                self.send_error_json(
                    500, "save_failed", "저장하지 못했어요. 잠시 후 다시 시도해 주세요."
                )
                return

        self.send_json(201, {"ok": True})

    def do_POST(self):
        path = self.path_only()

        if path == "/api/xmas/auth/logout":
            self.handle_logout()
            return

        if path not in (
            "/api/xmas",
            "/api/xmas/auth/register",
            "/api/xmas/auth/login",
            "/api/xmas/feedback",
            "/api/xmas/push/subscribe",
        ):
            self.send_error_json(404, "not_found", "not found")
            return

        data, err = self.read_json_body()
        if err:
            self.send_error_json(err[0], err[1], err[2])
            return

        if path == "/api/xmas":
            self.handle_add_ornament(data)
        elif path == "/api/xmas/auth/register":
            self.handle_register(data)
        elif path == "/api/xmas/auth/login":
            self.handle_login(data)
        elif path == "/api/xmas/push/subscribe":
            self.handle_push_subscribe(data)
        else:
            self.handle_feedback(data)

    # ----- DELETE handlers -----

    def do_DELETE(self):
        path = self.path_only()
        token = self.bearer()

        if path == "/api/xmas/push/subscribe":
            self.handle_push_unsubscribe()
            return

        if path.startswith("/api/xmas/trees/"):
            if not token:
                self.send_error_json(401, "unauthorized", "관리자 인증이 필요해요.")
                return
            if not self.is_admin_token(token):
                self.send_error_json(403, "forbidden", "권한이 없어요.")
                return
            tree_id = path[len("/api/xmas/trees/"):]
            if not TREE_ID_RE.match(tree_id):
                self.send_error_json(400, "bad_id", "잘못된 타임캡슐 id예요.")
                return
            with LOCK:
                store = load_store()
                tree = store["trees"].get(tree_id)
                if tree is None:
                    self.send_error_json(404, "not_found", "해당 타임캡슐을 찾을 수 없어요.")
                    return
                owner = tree.get("owner", "")
                del store["trees"][tree_id]
                if owner and owner in store["users"]:
                    del store["users"][owner]
                if owner:
                    store["sessions"] = {
                        k: v for k, v in store["sessions"].items()
                        if not (isinstance(v, dict) and v.get("username") == owner)
                    }
                try:
                    save_store(store)
                except OSError:
                    self.send_error_json(500, "save_failed", "삭제하지 못했어요.")
                    return
                trees_left = len(store["trees"])
            remove_push_for_tree(tree_id)
            self.send_json(200, {"ok": True, "deleted_tree": tree_id, "trees": trees_left})
            return

        prefix = "/api/xmas/"
        if not path.startswith(prefix):
            self.send_error_json(404, "not_found", "not found")
            return

        if not token:
            self.send_error_json(401, "unauthorized", "로그인이 필요해요.")
            return
        item_id = path[len(prefix):]
        if "/" in item_id or not ID_RE.match(item_id):
            self.send_error_json(400, "bad_id", "잘못된 id예요.")
            return

        with LOCK:
            store = load_store()
            prune_sessions(store)
            admin = self.is_admin_token(token)
            user = "" if admin else session_user(store, token)
            if not admin and not user:
                self.send_error_json(403, "forbidden", "권한이 없어요.")
                return

            found_tree = None
            found_item = None
            for tid, tree in store["trees"].items():
                for it in tree.get("items", []):
                    if it.get("id") == item_id:
                        found_tree = tree
                        found_item = it
                        break
                if found_item is not None:
                    break
            if found_item is None:
                self.send_error_json(404, "not_found", "해당 한마디를 찾을 수 없어요.")
                return
            if not admin and found_tree.get("owner") != user:
                self.send_error_json(403, "forbidden", "이 한마디를 삭제할 권한이 없어요.")
                return

            remaining = [it for it in found_tree["items"] if it.get("id") != item_id]
            found_tree["items"] = remaining
            try:
                save_store(store)
            except OSError:
                self.send_error_json(500, "save_failed", "삭제하지 못했어요.")
                return

        self.send_json(
            200,
            {
                "ok": True,
                "deleted": item_id,
                "tree_id": found_tree.get("id"),
                "count": len(remaining),
            },
        )


class XmasHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        if not DATA_FILE.exists():
            try:
                save_store(new_store())
            except OSError as exc:
                print(f"  [warn] 초기 저장 파일 생성 실패: {exc}", flush=True)
        if not FEEDBACK_FILE.exists():
            try:
                save_feedback([])
            except OSError as exc:
                print(f"  [warn] 피드백 파일 생성 실패: {exc}", flush=True)
    with PUSH_LOCK:
        if not PUSH_FILE.exists():
            try:
                save_push({"trees": {}})
            except OSError as exc:
                print(f"  [warn] 푸시 구독 파일 생성 실패: {exc}", flush=True)
    try:
        keys = get_vapid_keys()
        if keys is None:
            print("  [warn] Web Push 비활성: cryptography 없음", flush=True)
        else:
            print(f"  push  : VAPID ready ({keys['public_b64'][:12]}…)", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"  [warn] VAPID 초기화 실패: {exc}", flush=True)
    server = XmasHTTPServer((HOST, PORT), XmasHandler)
    print(f"welcome-2027 server listening on http://{HOST}:{PORT}", flush=True)
    print(f"  index : {INDEX_FILE}", flush=True)
    print(f"  data  : {DATA_FILE}", flush=True)
    print(f"  unlock: {UNLOCK_AT_ISO}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
