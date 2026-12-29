"""Interactive gitnox shell.

The process always reaches a ``gitnox >`` prompt. Auth failures, network
errors, and unknown flags are reported and control returns to the prompt.
Only ``exit``, ``quit``, and EOF (Ctrl+D) close the shell. Ctrl+C cancels
the current line.
"""

from __future__ import annotations

import getpass
import os
import shlex
import sys
import threading
import time
import webbrowser
from typing import Iterable, Optional

import cmd

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from gitnox import __version__
from gitnox import commands as gh
from gitnox.auth import (
    AuthError,
    check_confirm_phrase,
    check_pin,
    clear_pin,
    clear_token,
    get_cached_login,
    get_token,
    github_client_id,
    has_confirm_phrase,
    has_pin,
    load_repo_cache,
    pin_failures,
    poll_device_flow,
    save_repo_cache,
    save_token,
    set_confirm_phrase,
    set_pin,
    set_pin_failures,
    start_device_flow,
    storage_hint,
    token_fix_steps,
    token_kind,
    validate_token,
)
from gitnox.commands import PERMISSIONS, AccessDenied, CommandError, RepoInfo, RepoSettings, TreeEntry

_HELP_ROWS = (
    ("login [token]", "Validate a PAT, store it, and land at the account root."),
    ("token", "Show login, token type, and whether a PIN is set. Can replace the token."),
    ("logout", "Forget the saved token and go offline."),
    ("ls [path]", "Repos at /. Files inside a repo. A path lists that folder."),
    ("list", "Repositories you own, from any location."),
    ("cd [repo-or-path]", "Enter a repo or folder. cd and cd / return to the account root."),
    ("pwd", "Print the current location."),
    ("cat <file>", "Print a text file. From / use cat <repo>/<file>."),
    ("create <repo> [public|private]", "Create a repository. Asks if you omit public or private."),
    ("settings [repo]", "Show this repo's settings and pick one to change."),
    ("delete [repo]", "Delete after your confirm phrase, then typing delete <repo>."),
    ("visibility [repo] <public|private>", "Change visibility. Inside a repo the name is optional. Asks y/N."),
    ("add_contributor [repo] <user> [perm]", "Invite a collaborator. Asks for a permission, then y/N."),
    ("remove_contributor [repo] <user>", "Remove a collaborator after y/N."),
    ("transfer [repo] <new_owner>", "Transfer after your confirm phrase, then typing the full line."),
    ("phrase", "Set or change the confirm phrase used by delete and transfer."),
    ("help [command]", "Show this guide, or usage for one command."),
    ("exit, quit", "Close the shell. Ctrl+D does the same."),
)


def normalize_invocation(argv: Iterable[str]) -> str:
    """Turn process arguments into one shell line.

    Flags are ignored so ``gitnox --anything`` still opens the shell.
    ``-h`` and ``--help`` become the ``help`` command.
    """
    kept: list[str] = []
    for arg in argv:
        if arg in ("-h", "--help"):
            kept.append("help")
        elif arg.startswith("-"):
            continue
        else:
            kept.append(arg)
    return " ".join(shlex.quote(part) for part in kept)


def _split(arg: str) -> list[str]:
    text = arg.strip()
    if not text:
        return []
    try:
        return shlex.split(text)
    except ValueError as exc:
        raise CommandError(f"Could not parse that line: {exc}") from exc


def _safe_login(name: str) -> str:
    return "".join(ch for ch in name if ch.isprintable() and ch not in "\x01\x02")


