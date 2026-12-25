"""GitHub operations used by the interactive shell."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, TypeVar

from gitnox.auth import AuthError, get_token

T = TypeVar("T")

PERMISSIONS = ("pull", "push", "admin", "maintain", "triage")


class CommandError(Exception):
    """Expected, user-facing failure for a shell command."""


class AccessDenied(CommandError):
    """GitHub 403 that needs a token-permission or SSO fix."""

    def __init__(self, message: str, action: str, mode: str) -> None:
        super().__init__(message)
        self.action = action
        self.mode = mode


@dataclass(frozen=True)
class RepoInfo:
    name: str
    visibility: str
    stars: int
    updated_at: str
    full_name: str


@dataclass(frozen=True)
class TreeEntry:
    name: str
    path: str
    kind: str
    size: int


@dataclass(frozen=True)
class TreeListing:
    path: str
    kind: str
    entries: list[TreeEntry]


@dataclass(frozen=True)
class RepoSettings:
    name: str
    full_name: str
    visibility: str
    description: str
    homepage: str
    default_branch: str
    has_issues: bool
    has_wiki: bool


def _client(token: str):
    from github import Auth, Github

    from gitnox.auth import ignore_broken_cert_paths

    ignore_broken_cert_paths()
    return Github(
        auth=Auth.Token(token),
        timeout=20,
        retry=0,
        per_page=100,
        seconds_between_requests=0.05,
        seconds_between_writes=0.05,
        user_agent="gitnox",
    )


def _github_detail(exc: Exception) -> tuple[Optional[int], str]:
    status = getattr(exc, "status", None)
    data = getattr(exc, "data", None)
    message = ""
    if isinstance(data, dict):
        message = str(data.get("message") or "").strip()
        errors = data.get("errors") or []
        bits: list[str] = []
        if isinstance(errors, list):
            for err in errors:
                if isinstance(err, dict):
                    bit = str(err.get("message") or err.get("code") or "").strip()
                    field = err.get("field")
                    if field and bit:
                        bits.append(f"{field}: {bit}")
                    elif bit:
                        bits.append(bit)
                elif err:
                    bits.append(str(err))
        if bits:
            message = f"{message} {'; '.join(bits)}".strip()
    return status, message


def _github_message(exc: Exception) -> str:
    status, message = _github_detail(exc)
    if status == 401:
        return "GitHub rejected the saved token. Run login with a new personal access token."
    if status == 403:
        low = message.lower()
        if "rate limit" in low:
            detail = f" {message}" if message else ""
            return f"GitHub rate limit (403).{detail} Wait a minute, then run the same command again."
        lead = "GitHub refused this action (403)."
        if message:
            lead = f"{lead} {message.replace('[', chr(92) + '[')}"
        return lead
    if status == 404:
        return message or "Repository or user was not found, or this token cannot see it."
    if status == 422:
        return message or "GitHub rejected those values."
    if message:
        return f"GitHub error ({status}): {message}" if status else f"GitHub error: {message}"
    text = str(exc).strip() or exc.__class__.__name__
    return f"GitHub error ({status}): {text}" if status else f"GitHub error: {text}"


def _access_error(exc: Exception, action: str) -> CommandError:
    _status, message = _github_detail(exc)
    low = message.lower()
    if "rate limit" in low:
        return CommandError(_github_message(exc))
    safe = message.replace("[", "\\[")
    lead = "GitHub refused this action (403)."
    if safe:
        lead = f"{lead} {safe}"
    mode = "sso" if any(word in low for word in ("saml", "single sign-on", "sso")) else "permission"
    return AccessDenied(lead, action or "command", mode)


def _networkish(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    low = text.lower()
    hints = (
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
    if any(hint in low for hint in hints):
        return f"Could not reach GitHub. {text}"
    return f"Unexpected error: {text}"


def _run(fn: Callable[[], T], action: str = "") -> T:
    try:
        from github.GithubException import GithubException
    except Exception as exc:
        raise CommandError(f"PyGithub is not available: {exc}") from exc
    try:
        return fn()
    except CommandError:
        raise
    except AuthError as exc:
        raise CommandError(str(exc)) from exc
    except GithubException as exc:
        if getattr(exc, "status", None) == 403:
            raise _access_error(exc, action) from exc
        raise CommandError(_github_message(exc)) from exc
    except Exception as exc:
        raise CommandError(_networkish(exc)) from exc


def _session():
    token = get_token()
    if not token:
        raise CommandError("Not logged in. Run: login")

    def open_session():
        client = _client(token)
        try:
            me = client.get_user()
            login = me.login
            if not login:
                raise CommandError("GitHub did not return a username for the saved token.")
            return client, me, str(login)
        except Exception:
            try:
                client.close()
            except Exception:
                pass
            raise

    return _run(open_session, "login")


def _full_name(login: str, repo_name: str) -> str:
    name = (repo_name or "").strip()
    if not name:
        raise CommandError("Repository name is required.")
    if " " in name:
        raise CommandError("Repository name cannot contain spaces. Quote it if you passed one by mistake.")
    if name.startswith("/"):
        raise CommandError(f"Not a repository name: {name}")
    return name if "/" in name else f"{login}/{name}"


def _visibility(repo: object) -> str:
    vis = getattr(repo, "visibility", None)
    if vis in ("public", "private", "internal"):
        return str(vis)
    return "private" if getattr(repo, "private", False) else "public"


def _stamp(repo: object) -> str:
    updated = getattr(repo, "updated_at", None)
    if updated is None:
        return "—"
    try:
        return updated.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(updated)


def _entries_from_items(items: object) -> tuple[str, list[TreeEntry]]:
    if isinstance(items, list):
        rows: list[TreeEntry] = []
        for item in items:
            rows.append(
                TreeEntry(
                    name=str(getattr(item, "name", "")),
                    path=str(getattr(item, "path", "")),
                    kind=str(getattr(item, "type", "file") or "file"),
                    size=int(getattr(item, "size", 0) or 0),
                )
            )
        rows.sort(key=lambda entry: (entry.kind != "dir", entry.name.lower()))
        return "dir", rows
    entry = TreeEntry(
        name=str(getattr(items, "name", "")),
        path=str(getattr(items, "path", "")),
        kind=str(getattr(items, "type", "file") or "file"),
        size=int(getattr(items, "size", 0) or 0),
    )
    return "file", [entry]


def list_repos() -> list[RepoInfo]:
    client, me, _login = _session()
    try:
        def collect() -> list[RepoInfo]:
            rows: list[RepoInfo] = []
            for repo in me.get_repos(type="owner", sort="updated", direction="desc"):
                rows.append(
                    RepoInfo(
                        name=str(repo.name),
                        visibility=_visibility(repo),
                        stars=int(getattr(repo, "stargazers_count", 0) or 0),
                        updated_at=_stamp(repo),
                        full_name=str(repo.full_name),
                    )
                )
            return rows

        return _run(collect, "list")
    finally:
        try:
            client.close()
        except Exception:
            pass


def create_repo(name: str, private: bool = True) -> str:
    cleaned = (name or "").strip()
    if not cleaned or "/" in cleaned or " " in cleaned:
        raise CommandError("Pass a single repository name, without a slash or spaces.")
    client, me, _login = _session()
    try:
        def create() -> str:
            repo = me.create_repo(cleaned, private=private)
            url = getattr(repo, "html_url", None) or repo.full_name
            return str(url)

        return _run(create, "create")
    finally:
        try:
            client.close()
        except Exception:
            pass


def delete_repo(name: str) -> str:
    client, _me, login = _session()
    full = _full_name(login, name)
    try:
        def delete() -> str:
            client.get_repo(full).delete()
            return full

        return _run(delete, "delete")
    finally:
        try:
            client.close()
        except Exception:
            pass


def set_visibility(name: str, public: bool) -> str:
    client, _me, login = _session()
    full = _full_name(login, name)
    try:
        def edit() -> str:
            client.get_repo(full).edit(private=not public)
            return "public" if public else "private"

        return _run(edit, "visibility")
    finally:
        try:
            client.close()
        except Exception:
            pass


def add_contributor(name: str, username: str, permission: str = "push") -> str:
    user = (username or "").strip().lstrip("@")
    if not user:
        raise CommandError("Username is required.")
    perm = (permission or "push").strip().lower()
    if perm not in PERMISSIONS:
        raise CommandError("Permission must be one of: " + ", ".join(PERMISSIONS))
    client, _me, login = _session()
    full = _full_name(login, name)
    try:
        def invite() -> str:
            client.get_repo(full).add_to_collaborators(user, permission=perm)
            return perm

        return _run(invite, "add_contributor")
    finally:
        try:
            client.close()
        except Exception:
            pass


def remove_contributor(name: str, username: str) -> None:
    user = (username or "").strip().lstrip("@")
    if not user:
        raise CommandError("Username is required.")
    client, _me, login = _session()
    full = _full_name(login, name)
    try:
        def remove() -> None:
            client.get_repo(full).remove_from_collaborators(user)

        _run(remove, "remove_contributor")
    finally:
        try:
            client.close()
        except Exception:
            pass


def transfer_repo(name: str, new_owner: str) -> str:
    owner = (new_owner or "").strip().lstrip("@")
    if not owner:
        raise CommandError("New owner is required.")
    client, _me, login = _session()
    full = _full_name(login, name)
    try:
        def transfer() -> str:
            accepted = client.get_repo(full).transfer_ownership(owner)
            if accepted is False:
                raise CommandError("GitHub did not accept the transfer.")
            return full

        return _run(transfer, "transfer")
    finally:
        try:
            client.close()
        except Exception:
            pass


def repo_settings(name: str) -> RepoSettings:
    client, _me, login = _session()
    full = _full_name(login, name)
    try:
        def collect() -> RepoSettings:
            repo = client.get_repo(full)
            return RepoSettings(
                name=str(repo.name),
                full_name=str(repo.full_name),
                visibility=_visibility(repo),
                description=str(getattr(repo, "description", "") or ""),
                homepage=str(getattr(repo, "homepage", "") or ""),
                default_branch=str(getattr(repo, "default_branch", "") or ""),
                has_issues=bool(getattr(repo, "has_issues", False)),
                has_wiki=bool(getattr(repo, "has_wiki", False)),
            )

        return _run(collect, "settings")
    finally:
        try:
            client.close()
        except Exception:
            pass


def update_settings(name: str, **changes: object) -> None:
    allowed = {"description", "homepage", "has_issues", "has_wiki", "private", "default_branch"}
    if not changes or set(changes) - allowed:
        raise CommandError("Nothing to change.")
    client, _me, login = _session()
    full = _full_name(login, name)
    try:
        def edit() -> None:
            client.get_repo(full).edit(**changes)

        _run(edit, "settings")
    finally:
        try:
            client.close()
        except Exception:
            pass


def resolve_repo_and_path(spec: str) -> tuple[str, str]:
    """Return ``(repo_name, path_inside)`` for ``repo``, ``repo/dir``, or ``owner/repo/dir``."""
    cleaned = (spec or "").strip().strip("/")
    if not cleaned or cleaned in {".", ".."}:
        raise CommandError("Name a repository.")
    client, _me, login = _session()
    try:
        def resolve() -> tuple[str, str]:
            from github.GithubException import GithubException

            pieces = [piece for piece in cleaned.split("/") if piece not in {"", "."}]
            for count in range(len(pieces), 0, -1):
                candidate = "/".join(pieces[:count])
                full = candidate if "/" in candidate else f"{login}/{candidate}"
                try:
                    repo = client.get_repo(full)
                except GithubException as exc:
                    if getattr(exc, "status", None) != 404:
                        raise
                    continue
                return str(repo.name), "/".join(pieces[count:])
            raise CommandError(f"No such repository or path: {cleaned}")

        return _run(resolve, "ls")
    finally:
        try:
            client.close()
        except Exception:
            pass


def list_tree(repo_name: str, path: str = "") -> TreeListing:
    client, _me, login = _session()
    full = _full_name(login, repo_name)
    clean = (path or "").strip("/")
    try:
        def collect() -> TreeListing:
            from github.GithubException import GithubException

            repo = client.get_repo(full)
            try:
                items = repo.get_contents(clean or "")
            except GithubException as exc:
                status = getattr(exc, "status", None)
                data = getattr(exc, "data", None)
                message = ""
                if isinstance(data, dict):
                    message = str(data.get("message") or "")
                if status == 404 and (not clean or "empty" in message.lower()):
                    return TreeListing(path=clean, kind="dir", entries=[])
                raise
            kind, entries = _entries_from_items(items)
            return TreeListing(path=clean, kind=kind, entries=entries)

        return _run(collect, "ls")
    finally:
        try:
            client.close()
        except Exception:
            pass


def read_text(repo_name: str, path: str, limit: int = 200_000) -> str:
    cleaned = (path or "").strip("/")
    if not cleaned:
        raise CommandError("Name a file.")
    client, _me, login = _session()
    full = _full_name(login, repo_name)
    try:
        def collect() -> str:
            repo = client.get_repo(full)
            item = repo.get_contents(cleaned)
            if isinstance(item, list) or str(getattr(item, "type", "")) == "dir":
                raise CommandError(f"Not a file: {cleaned}")
            size = int(getattr(item, "size", 0) or 0)
            if size > limit:
                raise CommandError(
                    f"{cleaned} is {size} bytes. Refusing to print files over {limit} bytes."
                )
            data = getattr(item, "decoded_content", None)
            if not isinstance(data, (bytes, bytearray)):
                raise CommandError(f"Could not read {cleaned}.")
            if b"\0" in bytes(data)[:1024]:
                raise CommandError(f"{cleaned} looks like a binary file. Not shown.")
            return bytes(data).decode("utf-8", errors="replace")

        return _run(collect, "cat")
    finally:
        try:
            client.close()
        except Exception:
            pass
