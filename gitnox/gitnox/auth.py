"""Token storage and GitHub credential checks.

The personal access token is stored in the OS keyring when that backend
answers quickly. If the keyring is missing, errors, or hangs (common on WSL,
SSH, and headless Linux), the token is written to ``~/.gitnox/config.json``
with mode ``0600``.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
import threading
from pathlib import Path
from typing import Any, Optional

SERVICE_NAME = "gitnox"
ACCOUNT_NAME = "github_pat"

_CERT_ENV_VARS = ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")


def ignore_broken_cert_paths() -> None:
    """Drop CA-bundle variables that point at a missing file.

    PostgreSQL's Windows installer sets these to a certificate path that is
    often not there. Python then refuses every HTTPS call, including token
    validation. A path that really exists is left alone.
    """
    for name in _CERT_ENV_VARS:
        value = os.environ.get(name)
        if not value:
            continue
        if os.path.isfile(value) or os.path.isdir(value):
            continue
        os.environ.pop(name, None)
    _repair_requests_ca_bundle()


def _repair_requests_ca_bundle() -> None:
    if "requests" not in sys.modules:
        return
    try:
        import certifi
    except Exception:
        return
    good = certifi.where()
    for module_name in ("requests.certs", "requests.utils"):
        module = sys.modules.get(module_name)
        if module is None:
            continue
        current = getattr(module, "DEFAULT_CA_BUNDLE_PATH", None)
        if current and not os.path.isfile(str(current)):
            module.DEFAULT_CA_BUNDLE_PATH = good


ignore_broken_cert_paths()


def config_dir() -> Path:
    return Path.home() / ".gitnox"


def config_path() -> Path:
    return config_dir() / "config.json"


def repo_cache_path() -> Path:
    return config_dir() / "repos.json"

_KEYRING_TIMEOUT = 1.5
_keyring_ok: Optional[bool] = None


class AuthError(Exception):
    """User-facing auth failure.

    ``kind`` is ``auth`` (token rejected), ``network`` (GitHub unreachable),
    or ``error`` (anything else).
    """

    def __init__(self, message: str, kind: str = "error", action: str = "", mode: str = "") -> None:
        super().__init__(message)
        self.kind = kind
        self.action = action
        self.mode = mode


def token_kind(token: Optional[str] = None) -> str:
    """Return ``fine``, ``classic``, ``oauth``, or ``unknown``. Never returns the token."""
    if token is None:
        try:
            token = get_token() or ""
        except Exception:
            token = ""
    token = (token or "").strip()
    if token.startswith("github_pat_"):
        return "fine"
    if token.startswith("ghp_"):
        return "classic"
    if token.startswith(("gho_", "ghu_", "ghs_", "ghr_")):
        return "oauth"
    return "unknown"


_WHY = {
    "delete": "delete needs permission to administer the repository.",
    "visibility": "visibility needs permission to administer the repository.",
    "settings": "settings needs permission to administer the repository.",
    "ls": "ls needs permission to read repository contents.",
    "cat": "cat needs permission to read repository contents.",
    "transfer": "transfer into an organization needs admin:org.",
    "list": "list needs this token to see those repositories.",
    "create": "create needs permission to create repositories.",
    "add_contributor": "add_contributor needs permission to administer the repository.",
    "remove_contributor": "remove_contributor needs permission to administer the repository.",
    "login": "GitHub refused this token.",
}

_FINE_NEED = {
    "delete": "Repository access: this repository, or All repositories. Administration: Read and write.",
    "visibility": "Repository access: this repository. Administration: Read and write.",
    "settings": "Repository access: this repository. Administration: Read and write.",
    "add_contributor": "Repository access: this repository. Administration: Read and write.",
    "remove_contributor": "Repository access: this repository. Administration: Read and write.",
    "transfer": "Repository access: this repository. Administration: Read and write.",
    "ls": "Repository access: this repository. Contents: Read and write.",
    "cat": "Repository access: this repository. Contents: Read and write.",
    "list": "Repository access: All repositories, or each repository you want listed.",
    "create": "Repository access: All repositories, so new repositories are included.",
    "login": "Repository access must include the repositories you use. Contents: Read and write. Administration: Read and write.",
}

_CLASSIC_NEED = {
    "delete": "Turn on repo and delete_repo.",
    "visibility": "Turn on repo.",
    "settings": "Turn on repo.",
    "add_contributor": "Turn on repo.",
    "remove_contributor": "Turn on repo.",
    "transfer": "Turn on repo and admin:org. admin:org is required to transfer into an organization.",
    "ls": "Turn on repo so this token can read private files.",
    "cat": "Turn on repo so this token can read private files.",
    "list": "Turn on repo.",
    "create": "Turn on repo.",
    "login": "Turn on repo and delete_repo.",
}


def token_fix_steps(kind: str, action: str, mode: str) -> str:
    """Plain-text steps for a 403. Does not include the token."""
    why = _WHY.get(action, "This token cannot do that action.")
    if mode == "sso":
        return "\n".join(
            (
                why,
                "The token is valid. This organization still needs SSO authorization.",
                "1. Open https://github.com/settings/tokens",
                "2. Click the token you use with gitnox.",
                "3. Open Configure SSO and choose Authorize for that organization.",
                "Do not change scopes. Authorization is the whole fix.",
            )
        )
    if kind == "oauth":
        return "\n".join(
            (
                why,
                "This is an OAuth token from browser login. It cannot be edited on the token page.",
                "1. Open https://github.com/settings/tokens",
                "2. Create a personal access token with access to this repository.",
                "3. Copy that token and paste it when gitnox asks.",
            )
        )
    if kind == "fine":
        need = _FINE_NEED.get(
            action,
            "Repository access: this repository or All repositories. Contents: Read and write. Administration: Read and write.",
        )
        return "\n".join(
            (
                why,
                "Saved token type: fine-grained (github_pat_).",
                "1. Open https://github.com/settings/tokens?type=beta",
                "2. Click that token.",
                f"3. {need}",
                "4. Click Update token. Copy it if GitHub shows a new value.",
            )
        )
    if kind == "classic":
        need = _CLASSIC_NEED.get(action, "Turn on repo.")
        return "\n".join(
            (
                why,
                "Saved token type: classic (ghp_).",
                "1. Open https://github.com/settings/tokens",
                "2. Click that token.",
                f"3. {need}",
                "4. Click Update token. Copy it if GitHub shows a new value.",
            )
        )
    need = _CLASSIC_NEED.get(action, "Grant access to the repository this command uses.")
    return "\n".join(
        (
            why,
            "1. Open https://github.com/settings/tokens",
            "2. Click the token you pasted into gitnox.",
            f"3. {need}",
            "4. Click Update token. Copy it if GitHub shows a new value.",
        )
    )


def _call_with_timeout(fn: Any, timeout: float) -> Any:
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 — re-raised to caller
            box["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise TimeoutError("keyring timed out")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def keyring_usable() -> bool:
    """True when the OS keyring can answer a read within a short timeout."""
    global _keyring_ok
    if _keyring_ok is not None:
        return _keyring_ok

    def probe() -> bool:
        import keyring

        backend = keyring.get_keyring()
        name = type(backend).__name__.lower()
        if "fail" in name or "null" in name:
            return False
        priority = getattr(backend, "priority", 1)
        try:
            if float(priority) <= 0:
                return False
        except (TypeError, ValueError):
            pass
        keyring.get_password(SERVICE_NAME, ACCOUNT_NAME)
        return True

    try:
        _keyring_ok = bool(_call_with_timeout(probe, _KEYRING_TIMEOUT))
    except Exception:
        _keyring_ok = False
    return _keyring_ok


def _read_config() -> dict[str, Any]:
    try:
        if not config_path().is_file():
            return {}
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_config(data: dict[str, Any]) -> None:
    config_dir().mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(config_dir(), 0o700)
    except OSError:
        pass
    payload = json.dumps(data, indent=2) + "\n"
    tmp = config_path().with_suffix(".json.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, config_path())
    os.chmod(config_path(), 0o600)


def _tighten_config_perms() -> None:
    try:
        if config_path().is_file():
            os.chmod(config_path(), 0o600)
        if config_dir().is_dir():
            os.chmod(config_dir(), 0o700)
    except OSError:
        pass


def get_token() -> Optional[str]:
    if keyring_usable():
        try:
            import keyring

            stored = _call_with_timeout(
                lambda: keyring.get_password(SERVICE_NAME, ACCOUNT_NAME),
                _KEYRING_TIMEOUT,
            )
            if isinstance(stored, str) and stored.strip():
                return stored.strip()
        except Exception:
            pass
    token = _read_config().get("token")
    if isinstance(token, str) and token.strip():
        return token.strip()
    return None


def get_cached_login() -> Optional[str]:
    login = _read_config().get("login")
    if isinstance(login, str) and login.strip():
        return login.strip()
    return None


def _phrase_parts(data: dict[str, Any]) -> Optional[tuple[str, str]]:
    salt = data.get("confirm_salt")
    digest = data.get("confirm_hash")
    if isinstance(salt, str) and isinstance(digest, str) and salt and digest:
        return salt, digest
    return None


def has_confirm_phrase() -> bool:
    return _phrase_parts(_read_config()) is not None


def set_confirm_phrase(phrase: str) -> None:
    """Store a hash of the local confirm phrase. The phrase itself is not saved."""
    phrase = (phrase or "").strip()
    if len(phrase) < 4:
        raise AuthError("Confirm phrase must be at least 4 characters.")
    lowered = phrase.lower()
    if lowered.startswith(("ghp_", "gho_", "github_pat_")):
        raise AuthError("Don't use the GitHub token as the confirm phrase.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", phrase.encode("utf-8"), bytes.fromhex(salt), 120_000).hex()
    current = _read_config()
    current["confirm_salt"] = salt
    current["confirm_hash"] = digest
    _write_config(current)


def check_confirm_phrase(phrase: str) -> bool:
    parts = _phrase_parts(_read_config())
    if parts is None:
        return False
    salt, digest = parts
    try:
        check = hashlib.pbkdf2_hmac(
            "sha256",
            (phrase or "").strip().encode("utf-8"),
            bytes.fromhex(salt),
            120_000,
        ).hex()
    except ValueError:
        return False
    return secrets.compare_digest(check, digest)


def _pin_parts(data: dict[str, Any]) -> Optional[tuple[str, str]]:
    salt = data.get("pin_salt")
    digest = data.get("pin_hash")
    if isinstance(salt, str) and isinstance(digest, str) and salt and digest:
        return salt, digest
    return None


def has_pin() -> bool:
    return _pin_parts(_read_config()) is not None


def set_pin(pin: str) -> None:
    """Store a hash of a 4-digit PIN. The PIN itself is not saved."""
    pin = (pin or "").strip()
    if len(pin) != 4 or not pin.isdigit():
        raise AuthError("PIN must be 4 digits.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), 120_000).hex()
    current = _read_config()
    current["pin_salt"] = salt
    current["pin_hash"] = digest
    current.pop("pin_fails", None)
    _write_config(current)


def check_pin(pin: str) -> bool:
    parts = _pin_parts(_read_config())
    if parts is None:
        return False
    salt, digest = parts
    try:
        check = hashlib.pbkdf2_hmac(
            "sha256",
            (pin or "").strip().encode("utf-8"),
            bytes.fromhex(salt),
            120_000,
        ).hex()
    except ValueError:
        return False
    return secrets.compare_digest(check, digest)


def pin_failures() -> int:
    raw = _read_config().get("pin_fails")
    try:
        count = int(raw)
    except (TypeError, ValueError):
        return 0
    return count if count > 0 else 0


def set_pin_failures(count: int) -> None:
    current = _read_config()
    if count <= 0:
        if "pin_fails" not in current:
            return
        current.pop("pin_fails", None)
    else:
        current["pin_fails"] = int(count)
    _write_config(current)


def clear_pin() -> None:
    current = _read_config()
    if "pin_salt" not in current and "pin_hash" not in current:
        return
    current.pop("pin_salt", None)
    current.pop("pin_hash", None)
    _write_config(current)


def github_client_id() -> Optional[str]:
    env = os.environ.get("GITNOX_GITHUB_CLIENT_ID", "").strip()
    if env:
        return env
    stored = _read_config().get("github_client_id")
    if isinstance(stored, str) and stored.strip():
        return stored.strip()
    return None


def save_token(token: str, login: Optional[str] = None) -> str:
    """Persist ``token``. Returns ``keyring`` or ``file``."""
    token = (token or "").strip()
    if not token:
        raise AuthError("Token is empty.")
    backend = "file"
    if keyring_usable():
        try:
            import keyring

            _call_with_timeout(
                lambda: keyring.set_password(SERVICE_NAME, ACCOUNT_NAME, token),
                _KEYRING_TIMEOUT,
            )
            backend = "keyring"
        except Exception:
            backend = "file"
    current = _read_config()
    if backend == "keyring":
        current.pop("token", None)
    else:
        current["token"] = token
    current["storage"] = backend
    if login:
        current["login"] = login.strip()
    _write_config(current)
    return backend


def clear_token() -> None:
    if keyring_usable():
        try:
            import keyring
            from keyring.errors import PasswordDeleteError

            def _delete() -> None:
                try:
                    keyring.delete_password(SERVICE_NAME, ACCOUNT_NAME)
                except PasswordDeleteError:
                    pass

            _call_with_timeout(_delete, _KEYRING_TIMEOUT)
        except Exception:
            pass
    try:
        if config_path().exists():
            config_path().unlink()
    except OSError:
        pass
    try:
        if repo_cache_path().exists():
            repo_cache_path().unlink()
    except OSError:
        pass


def load_repo_cache() -> list[str]:
    try:
        if not repo_cache_path().is_file():
            return []
        data = json.loads(repo_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    names: list[str] = []
    for item in data:
        if isinstance(item, str) and item.strip() and item not in names:
            names.append(item.strip())
    return names


def save_repo_cache(names: list[str]) -> None:
    clean: list[str] = []
    for name in names:
        if isinstance(name, str) and name.strip() and name.strip() not in clean:
            clean.append(name.strip())
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        os.chmod(config_dir(), 0o700)
        payload = json.dumps(clean, indent=2) + "\n"
        fd = os.open(str(repo_cache_path()), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, payload.encode("utf-8"))
        finally:
            os.close(fd)
        os.chmod(repo_cache_path(), 0o600)
    except OSError:
        pass


def password_login(username: str, password: str, otp: Optional[str] = None) -> str:
    """Sign in with a GitHub username and password.

    GitHub answers 401 with ``X-GitHub-OTP: required`` when the account has
    two-factor authentication. That raises ``AuthError`` with kind ``otp``.
    Call again with the authenticator or SMS code. On success, returns a token.
    """
    import base64
    import urllib.error
    import urllib.request

    username = (username or "").strip()
    password = password or ""
    if not username or not password:
        raise AuthError("Username and password are required.", kind="auth")

    def call(url: str, method: str, body: Optional[bytes]) -> dict:
        pair = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {pair}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "gitnox",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        if otp and otp.strip():
            headers["X-GitHub-OTP"] = otp.strip()
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read().decode("utf-8")
                parsed = json.loads(raw) if raw.strip() else {}
                return parsed if isinstance(parsed, dict) else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            otp_header = ""
            try:
                otp_header = exc.headers.get("X-GitHub-OTP", "") or ""
            except Exception:
                otp_header = ""
            message = ""
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    message = str(parsed.get("message") or "").strip()
            except (ValueError, json.JSONDecodeError):
                message = raw.strip()[:180]
            if exc.code == 401 and "required" in otp_header.lower():
                if "sms" in otp_header.lower():
                    where = "the SMS code GitHub sent"
                else:
                    where = "your authenticator app"
                raise AuthError(f"Two-factor code required from {where}.", kind="otp") from exc
            if exc.code in (401, 403):
                raise AuthError(
                    "GitHub rejected this username and password. "
                    "github.com does not start two-factor for an app password, so choose Access token and paste one. "
                    "gitnox asks for the authenticator or SMS code when GitHub sends a two-factor challenge.",
                    kind="auth",
                ) from exc
            if exc.code in (404, 410):
                raise AuthError("GitHub will not create a token from a password.", kind="auth") from exc
            raise AuthError(
                f"GitHub login failed (HTTP {exc.code}).{(' ' + message) if message else ''}",
                kind="error",
            ) from exc
        except AuthError:
            raise
        except Exception as exc:
            text = str(exc).strip() or exc.__class__.__name__
            low = text.lower()
            if any(
                hint in low
                for hint in (
                    "timed out",
                    "timeout",
                    "connection",
                    "name or service",
                    "temporary failure",
                    "network",
                    "unreachable",
                    "nodename",
                    "ssl",
                )
            ):
                raise AuthError(f"Could not reach GitHub to sign in. {text}", kind="network") from exc
            raise AuthError(f"Could not sign in: {text}") from exc

    call("https://api.github.com/user", "GET", None)
    lowered = password.strip().lower()
    if lowered.startswith(("ghp_", "gho_", "github_pat_")):
        return password.strip()
    try:
        minted = call(
            "https://api.github.com/authorizations",
            "POST",
            json.dumps({"note": "gitnox", "scopes": ["repo", "delete_repo"]}).encode("utf-8"),
        )
    except AuthError as exc:
        if exc.kind == "otp":
            raise
        raise AuthError(
            "GitHub accepted the account but will not create a token from a password. Choose Access token and paste one.",
            kind="auth",
        ) from exc
    token = minted.get("token") if isinstance(minted, dict) else None
    if not isinstance(token, str) or not token.strip():
        raise AuthError(
            "GitHub accepted the account but did not return a token. Choose Access token and paste one.",
            kind="auth",
        )
    return token.strip()


def _post_form(url: str, fields: dict[str, str]) -> dict[str, Any]:
    import urllib.error
    import urllib.parse
    import urllib.request

    body = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "gitnox",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception as exc:
        text = str(exc).strip() or exc.__class__.__name__
        low = text.lower()
        if any(hint in low for hint in ("timed out", "timeout", "connection", "network", "unreachable", "name or service")):
            raise AuthError(f"Could not reach GitHub. {text}", kind="network") from exc
        raise AuthError(f"Could not reach GitHub. {text}") from exc
    try:
        parsed = json.loads(raw) if raw.strip() else {}
    except (ValueError, json.JSONDecodeError) as exc:
        raise AuthError("GitHub returned a response gitnox could not read.", kind="error") from exc
    return parsed if isinstance(parsed, dict) else {}


def start_device_flow(client_id: str) -> dict[str, Any]:
    """Begin GitHub's browser login. Returns the device-code payload."""
    data = _post_form(
        "https://github.com/login/device/code",
        {"client_id": client_id, "scope": "repo delete_repo"},
    )
    if not data.get("device_code") or not data.get("user_code"):
        detail = data.get("error_description") or data.get("error") or "no device code"
        raise AuthError(f"GitHub did not start browser login. {detail}", kind="auth")
    return data