class GitNoxShell(cmd.Cmd):
    """Line-oriented GitHub shell."""

    intro = ""

    def __init__(self) -> None:
        super().__init__()
        self.console = Console(highlight=False, soft_wrap=True)
        self.username: Optional[str] = None
        self.repo: Optional[str] = None
        self.path = ""
        self.repo_cache: list[str] = []
        self.entry_cache: list[tuple[str, str]] = []
        self._pending: Optional[tuple[str, str]] = None
        self._hist_enabled = False
        self._identity_started = False

    # --- presentation -------------------------------------------------
    def _location_label(self) -> str:
        if not self.repo:
            return "/"
        safe_repo = _safe_login(self.repo)
        if not self.path:
            return f"/{safe_repo}"
        safe_path = "".join(ch for ch in self.path if ch.isprintable() and ch not in "\x01\x02")
        return f"/{safe_repo}/{safe_path}"

    def _prompt_text(self) -> str:
        if self.username:
            return f"gitnox ({_safe_login(self.username)}) {self._location_label()} > "
        return "gitnox (offline) > "

    def _prompt(self) -> str:
        plain = self._prompt_text()
        if not sys.stdout.isatty() or os.name == "nt":
            return plain
        try:
            import readline  # noqa: F401
        except Exception:
            return plain
        if self.username:
            who = _safe_login(self.username)
            loc = self._location_label()
            return (
                "\001\033[1;36m\002gitnox\001\033[0m\002 "
                f"\001\033[32m\002({who})\001\033[0m\002 "
                f"\001\033[36m\002{loc}\001\033[0m\002 "
                "\001\033[1;36m\002>\001\033[0m\002 "
            )
        return (
            "\001\033[1;36m\002gitnox\001\033[0m\002 "
            "\001\033[33m\002(offline)\001\033[0m\002 "
            "\001\033[1;36m\002>\001\033[0m\002 "
        )

    def _ok(self, text: str) -> None:
        self.console.print(text, style="green")

    def _err(self, text: str) -> None:
        self.console.print(text, style="bold red")

    def _warn(self, text: str) -> None:
        self.console.print(text, style="yellow")

    def _dim(self, text: str) -> None:
        self.console.print(text, style="dim")

    def _flush_pending(self) -> None:
        pending = self._pending
        self._pending = None
        if not pending:
            return
        style, text = pending
        self.console.print(text, style=style)

    def _remember(self, names: Iterable[str]) -> None:
        clean: list[str] = []
        for name in names:
            if name and name not in clean:
                clean.append(name)
        self.repo_cache = clean
        save_repo_cache(clean)

    def _drop_repo(self, name: str) -> None:
        short = name.split("/")[-1]
        self._remember([item for item in self.repo_cache if item != short and item != name])

    def _guard(self, fn) -> None:
        try:
            fn()
        except (CommandError, AuthError) as exc:
            self._report(exc)
        except KeyboardInterrupt:
            self.console.print()
            self._warn("Cancelled.")
        except SystemExit as exc:
            self._warn(f"Ignored an exit attempt ({exc}). Type exit to quit.")
        except Exception as exc:
            self._err(f"Unexpected error: {exc}")

    def prepare(self) -> None:
        """Load cached state and print the banner. Never raises to the caller."""
        try:
            self.repo_cache = load_repo_cache()
        except Exception:
            self.repo_cache = []
        token = None
        cached = None
        try:
            token = get_token()
            cached = get_cached_login()
        except Exception as exc:
            self._warn(f"Could not read saved credentials: {exc}")
        if cached and token:
            self.username = cached
        self.console.print(f"[bold cyan]gitnox[/] [dim]{escape(__version__)}[/]")
        self.console.print("[dim]developed by SoftNox[/]")

    def sign_in_gate(self) -> bool:
        """PIN for a saved sign-in, otherwise Login or Access token."""
        while True:
            try:
                token = get_token()
            except Exception as exc:
                self._warn(f"Could not read the saved token: {exc}")
                token = None
            if token and has_pin():
                result = self._pin_gate(get_cached_login() or "your account")
                if result == "quit":
                    self._dim("Goodbye.")
                    return False
                if result == "ok":
                    cached = get_cached_login()
                    if cached:
                        self.username = cached
                    return True
            elif token:
                self.console.print()
                self._warn("Choose a 4-digit PIN. Next time, gitnox asks for this PIN instead of signing in again.")
                if not self._choose_pin():
                    self._dim("Goodbye.")
                    return False
                cached = get_cached_login()
                if cached:
                    self.username = cached
                return True
            outcome = self._sign_in_menu(bool(get_token()))
            if outcome == "quit":
                self._dim("Goodbye.")
                return False
            if outcome == "ready":
                if not has_pin():
                    self.console.print()
                    self._warn("Choose a 4-digit PIN. Next time, gitnox asks for this PIN instead of signing in again.")
                    if not self._choose_pin():
                        self._dim("Goodbye.")
                        return False
                return True

    def _pin_gate(self, login: str) -> str:
        """Return ``ok``, ``switch``, or ``quit``."""
        who = escape(login)
        self.console.print()
        self.console.print(
            Panel(
                f"Enter the 4-digit PIN for [bold]{who}[/]. Each digit shows as *.\n"
                "[dim]Three wrong PINs sign you out. Type login to sign in as someone else. exit closes gitnox.[/]",
                title="gitnox",
                subtitle="SoftNox",
                border_style="cyan",
                padding=(1, 2),
            )
        )
        tries_left = 3 - pin_failures()
        if tries_left <= 0:
            self._lock_out_pin()
            return "quit"
        while True:
            try:
                pin = self._read_masked("PIN: ")
            except KeyboardInterrupt:
                self.console.print()
                self._dim("Cancelled.")
                continue
            if pin is None:
                return "quit"
            text = pin.strip()
            if text.lower() in {"exit", "quit"}:
                return "quit"
            if text.lower() == "login":
                return "switch"
            if check_pin(text):
                try:
                    set_pin_failures(0)
                except Exception:
                    pass
                self._ok(f"PIN accepted for {login}.")
                return "ok"
            tries_left -= 1
            try:
                set_pin_failures(3 - tries_left)
            except Exception:
                pass
            if tries_left <= 0:
                self._lock_out_pin()
                return "quit"
            noun = "try" if tries_left == 1 else "tries"
            self._err(f"Wrong PIN. {tries_left} {noun} left.")

    def _lock_out_pin(self) -> None:
        """Drop the saved sign-in after repeated wrong PINs."""
        try:
            clear_token()
        except Exception as exc:
            self._warn(f"Could not clear the saved sign-in: {exc}")
        self.username = None
        self.repo = None
        self.path = ""
        self.entry_cache = []
        self._err("Wrong PIN. Signed out.")
        self._warn("Too many wrong PINs. The next launch asks you to sign in again.")

    def _choose_pin(self) -> bool:
        while True:
            first = self._read_masked("PIN (4 digits): ")
            if first is None:
                return False
            first = first.strip()
            if len(first) != 4 or not first.isdigit():
                self._warn("The PIN must be 4 digits.")
                continue
            second = self._read_masked("Repeat PIN: ")
            if second is None:
                return False
            if first != second.strip():
                self._err("PINs did not match.")
                continue
            set_pin(first)
            self._ok("PIN saved on this machine. It is not sent to GitHub.")
            return True

    def _sign_in_menu(self, allow_continue: bool) -> str:
        """Return ``ready``, ``again``, or ``quit``."""
        lines = ["[bold]1.[/] Login", "[bold]2.[/] Access token"]
        if allow_continue:
            who = escape(get_cached_login() or "saved account")
            lines.append(f"[bold]3.[/] Continue as {who}")
        lines.append("")
        lines.append("[dim]Ctrl+C stays on this screen. exit or Ctrl+D closes gitnox.[/]")
        self.console.print()
        self.console.print(
            Panel(
                "\n".join(lines),
                title="gitnox",
                subtitle="SoftNox",
                border_style="cyan",
                padding=(1, 2),
            )
        )
        prompt = "Choose 1, 2, or 3: " if allow_continue else "Choose 1 or 2: "
        try:
            choice = self._read_entry(prompt)
        except KeyboardInterrupt:
            self.console.print()
            self._dim("Cancelled.")
            return "again"
        except EOFError:
            self.console.print()
            return "quit"
        key = choice.strip().lower()
        if key in {"exit", "quit"}:
            return "quit"
        try:
            if key in {"1", "login"}:
                return "ready" if self._login_in_browser() else "again"
            if key in {"2", "token", "access", "accesstoken", "access token"}:
                return "ready" if self._login_with_token() else "again"
            if allow_continue and key in {"3", "continue"}:
                return "again"
        except KeyboardInterrupt:
            self.console.print()
            self._warn("Cancelled. Back at the sign-in screen.")
            return "again"
        except (CommandError, AuthError) as exc:
            self._report(exc)
            return "again"
        except Exception as exc:
            self._err(f"Unexpected error: {exc}")
            return "again"
        self._warn("Choose 1 for login, or 2 for an access token.")
        return "again"

    def _login_in_browser(self) -> bool:
        client_id = github_client_id()
        if not client_id:
            return self._login_via_token_page()
        started = start_device_flow(client_id)
        uri = str(started.get("verification_uri") or "https://github.com/login/device")
        code = str(started.get("user_code") or "")
        interval = int(started.get("interval") or 5)
        expires = int(started.get("expires_in") or 900)
        self.console.print()
        self.console.print(
            Panel(
                "\n".join(
                    (
                        "GitHub is open in your browser. Sign in there.",
                        "Two-factor, if it is on, is asked on that page.",
                        "",
                        f"Code: [bold]{escape(code)}[/]",
                        escape(uri),
                    )
                ),
                title="Login",
                border_style="cyan",
                padding=(1, 2),
            )
        )
        if not _open_browser(uri):
            self._dim("Could not open a browser. Open the link yourself.")
        deadline = time.monotonic() + max(expires, 30)
        device = str(started.get("device_code") or "")
        while time.monotonic() < deadline:
            try:
                time.sleep(max(interval, 1))
                token = poll_device_flow(client_id, device)
            except AuthError as exc:
                if exc.kind == "pending":
                    self.console.print(".", end="")
                    continue
                if exc.kind == "slow":
                    interval += 5
                    continue
                self.console.print()
                raise
            except KeyboardInterrupt:
                self.console.print()
                self._warn("Cancelled.")
                return False
            self.console.print()
            self._finish_sign_in(token)
            return True
        self.console.print()
        self._err("The GitHub login code expired.")
        return False

    def _login_via_token_page(self) -> bool:
        url = "https://github.com/settings/tokens/new?scopes=repo,delete_repo&description=gitnox"
        self.console.print()
        self.console.print(
            Panel(
                "\n".join(
                    (
                        "Opening GitHub in your browser.",
                        "Sign in there. Two-factor, if it is on, is asked on that page.",
                        "Create the token, then paste it here.",
                        "",
                        "[dim]Set GITNOX_GITHUB_CLIENT_ID to finish login in the browser without pasting.[/]",
                    )
                ),
                title="Login",
                border_style="cyan",
                padding=(1, 2),
            )
        )
        self.console.print(url, style="cyan")
        if not _open_browser(url):
            self._dim("Could not open a browser. Open the link yourself.")
        return self._login_with_token()

    def _read_entry(self, prompt: str) -> str:
        self.console.print(prompt, end="")
        try:
            self.console.file.flush()
        except Exception:
            pass
        return input("")

    def _login_with_token(self) -> bool:
        self.console.print()
        self.console.print(
            Panel(
                "Paste the token and press Enter.\n"
                "It stays visible so Windows does not drop the paste.\n"
                "Scopes: repo and delete_repo.",
                title="Access token",
                border_style="cyan",
                padding=(1, 2),
            )
        )
        token = self._read_line("Access token: ")
        if token is None:
            return False
        token = token.strip()
        if not token:
            self._warn("Token is empty.")
            return False
        self._finish_sign_in(token)
        return True

    def _finish_sign_in(self, token: str, keep_pin: bool = False) -> None:
        login = validate_token(token)
        previous = get_cached_login()
        if not keep_pin or (previous and previous != login):
            clear_pin()
        backend = save_token(token, login=login)
        self.username = login
        self._go_root()
        self._ok(f"Logged in as {login}. Saved to {storage_hint(backend)}.")
        if keep_pin and previous and previous != login:
            self._dim("Account changed. The next launch asks for a new 4-digit PIN.")

    def _report(self, exc: BaseException) -> None:
        if isinstance(exc, AccessDenied) or (isinstance(exc, AuthError) and exc.kind == "access"):
            self._err(str(exc))
            action = getattr(exc, "action", "") or "login"
            mode = getattr(exc, "mode", "") or "permission"
            self.console.print(token_fix_steps(token_kind(), action, mode))
            self._offer_replace_token()
            return
        self._err(str(exc))

    def _offer_replace_token(self) -> None:
        if not self._confirm("Open GitHub token settings?"):
            self._dim("Run token after you update it on GitHub.")
            return
        url = (
            "https://github.com/settings/tokens?type=beta"
            if token_kind() == "fine"
            else "https://github.com/settings/tokens"
        )
        self.console.print(url, style="cyan")
        if not _open_browser(url):
            self._dim("Could not open a browser. Open the link yourself.")
        pasted = self._read_line("Paste the updated token: ")
        if pasted is None or not pasted.strip():
            self._warn("No token pasted.")
            return
        try:
            self._finish_sign_in(pasted.strip(), keep_pin=True)
        except (CommandError, AuthError) as exc:
            self._err(str(exc))

    def welcome(self) -> None:
        self.console.print()
        self.console.print(
            Panel(
                "[bold]Welcome to gitnox[/]\ndeveloped by SoftNox",
                border_style="green",
                padding=(1, 2),
            )
        )
        try:
            self._show_repos()
        except (CommandError, AuthError) as exc:
            self._warn("Signed in, but repositories could not be listed.")
            self._report(exc)

    def _start_identity_check(self, token: str) -> None:
        if self._identity_started:
            return
        self._identity_started = True

        def work() -> None:
            try:
                login = validate_token(token)
            except AuthError as exc:
                if exc.kind == "network":
                    if not self.username:
                        self._pending = ("yellow", str(exc))
                    else:
                        self._pending = (
                            "yellow",
                            "GitHub is unreachable. The saved session stays in place.",
                        )
                    return
                if exc.kind == "auth":
                    self.username = None
                    self.repo = None
                    self.path = ""
                    self.entry_cache = []
                self._pending = ("bold red", str(exc))
                return
            except Exception as exc:
                self._pending = ("yellow", f"Could not refresh the saved session: {exc}")
                return
            current = get_token()
            if current != token:
                return
            self.username = login
            try:
                if get_token() == token:
                    save_token(token, login=login)
            except Exception:
                pass

        threading.Thread(target=work, name="gitnox-whoami", daemon=True).start()

    def _confirm(self, question: str) -> bool:
        self.console.print(f"[bold]{escape(question)}[/] [dim]\\[y/N][/] ", end="")
        try:
            answer = input("").strip().lower()
        except EOFError:
            self.console.print()
            self._dim("Aborted.")
            return False
        except KeyboardInterrupt:
            self.console.print()
            self._warn("Aborted.")
            return False
        if answer in {"y", "yes"}:
            return True
        self._dim("Aborted.")
        return False

    def _read_line(self, prompt: str) -> Optional[str]:
        self.console.print(prompt, end="")
        try:
            self.console.file.flush()
        except Exception:
            pass
        try:
            return input("")
        except EOFError:
            self.console.print()
            self._dim("Aborted.")
            return None
        except KeyboardInterrupt:
            self.console.print()
            self._warn("Aborted.")
            return None

    def _read_secret(self, prompt: str) -> Optional[str]:
        self.console.print(prompt, end="")
        try:
            self.console.file.flush()
        except Exception:
            pass
        try:
            return getpass.getpass("")
        except EOFError:
            self.console.print()
            self._dim("Aborted.")
            return None
        except KeyboardInterrupt:
            self.console.print()
            self._warn("Aborted.")
            return None

    def _read_masked(self, prompt: str) -> Optional[str]:
        """Read a PIN, echoing * for each character. Falls back when stdin is not a TTY."""
        self.console.print(prompt, end="")
        try:
            self.console.file.flush()
        except Exception:
            pass
        if not sys.stdin.isatty():
            try:
                return getpass.getpass("")
            except EOFError:
                self.console.print()
                self._dim("Aborted.")
                return None
            except KeyboardInterrupt:
                self.console.print()
                self._warn("Aborted.")
                return None
        try:
            return _read_stars(sys.stdin, self.console.file)
        except EOFError:
            self.console.print()
            self._dim("Aborted.")
            return None
        except KeyboardInterrupt:
            self.console.print()
            self._warn("Aborted.")
            return None

    def _type_to_confirm(self, phrase: str) -> bool:
        typed = self._read_line(f"Type {phrase} to confirm: ")
        if typed is None:
            return False
        if typed.strip() != phrase:
            self._dim("Aborted. Confirmation did not match.")
            return False
        return True

    def _set_phrase_interactive(self, require_current: bool) -> bool:
        if require_current:
            current = self._read_secret("Current confirm phrase: ")
            if current is None:
                return False
            if not check_confirm_phrase(current):
                self._err("Phrase did not match.")
                return False
        first = self._read_secret("New confirm phrase: ")
        if first is None:
            return False
        first = first.strip()
        second = self._read_secret("Repeat confirm phrase: ")
        if second is None:
            return False
        second = second.strip()
        if not first or first != second:
            self._err("Phrases did not match.")
            return False
        set_confirm_phrase(first)
        self._ok("Confirm phrase saved on this machine. It is not your GitHub password.")
        return True

    def _ensure_phrase(self) -> bool:
        if has_confirm_phrase():
            return True
        self._warn(
            "Delete and transfer need a confirm phrase. A saved token cannot open GitHub's authenticator, so this phrase is the approval on this machine."
        )
        if not self._confirm("Set a confirm phrase now?"):
            return False
        return self._set_phrase_interactive(False)

    def _approve(self, warning: str, phrase: str) -> bool:
        """Local phrase, then an exact typed line. Never calls GitHub until both pass."""
        if not self._ensure_phrase():
            return False
        self._warn(warning)
        self._dim("Step 1 of 2. Confirm phrase. This is not a GitHub 2FA prompt.")
        secret = self._read_secret("Confirm phrase: ")
        if secret is None:
            return False
        if not check_confirm_phrase(secret):
            self._err("Phrase did not match. Nothing was changed.")
            return False
        self._dim(f"Step 2 of 2. Type {phrase} exactly.")
        return self._type_to_confirm(phrase)

    def _require_session(self) -> None:
        if not self.username and not get_token():
            raise CommandError("Not logged in. Run: login")

    def _choose(self, title: str, options: list[str], default: Optional[int] = None) -> Optional[str]:
        """Pick from a numbered list. ``default`` is 1-based. Blank cancels when there is no default."""
        self.console.print(title)
        for index, option in enumerate(options, 1):
            suffix = " (default)" if default == index else ""
            self.console.print(f"  {index}. {option}{suffix}")
        hint = f" [{default}]" if default else ""
        raw = self._read_line(f"Choose{hint}: ")
        if raw is None:
            return None
        raw = raw.strip()
        if not raw:
            if default and 1 <= default <= len(options):
                return options[default - 1]
            self._dim("Aborted.")
            return None
        if raw.isdigit():
            number = int(raw)
            if 1 <= number <= len(options):
                return options[number - 1]
            raise CommandError("That number is not in the list.")
        for option in options:
            if raw.lower() == option.lower():
                return option
        return raw

    def _go_root(self) -> None:
        self.repo = None
        self.path = ""
        self.entry_cache = []

    def _short_repo(self, name: str) -> str:
        return name.strip().strip("/").split("/")[-1]

    def _join_inside(self, target: str) -> Optional[str]:
        """Join ``target`` onto the current repo path.

        Returns the new path, or None if it climbed out of the repository.
        A leftover spec after leaving the repo is stashed on ``self._climbed``.
        """
        self._climbed = ""
        parts = [piece for piece in self.path.split("/") if piece]
        climbed = False
        leftover: list[str] = []
        for piece in target.split("/"):
            if piece in {"", "."}:
                continue
            if piece == "..":
                if climbed:
                    continue
                if parts:
                    parts.pop()
                else:
                    climbed = True
                continue
            if climbed:
                leftover.append(piece)
            else:
                parts.append(piece)
        if climbed:
            self._climbed = "/".join(leftover)
            return None
        return "/".join(parts)

    def _remember_entries(self, entries: list[TreeEntry]) -> None:
        self.entry_cache = [(entry.name, entry.kind) for entry in entries]

    def _size_label(self, size: int) -> str:
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"

    def _print_entries(self, repo: str, listing_path: str, entries: list[TreeEntry]) -> None:
        where = f"/{repo}" if not listing_path else f"/{repo}/{listing_path}"
        if not entries:
            self._warn(f"{where} is empty.")
            return
        table = Table(title=where, title_style="bold", header_style="bold cyan")
        table.add_column("Name", style="cyan", overflow="fold")
        table.add_column("Type")
        table.add_column("Size", justify="right")
        for entry in entries:
            kind = "dir" if entry.kind == "dir" else entry.kind
            table.add_row(escape(entry.name), kind, "—" if entry.kind == "dir" else self._size_label(entry.size))
        self.console.print(table)
        self._dim(f"{len(entries)} item{'s' if len(entries) != 1 else ''}.")

    def _show_repos(self) -> None:
        rows = gh.list_repos()
        self._remember([row.name for row in rows])
        if not rows:
            self._warn("No repositories found for this account.")
            return
        self._print_repos(rows)

    def _show_tree(self, repo: str, path: str, remember: bool) -> None:
        listing = gh.list_tree(repo, path)
        if listing.kind != "dir":
            shown = listing.entries[0].path if listing.entries else path
            raise CommandError(f"Not a directory: {shown}")
        if remember:
            self._remember_entries(listing.entries)
        self._print_entries(repo, listing.path, listing.entries)

    def _open_repo_path(self, spec: str) -> None:
        repo, path = gh.resolve_repo_and_path(spec)
        self.repo = repo
        self.path = ""
        if repo not in self.repo_cache:
            self._remember([*self.repo_cache, repo])
        listing = gh.list_tree(repo, path)
        if listing.kind != "dir":
            raise CommandError(f"Not a directory: {spec}")
        self.path = listing.path
        self._remember_entries(listing.entries)
        self._print_entries(repo, listing.path, listing.entries)

    def _pick_repo(self) -> Optional[str]:
        if not self.repo_cache:
            rows = gh.list_repos()
            self._remember([row.name for row in rows])
        names = self.repo_cache
        if not names:
            self._warn("No repositories to open.")
            return None
        shown = names[:40]
        if len(names) > len(shown):
            self._dim(f"Showing 40 of {len(names)}. Type a name, or cd <name>.")
        choice = self._choose("Open a repository", shown, default=None)
        if choice is None:
            return None
        return choice


    # --- readline -----------------------------------------------------
    def _install_readline(self) -> None:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            return
        try:
            import readline

            readline.set_completer(self.complete)
            readline.set_completer_delims(" \t\n")
            readline.parse_and_bind("tab: complete")
            path = _history_path()
            if path.is_file():
                readline.read_history_file(str(path))
            readline.set_history_length(500)
            self._hist_enabled = True
        except Exception:
            self._hist_enabled = False

    def _scrub_secret_history(self, line: str) -> None:
        if not self._hist_enabled:
            return
        parts = line.split()
        if not parts or parts[0] != "login" or len(parts) < 2:
            return
        try:
            import readline

            length = readline.get_current_history_length()
            if length:
                readline.remove_history_item(length - 1)
        except Exception:
            pass

    def _save_history(self) -> None:
        if not self._hist_enabled:
            return
        try:
            import readline

            path = _history_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            readline.write_history_file(str(path))
            os.chmod(path, 0o600)
        except Exception:
            pass

    # --- cmd plumbing -------------------------------------------------
    def get_names(self) -> list[str]:
        return [name for name in dir(self.__class__) if name != "do_EOF"]

    def cmdloop(self, intro: Optional[str] = None) -> None:
        self.preloop()
        try:
            self._install_readline()
        except Exception:
            pass
        stop = False
        while not stop:
            try:
                self._flush_pending()
                try:
                    line = input(self._prompt())
                except KeyboardInterrupt:
                    self.stdout.write("\n")
                    self._dim("Cancelled. Type exit to quit.")
                    continue
                except EOFError:
                    line = "EOF"
                self._scrub_secret_history(line)
                try:
                    line = self.precmd(line)
                    stop = bool(self.onecmd(line))
                    stop = bool(self.postcmd(stop, line))
                except KeyboardInterrupt:
                    self.console.print()
                    self._warn("Cancelled.")
                    stop = False
                except SystemExit as exc:
                    self._warn(f"Ignored an exit attempt ({exc}). Type exit to quit.")
                    stop = False
                except Exception as exc:
                    self._err(f"Unexpected error: {exc}")
                    stop = False
            except KeyboardInterrupt:
                self.console.print()
                self._dim("Cancelled. Type exit to quit.")
                stop = False
            except Exception as exc:
                try:
                    self._err(f"Unexpected error: {exc}")
                except Exception:
                    pass
                stop = False
        try:
            self.postloop()
        except Exception:
            pass

    def precmd(self, line: str) -> str:
        return line.strip()

    def postloop(self) -> None:
        self._save_history()

    def emptyline(self) -> bool:
        return False

    def default(self, line: str) -> bool:
        command = line.split()[0] if line.split() else line
        if command.startswith("-"):
            self._warn(f"Ignoring flag {command}. Type help for commands.")
            return False
        self._err(f"Unknown command: {command}. Type help.")
        return False

    def _complete_index(self, line: str, endidx: int) -> int:
        prefix = line[:endidx]
        if prefix.endswith(" "):
            return len(prefix.split())
        parts = prefix.split()
        return max(len(parts) - 1, 0)

    def _match(self, options: Iterable[str], text: str) -> list[str]:
        return [option for option in options if option.startswith(text)]

    def _repo_matches(self, text: str) -> list[str]:
        return self._match(sorted(self.repo_cache), text)

    def completedefault(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        return []

    def complete_help(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        if self._complete_index(line, endidx) != 1:
            return []
        names = [name[3:] for name in self.get_names() if name.startswith("do_")]
        return self._match(sorted(set(names)), text)

    def complete_delete(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        if self._complete_index(line, endidx) == 1:
            return self._repo_matches(text)
        return []

    complete_remove_contributor = complete_delete
    complete_transfer = complete_delete

    def complete_create(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        if self._complete_index(line, endidx) == 2:
            return self._match(("public", "private"), text)
        return []

    def complete_visibility(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        index = self._complete_index(line, endidx)
        if index == 1:
            return self._repo_matches(text)
        if index == 2:
            return self._match(("public", "private"), text)
        return []

    def complete_add_contributor(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        index = self._complete_index(line, endidx)
        if index == 1:
            return self._repo_matches(text)
        if index == 3:
            return self._match(PERMISSIONS, text)
        return []

    # --- commands -----------------------------------------------------
    def do_help(self, arg: str) -> bool:
        parts = []
        try:
            parts = _split(arg)
        except CommandError as exc:
            self._err(str(exc))
            return False
        if parts:
            name = parts[0]
            handler = getattr(self, "do_" + name, None)
            if handler is None or name == "EOF":
                self._err(f"Unknown command: {name}.")
                return False
            usage = next((row for row in _HELP_ROWS if row[0].startswith(name)), None)
            if usage is None and name == "ls":
                usage = _HELP_ROWS[2]
            if usage:
                self.console.print(f"[bold]{escape(usage[0])}[/]")
                self.console.print(usage[1])
            else:
                self.console.print(f"[bold]{escape(name)}[/]")
            return False
        self.console.print(f"[bold cyan]gitnox[/] [dim]{escape(__version__)} commands[/]")
        table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
        table.add_column("Command", style="cyan", overflow="fold", min_width=28)
        table.add_column("What it does", overflow="fold")
        for usage, summary in _HELP_ROWS:
            table.add_row(escape(usage), summary)
        self.console.print(table)
        self.console.print()
        self._dim("Inside a repository, leave the repo name off and the command applies there.")
        self._dim("From anywhere, pass the repo name and that target wins.")
        self._dim("Permissions: " + ", ".join(PERMISSIONS) + ".")
        self._dim("Examples:")
        for example in (
            "login",
            "ls",
            "cd widget",
            "ls",
            "cat README.md",
            "settings",
            "visibility public",
            "visibility other-repo private",
            "delete widget",
        ):
            self.console.print(f"  [cyan]{example}[/]")
        self._dim("Changes ask y/N. delete and transfer also ask for your confirm phrase, then the exact line.")
        self._dim("A token typed after login is dropped from this shell's history.")
        return False

    def do_login(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) > 1:
                raise CommandError("Usage: login [token]")
            inline = bool(parts)
            token = parts[0] if parts else ""
            if not token:
                token = self._read_line("GitHub PAT: ")
                if token is None:
                    self._warn("Login cancelled.")
                    return
            token = token.strip()
            if not token:
                raise CommandError("Token is empty.")
            if inline:
                self._dim("Inline tokens are omitted from this shell's history. Prefer a bare login prompt.")
            login = validate_token(token)
            backend = save_token(token, login=login)
            self.username = login
            self._go_root()
            where = storage_hint(backend)
            self._ok(f"Logged in as {login}. Saved to {where}.")
            self._dim("Account root /")
            try:
                self._show_repos()
            except (CommandError, AuthError) as exc:
                self._warn("Signed in, but repositories could not be listed.")
                self._report(exc)
            if not has_confirm_phrase():
                self._dim("Delete and transfer will ask for a confirm phrase, then the exact command.")
                if self._confirm("Set a confirm phrase now?"):
                    self._set_phrase_interactive(False)

        self._guard(run)
        return False

    def do_token(self, arg: str) -> bool:
        def run() -> None:
            if _split(arg):
                raise CommandError("Usage: token")
            if not get_token():
                raise CommandError("Not logged in. Run: login")
            login = self.username or get_cached_login() or "unknown"
            kind = {
                "fine": "fine-grained",
                "classic": "classic",
                "oauth": "GitHub OAuth",
            }.get(token_kind(), "unknown")
            self.console.print(f"GitHub login: {escape(login)}")
            self.console.print(f"Token type: {kind}")
            self.console.print("PIN: " + ("set" if has_pin() else "not set"))
            self._dim("The token value is not shown.")
            self._offer_replace_token()

        self._guard(run)
        return False

    def do_logout(self, arg: str) -> bool:
        def run() -> None:
            clear_token()
            self.username = None
            self._go_root()
            self.repo_cache = []
            self._ok("Logged out. Saved token and confirm phrase cleared.")
            self._dim("Prompt is now gitnox (offline) >")

        self._guard(run)
        return False

    def do_list(self, arg: str) -> bool:
        def run() -> None:
            if _split(arg):
                raise CommandError("Usage: list")
            self._show_repos()

        self._guard(run)
        return False

    def do_ls(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) > 1:
                raise CommandError("Usage: ls [path]")
            if self.repo is None and not parts:
                self._show_repos()
            elif self.repo is None:
                repo, path = gh.resolve_repo_and_path(parts[0])
                self._show_tree(repo, path, remember=False)
            elif not parts:
                self._show_tree(self.repo, self.path, remember=True)
            else:
                joined = self._join_inside(parts[0])
                if joined is None:
                    raise CommandError("That path leaves the repository. Use cd.")
                self._show_tree(self.repo, joined, remember=False)

        self._guard(run)
        return False

    def do_pwd(self, arg: str) -> bool:
        def run() -> None:
            if _split(arg):
                raise CommandError("Usage: pwd")
            if not self.username:
                self.console.print("offline")
                return
            self.console.print(self._location_label())

        self._guard(run)
        return False

    def do_cd(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) > 1:
                raise CommandError("Usage: cd [repo-or-path]")
            if not self.username and not get_token():
                raise CommandError("Not logged in. Run: login")
            target = parts[0] if parts else ""
            if target in {"", "/", "~"}:
                was_root = self.repo is None and target == ""
                self._go_root()
                if was_root:
                    picked = self._pick_repo()
                    if picked:
                        self._open_repo_path(picked)
                    return
                self._dim("/")
                return
            if target.startswith("/"):
                self._go_root()
                rest = target.strip("/")
                if not rest:
                    self._dim("/")
                    return
                self._open_repo_path(rest)
                return
            if self.repo is None:
                if target in {".", ".."}:
                    self._dim("/")
                    return
                self._open_repo_path(target)
                return
            joined = self._join_inside(target)
            if joined is None:
                climbed = self._climbed
                self._go_root()
                if climbed:
                    self._open_repo_path(climbed)
                else:
                    self._dim("/")
                return
            self._open_dir(joined)

        self._guard(run)
        return False

    def _open_dir(self, path: str) -> None:
        if not self.repo:
            raise CommandError("Not inside a repository.")
        if path == "":
            self.path = ""
            self._show_tree(self.repo, "", remember=True)
            return
        listing = gh.list_tree(self.repo, path)
        if listing.kind != "dir":
            raise CommandError(f"Not a directory: {path}")
        self.path = listing.path
        self._remember_entries(listing.entries)
        self._print_entries(self.repo, listing.path, listing.entries)

    def do_cat(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) != 1:
                raise CommandError("Usage: cat <file>")
            target = parts[0]
            if target.startswith("/"):
                repo, path = gh.resolve_repo_and_path(target)
            elif self.repo is None:
                repo, path = gh.resolve_repo_and_path(target)
            else:
                joined = self._join_inside(target)
                if joined is None or not joined:
                    raise CommandError("Name a file inside this repository.")
                repo, path = self.repo, joined
            if not path:
                raise CommandError("Name a file, not a repository.")
            text = gh.read_text(repo, path)
            self.console.print(text, markup=False, highlight=False)

        self._guard(run)
        return False

    def complete_cd(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        if self._complete_index(line, endidx) != 1:
            return []
        if self.repo is None:
            return self._repo_matches(text)
        names = [name for name, kind in self.entry_cache if kind == "dir" and name.startswith(text)]
        if "..".startswith(text):
            names.append("..")
        return names

    def complete_cat(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        if self._complete_index(line, endidx) != 1:
            return []
        if self.repo is None:
            return self._repo_matches(text)
        return [name for name, _kind in self.entry_cache if name.startswith(text)]

    def complete_ls(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        return self.complete_cat(text, line, begidx, endidx)

    def _print_repos(self, rows: list[RepoInfo]) -> None:
        table = Table(title="Repositories", title_style="bold", header_style="bold cyan")
        table.add_column("Name", style="cyan", overflow="fold")
        table.add_column("Visibility")
        table.add_column("Stars", justify="right")
        table.add_column("Updated At", no_wrap=True)
        for row in rows:
            vis_style = "green" if row.visibility == "public" else "yellow"
            table.add_row(
                escape(row.name),
                f"[{vis_style}]{escape(row.visibility)}[/{vis_style}]",
                str(row.stars),
                escape(row.updated_at),
            )
        self.console.print(table)
        self._dim(f"{len(rows)} repositor{'y' if len(rows) == 1 else 'ies'}.")

    def do_create(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) not in (1, 2):
                raise CommandError("Usage: create <repo_name> [public|private]")
            name = parts[0]
            if len(parts) == 1 and parts[0].lower() in {"public", "private"}:
                raise CommandError("Usage: create <repo_name> [public|private]")
            vis = parts[1].lower() if len(parts) == 2 else None
            if vis is None:
                picked = self._choose(f"Visibility for {name}", ["private", "public"], default=1)
                if not picked:
                    return
                vis = picked.lower()
            if vis not in ("public", "private"):
                raise CommandError("Visibility must be public or private.")
            url = gh.create_repo(name, private=(vis != "public"))
            if name not in self.repo_cache:
                self._remember([*self.repo_cache, name])
            self._ok(f"Created {vis} repository {name}.")
            self.console.print(url, style="cyan")
            self._dim(f"cd {name} to open it.")

        self._guard(run)
        return False

    def do_delete(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) > 1:
                raise CommandError("Usage: delete [repo_name]")
            if len(parts) == 1:
                name = parts[0]
            elif self.repo:
                name = self.repo
            else:
                raise CommandError("Usage: delete <repo_name>")
            self._require_session()
            short = self._short_repo(name)
            phrase = f"delete {short}"
            self.console.print(f"Target: [bold]{escape(short)}[/]")
            if not self._approve(
                f"Permanently delete {short}. This cannot be undone.",
                phrase,
            ):
                return
            full = gh.delete_repo(name)
            self._drop_repo(name)
            if self.repo and self._short_repo(self.repo) == short:
                self._go_root()
            self._ok(f"Deleted {full}.")

        self._guard(run)
        return False

    def do_visibility(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            vis_words = {"public", "private"}
            if len(parts) > 2:
                raise CommandError("Usage: visibility [repo_name] <public|private>")
            if len(parts) == 2:
                name, vis = parts[0], parts[1].lower()
            elif len(parts) == 1 and parts[0].lower() in vis_words and self.repo:
                name, vis = self.repo, parts[0].lower()
            elif len(parts) == 1:
                name = self.repo if parts[0] == self.repo else parts[0]
                if parts[0].lower() in vis_words and not self.repo:
                    raise CommandError("Name a repository, or cd into one.")
                picked = self._choose(f"Visibility for {self._short_repo(name)}", ["public", "private"], default=None)
                if not picked:
                    return
                vis = picked.lower()
            elif self.repo:
                name = self.repo
                picked = self._choose(f"Visibility for {self.repo}", ["public", "private"], default=None)
                if not picked:
                    return
                vis = picked.lower()
            else:
                raise CommandError("Usage: visibility <repo_name> <public|private>")
            if vis not in vis_words:
                raise CommandError("Visibility must be public or private.")
            short = self._short_repo(name)
            self.console.print(f"Target: [bold]{escape(short)}[/] → {vis}")
            if not self._confirm(f"Set {short} to {vis}?"):
                return
            applied = gh.set_visibility(name, public=(vis == "public"))
            self._ok(f"{short} is now {applied}.")

        self._guard(run)
        return False

    def do_add_contributor(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            perms = set(PERMISSIONS)
            if len(parts) == 3:
                repo_name, username, permission = parts
            elif len(parts) == 2 and self.repo and parts[1].lower() in perms:
                repo_name, username, permission = self.repo, parts[0], parts[1]
            elif len(parts) == 2 and self.repo and parts[0] == self.repo:
                repo_name, username = self.repo, parts[1]
                permission = ""
            elif len(parts) == 2:
                repo_name, username, permission = parts[0], parts[1], ""
            elif len(parts) == 1 and self.repo:
                repo_name, username, permission = self.repo, parts[0], ""
            else:
                raise CommandError(
                    "Usage: add_contributor [repo_name] <username> [pull|push|admin|maintain|triage]"
                )
            if permission.lower() not in perms:
                picked = self._choose(
                    f"Permission for {username.lstrip('@')} on {self._short_repo(repo_name)}",
                    list(PERMISSIONS),
                    default=2,
                )
                if not picked:
                    return
                permission = picked
            self.console.print(
                f"Target: [bold]{escape(self._short_repo(repo_name))}[/] invite {escape(username.lstrip('@'))} ({permission.lower()})"
            )
            if not self._confirm(
                f"Invite {username.lstrip('@')} to {self._short_repo(repo_name)} with {permission.lower()}?"
            ):
                return
            applied = gh.add_contributor(repo_name, username, permission)
            self._ok(
                f"Invited {username.lstrip('@')} to {self._short_repo(repo_name)} with {applied} permission."
            )

        self._guard(run)
        return False

    def do_remove_contributor(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) == 1 and self.repo:
                repo_name, username = self.repo, parts[0]
            elif len(parts) == 2:
                repo_name, username = parts
            else:
                raise CommandError("Usage: remove_contributor [repo_name] <username>")
            who = username.lstrip("@")
            if not self._confirm(f"Remove {who} from {self._short_repo(repo_name)}?"):
                return
            gh.remove_contributor(repo_name, username)
            self._ok(f"Removed {who} from {self._short_repo(repo_name)}.")

        self._guard(run)
        return False

    def do_transfer(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) == 1 and self.repo:
                name, owner = self.repo, parts[0]
            elif len(parts) == 2:
                name, owner = parts
            else:
                raise CommandError("Usage: transfer [repo_name] <new_owner>")
            short = self._short_repo(name)
            owner_name = owner.lstrip("@")
            phrase = f"transfer {short} {owner_name}"
            self._require_session()
            self.console.print(f"Target: [bold]{escape(short)}[/] → {escape(owner_name)}")
            if not self._approve(
                f"Transfer {short} to {owner_name}. The new owner must accept it.",
                phrase,
            ):
                return
            full = gh.transfer_repo(name, owner)
            self._ok(f"Transfer of {full} to {owner_name} requested.")
            self._dim("The new owner must accept the transfer on GitHub.")

        self._guard(run)
        return False

    def _print_settings(self, info: RepoSettings) -> None:
        table = Table(title=info.full_name, title_style="bold", header_style="bold cyan")
        table.add_column("Setting", style="cyan")
        table.add_column("Value", overflow="fold")
        table.add_row("Visibility", escape(info.visibility))
        table.add_row("Description", escape(info.description or "—"))
        table.add_row("Homepage", escape(info.homepage or "—"))
        table.add_row("Default branch", escape(info.default_branch or "—"))
        table.add_row("Issues", "on" if info.has_issues else "off")
        table.add_row("Wiki", "on" if info.has_wiki else "off")
        self.console.print(table)

    def _edit_settings(self, name: str) -> None:
        info = gh.repo_settings(name)
        short = info.name
        self.console.print(f"Target: [bold]{escape(short)}[/]")
        self._print_settings(info)
        choice = self._choose(
            "Change a setting",
            ["visibility", "description", "homepage", "issues", "wiki", "done"],
            default=6,
        )
        if not choice or choice == "done":
            self._dim("No change.")
            return
        if choice == "visibility":
            picked = self._choose(f"Visibility for {short}", ["public", "private"], default=None)
            if not picked:
                return
            vis = picked.lower()
            if vis not in {"public", "private"}:
                raise CommandError("Visibility must be public or private.")
            if not self._confirm(f"Set {short} to {vis}?"):
                return
            applied = gh.set_visibility(name, public=(vis == "public"))
            self._ok(f"{short} is now {applied}.")
            return
        if choice == "description":
            text = self._read_line("Description (blank clears it): ")
            if text is None:
                return
            if not self._confirm(f"Update the description of {short}?"):
                return
            gh.update_settings(name, description=text.strip())
            self._ok(f"Description updated for {short}.")
            return
        if choice == "homepage":
            text = self._read_line("Homepage URL (blank clears it): ")
            if text is None:
                return
            if not self._confirm(f"Update the homepage of {short}?"):
                return
            gh.update_settings(name, homepage=text.strip())
            self._ok(f"Homepage updated for {short}.")
            return
        if choice in {"issues", "wiki"}:
            picked = self._choose(choice, ["on", "off"], default=None)
            if not picked or picked not in {"on", "off"}:
                if picked:
                    raise CommandError("Pick on or off.")
                return
            enabled = picked == "on"
            if not self._confirm(f"Turn {choice} {picked} for {short}?"):
                return
            field = "has_issues" if choice == "issues" else "has_wiki"
            gh.update_settings(name, **{field: enabled})
            self._ok(f"{choice} is {picked} for {short}.")
            return
        raise CommandError("Pick a setting from the list.")

    def do_settings(self, arg: str) -> bool:
        def run() -> None:
            parts = _split(arg)
            if len(parts) > 1:
                raise CommandError("Usage: settings [repo_name]")
            self._require_session()
            if parts:
                name = parts[0]
            elif self.repo:
                name = self.repo
            else:
                raise CommandError("Name a repository, or cd into one.")
            self._edit_settings(name)

        self._guard(run)
        return False

    def complete_settings(self, text: str, line: str, begidx: int, endidx: int) -> list[str]:
        if self._complete_index(line, endidx) == 1:
            return self._repo_matches(text)
        return []

    def do_phrase(self, arg: str) -> bool:
        def run() -> None:
            if _split(arg):
                raise CommandError("Usage: phrase")
            self._require_session()
            self._dim("The confirm phrase stays on this machine. It is not sent to GitHub.")
            self._set_phrase_interactive(has_confirm_phrase())

        self._guard(run)
        return False

    def do_exit(self, arg: str) -> bool:
        self._dim("Goodbye.")
        return True

    def do_quit(self, arg: str) -> bool:
        return self.do_exit(arg)

    def do_EOF(self, arg: str) -> bool:
        self.console.print()
        return self.do_exit(arg)


def _history_path():
    from gitnox.auth import config_dir

    return config_dir() / "history"


def _write_out(outfile, text: str) -> None:
    outfile.write(text)
    try:
        outfile.flush()
    except Exception:
        pass


def _read_stars(infile, outfile) -> str:
    if os.name == "nt":
        return _read_stars_windows(outfile)
    return _read_stars_posix(infile, outfile)


def _read_stars_posix(infile, outfile) -> str:
    import termios
    import tty

    fd = infile.fileno()
    previous = termios.tcgetattr(fd)
    chars: list[str] = []
    try:
        tty.setraw(fd)
        while True:
            raw = os.read(fd, 1)
            if not raw:
                raise EOFError
            ch = raw.decode("utf-8", errors="ignore")
            if ch in ("\r", "\n"):
                _write_out(outfile, "\r\n")
                return "".join(chars)
            if ch == "\x03":
                _write_out(outfile, "\r\n")
                raise KeyboardInterrupt
            if ch == "\x04" and not chars:
                _write_out(outfile, "\r\n")
                raise EOFError
            if ch in ("\x7f", "\b"):
                if chars:
                    chars.pop()
                    _write_out(outfile, "\b \b")
                continue
            if ch == "\x1b":
                continue
            if ch.isprintable():
                chars.append(ch)
                _write_out(outfile, "*")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)


def _read_stars_windows(outfile) -> str:
    import msvcrt

    chars: list[str] = []
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            _write_out(outfile, "\n")
            return "".join(chars)
        if ch == "\x03":
            _write_out(outfile, "\n")
            raise KeyboardInterrupt
        if ch == "\x1a" and not chars:
            _write_out(outfile, "\n")
            raise EOFError
        if ch in ("\x00", "\xe0"):
            msvcrt.getwch()
            continue
        if ch == "\b":
            if chars:
                chars.pop()
                _write_out(outfile, "\b \b")
            continue
        if ch.isprintable():
            chars.append(ch)
            _write_out(outfile, "*")


def _open_browser(url: str) -> bool:
    box: dict[str, bool] = {}

    def run() -> None:
        try:
            box["ok"] = bool(webbrowser.open(url, new=1))
        except Exception:
            box["ok"] = False

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(2)
    return bool(box.get("ok"))


def main(argv: Optional[list[str]] = None) -> int:
    """Open the shell. Always returns 0; never calls ``sys.exit``."""
    try:
        raw = list(sys.argv[1:] if argv is None else argv)
    except Exception:
        raw = []
    shell: Optional[GitNoxShell] = None
    try:
        shell = GitNoxShell()
        shell.prepare()
    except Exception as exc:
        try:
            Console(highlight=False).print(f"[bold red]Startup warning:[/] {exc}")
        except Exception:
            pass
        try:
            shell = GitNoxShell()
        except Exception:
            return 0
    assert shell is not None
    try:
        signed_in = shell.sign_in_gate()
    except Exception as exc:
        try:
            shell._err(f"Sign-in error: {exc}")
        except Exception:
            pass
        return 0
    if not signed_in:
        return 0
    try:
        shell.welcome()
    except Exception as exc:
        try:
            shell._err(f"Could not show the welcome screen: {exc}")
        except Exception:
            pass
    initial = ""
    try:
        initial = normalize_invocation(raw)
    except Exception:
        initial = ""
    if initial:
        try:
            shell.console.print(f"[dim]→ {escape(initial)}[/]")
            shell.onecmd(shell.precmd(initial))
        except KeyboardInterrupt:
            shell.console.print()
            shell._warn("Cancelled.")
        except SystemExit as exc:
            shell._warn(f"Ignored an exit attempt ({exc}).")
        except Exception as exc:
            shell._err(f"Unexpected error: {exc}")
    try:
        shell.cmdloop()
    except KeyboardInterrupt:
        try:
            shell.console.print()
            shell._dim("Cancelled. Type exit to quit.")
            shell.cmdloop()
        except Exception:
            pass
    except Exception as exc:
        try:
            shell._err(f"Shell error: {exc}")
            shell.cmdloop()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    main()
