"""판정 대시보드 접근 제어.

6자리 번호를 입력해야 API 응답을 받을 수 있다. 인증에 성공하면 HMAC으로 서명한
토큰을 HttpOnly 쿠키에 담아 주고, 이후 모든 /api 요청에서 그 서명을 확인한다.

- 서명 키는 auth_secret에 저장한다(없으면 생성). 서버를 재시작해도 로그인이 유지된다.
- 번호는 상수 시간 비교로 대조하고, IP별로 시도 횟수를 제한한다.
- 번호는 환경변수 JUDGE_PIN으로 준다. 기본값은 없으며, 없으면 서버가 시작되지 않는다.

주의: HTTP로 서비스하면 번호와 쿠키가 평문으로 오간다. 신뢰할 수 없는 망에
노출한다면 리버스 프록시로 HTTPS를 붙이는 것을 전제로 한다.
"""
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECRET_PATH = HERE / "auth_secret"

PIN = os.environ.get("JUDGE_PIN", "")
if not (PIN.isdigit() and len(PIN) == 6):
    raise RuntimeError("환경변수 JUDGE_PIN에 6자리 숫자 접속 번호를 설정해야 한다.")
COOKIE_NAME = "judge_session"
SESSION_DAYS = 30

# IP별 시도 제한 — 창(WINDOW) 안에서 MAX_ATTEMPTS를 넘기면 창이 지날 때까지 거부한다.
MAX_ATTEMPTS = 10
WINDOW_SECONDS = 300
_attempts: dict[str, list[float]] = {}


def _secret() -> bytes:
    if not SECRET_PATH.exists():
        SECRET_PATH.write_bytes(secrets.token_bytes(32))
        SECRET_PATH.chmod(0o600)
    return SECRET_PATH.read_bytes()


def issue_token() -> str:
    """만료 시각을 담아 서명한 토큰."""
    expires = int(time.time()) + SESSION_DAYS * 86400
    payload = str(expires)
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def token_valid(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    payload, _, sig = token.rpartition(".")
    expected = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        return int(payload) > time.time()
    except ValueError:
        return False


def rate_limited(client_ip: str) -> bool:
    now = time.time()
    hits = [t for t in _attempts.get(client_ip, []) if now - t < WINDOW_SECONDS]
    _attempts[client_ip] = hits
    return len(hits) >= MAX_ATTEMPTS


def record_attempt(client_ip: str) -> None:
    _attempts.setdefault(client_ip, []).append(time.time())


def clear_attempts(client_ip: str) -> None:
    _attempts.pop(client_ip, None)


def pin_matches(candidate: str) -> bool:
    return hmac.compare_digest(str(candidate).strip(), PIN)