def poll_device_flow(client_id: str, device_code: str) -> str:
    """Return an access token, or raise ``AuthError``.

    Kind ``pending`` means the user has not finished in the browser yet.
    Kind ``slow`` means GitHub asked us to wait longer.
    """
    data = _post_form(
        "https://github.com/login/oauth/access_token",
        {
            "client_id": client_id,
            "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        },
    )
    token = data.get("access_token")
    if isinstance(token, str) and token.strip():
        return token.strip()
    error = str(data.get("error") or "")
    if error == "authorization_pending":
        raise AuthError("Waiting for GitHub.", kind="pending")
    if error == "slow_down":
        raise AuthError("Waiting for GitHub.", kind="slow")
    if error in {"expired_token", "expired"}:
        raise AuthError("The GitHub login code expired. Start login again.", kind="auth")
    if error == "access_denied":
        raise AuthError("GitHub login was denied.", kind="auth")
    detail = data.get("error_description") or error or "no token"
    raise AuthError(f"GitHub login failed. {detail}", kind="auth")


def validate_token(token: str) -> str:
    """Return the GitHub login for ``token`` or raise ``AuthError``."""
    token = (token or "").strip().strip('"').strip("'")
    if not token:
        raise AuthError("No token provided.", kind="auth")
    ignore_broken_cert_paths()
    try:
        from github import Auth, Github
        from github.GithubException import BadCredentialsException, GithubException
    except Exception as exc:
        raise AuthError(f"PyGithub is not available: {exc}") from exc

    gh = Github(
        auth=Auth.Token(token),
        timeout=12,
        retry=0,
        per_page=30,
        seconds_between_requests=0,
        seconds_between_writes=0,
        user_agent="gitnox",
    )
    try:
        login = gh.get_user().login
        if not login:
            raise AuthError("GitHub did not return a username for this token.", kind="auth")
        return str(login)
    except BadCredentialsException as exc:
        raise AuthError(
            "GitHub rejected this token. Check that it is a valid personal access token.",
            kind="auth",
        ) from exc
    except GithubException as exc:
        status = getattr(exc, "status", None)
        if status == 401:
            raise AuthError(
                "GitHub rejected this token. Check that it is a valid personal access token.",
                kind="auth",
            ) from exc
        if status == 403:
            data = getattr(exc, "data", None)
            message = ""
            if isinstance(data, dict):
                message = str(data.get("message") or "")
            low = message.lower()
            mode = "sso" if any(word in low for word in ("saml", "single sign-on", "sso")) else "permission"
            lead = "GitHub refused this token (403)."
            if message.strip():
                lead = f"{lead} {message.strip()}"
            raise AuthError(lead, kind="access", action="login", mode=mode) from exc
        data = getattr(exc, "data", None)
        detail = ""
        if isinstance(data, dict) and data.get("message"):
            detail = f" {data['message']}"
        raise AuthError(f"GitHub API error while validating the token.{detail}", kind="error") from exc
    except AuthError:
        raise
    except Exception as exc:
        text = str(exc).strip() or exc.__class__.__name__
        low = text.lower()
        network_hints = (
            "timed out",
            "timeout",
            "connection",
            "name or service",
            "temporary failure",
            "network",
            "unreachable",
            "nodename",
            "ssl",
            "proxy",
            "max retries",
            "failed to establish",
        )
        if any(hint in low for hint in network_hints):
            raise AuthError(f"Could not reach GitHub to validate the token. {text}", kind="network") from exc
        raise AuthError(f"Could not validate token: {text}") from exc
    finally:
        try:
            gh.close()
        except Exception:
            pass


def storage_hint(backend: str) -> str:
    if backend == "keyring":
        return "OS keyring"
    _tighten_config_perms()
    return str(config_path())
