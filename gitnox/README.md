# gitnox

An interactive GitHub shell that **always opens**. It runs in Terminal, PowerShell, Windows Terminal, and any other normal terminal. There is no separate window.

`gitnox` opens a sign-in screen the first time. Pick **1 Login** or **2 Access token**. Login opens GitHub in the browser, where your password and two-factor code are entered. Then paste the token GitHub shows you, unless `GITNOX_GITHUB_CLIENT_ID` is set, in which case the browser login finishes by itself. Access token is a hidden paste if you already have one.

After that sign-in, choose a **4-digit PIN**. The next time you run `gitnox`, it asks for the PIN instead of signing in again. Type `login` at the PIN prompt to switch accounts. A wrong PIN stays on the prompt. `exit` or Ctrl+D closes gitnox. Stray flags such as `gitnox --anything` do not crash the process.

A correct PIN, or a new sign-in, shows:

```text
Welcome to gitnox
developed by SoftNox
```

The shell then lists your repositories and opens the prompt. You do not have to type `ls` first.

## Install

Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/SoftNox-LK/gitnox/main/install.ps1 | iex
```

macOS or Linux:

```bash
curl -LsSf https://raw.githubusercontent.com/SoftNox-LK/gitnox/main/install.sh | sh
```

Close that window, open a new one, and run `gitnox`.

If `pipx` is already installed:

```bash
pipx install gitnox
```

From a checkout of this repository:

```bash
pipx install .
```

Requires Python 3.9+.

## Token scopes

Create a GitHub personal access token (fine-grained or classic) and grant:

| Scope | Used for |
| --- | --- |
| `repo` | List, create, files, settings, collaborators |
| `delete_repo` | `delete` |
| `admin:org` | `transfer` into an organization |

If GitHub returns 403, the error line stays red and the steps are printed in the normal color. gitnox names the command, then shows only the fine-grained steps or only the classic steps, matching the saved token. An SSO or SAML refusal tells you to Authorize and not to change scopes. It then asks whether to open the token page and paste a replacement. `token` shows the GitHub login, the token type, and whether a PIN is set. It never prints the token.

The PIN is masked with `*` as you type it.

```text
1. Login
2. Access token
```

Login opens GitHub in the browser. Sign in there, including two-factor if the account uses it, create the token, and paste it when asked. Later runs ask only for the 4-digit PIN:

```text
PIN:
```

A valid PIN shows the SoftNox welcome, lists repositories, and opens `gitnox (you) / >`.

## Where you are

The shell has a current location, the same idea as a folder in your terminal.

| Prompt | Meaning |
| --- | --- |
| `gitnox (you) / >` | Account root. `ls` lists repositories. |
| `gitnox (you) /widget >` | Inside the `widget` repository. |
| `gitnox (you) /widget/src >` | A folder in that repository, read from GitHub. |

```text
ls
cd widget
ls
cd src
cat README.md
pwd
cd /
```

`cd` with no argument at `/` offers a numbered list of repositories. `cd ..` climbs one level. Paths that start with `/` are from the account root, so `cd /other` leaves the repo you are in.

Inside a repository, leave the name off and the command applies there:

```text
gitnox (you) /widget > visibility public
gitnox (you) /widget > settings
```

From anywhere, naming the repository wins, and the shell prints that target before it changes anything:

```text
gitnox (you) /widget > visibility other-repo private
```

`cat` prints a text file. It refuses binaries and files over 200 KB. This is not a local git checkout: there is no commit or push.

## Confirmations

| Kind | Commands | What you must do |
| --- | --- | --- |
| Look | `ls`, `cat`, `pwd`, `list` | nothing |
| Change | `visibility`, `settings`, `add_contributor`, `remove_contributor` | `y/N` after the shell shows the target |
| Destroy | `delete`, `transfer` | confirm phrase, then type the line exactly |

GitHub will not open your password or authenticator app for a token that is already saved. `delete` and `transfer` use a **confirm phrase** stored only on this machine (as a hash, never the phrase itself):

```text
gitnox (you) / > phrase
New confirm phrase:
Repeat confirm phrase:
```

`login` offers to set the phrase if you do not have one yet. `logout` clears the token and the phrase.

A delete then looks like this:

```text
gitnox (you) /widget > delete
Target: widget
Step 1 of 2. Confirm phrase.
Confirm phrase:
Step 2 of 2. Type delete widget exactly.
Type delete widget to confirm:
```

Nothing is sent to GitHub until both steps match. The same two steps apply from the account root as `delete widget`, and to `transfer widget new-owner` (you retype that whole line).

## Where the token lives

1. **OS keyring** (`keyring`) when the backend answers within a couple of seconds.
2. **Fallback file** `~/.gitnox/config.json`, created with mode `0600`, when the keyring is missing or unusable (WSL, SSH, headless Linux).

The confirm-phrase hash lives in that same config file. `logout` clears both the token and the phrase.

## Commands

| Command | Example |
| --- | --- |
| `login [token]` | `login` |
| `logout` | `logout` |
| `ls [path]` | `ls` or `ls src` |
| `list` | `list` (always repositories, from any location) |
| `cd [repo-or-path]` | `cd widget` |
| `pwd` | `pwd` |
| `cat <file>` | `cat README.md` |
| `settings [repo]` | `settings` |
| `create <repo> [public\|private]` | `create widget private` |
| `delete [repo]` | `delete` or `delete widget` |
| `visibility [repo] <public\|private>` | `visibility public` |
| `add_contributor [repo] <user> [perm]` | `add_contributor octocat push` |
| `remove_contributor [repo] <user>` | `remove_contributor octocat` |
| `transfer [repo] <new_owner>` | `transfer new-owner` |
| `phrase` | `phrase` |
| `help` | `help delete` |
| `exit` / `quit` | `exit` |

Collaborator permissions: `pull`, `push` (default), `admin`, `maintain`, `triage`. If you leave the permission off, the shell shows a numbered list.

`settings` shows visibility, description, homepage, default branch, issues, and wiki, then a numbered list of what you can change. Default branch is shown, not edited here.

`Tab` completes command names, repository names cached by `ls` / `list` (also restored from `~/.gitnox/repos.json`), and folder names inside the repository you have open.

## Resilience

- Auth and network failures print a message and return to the prompt.
- A failed repository list after `login` still leaves you at `/`.
- `KeyboardInterrupt` (`Ctrl+C`) never exits the shell.
- Unknown commands and unknown flags are reported, not fatal.
- `gitnox --help` runs `help`, then keeps the shell open.
