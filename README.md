# gitnox

Interactive GitHub shell for the terminal. Sign in once with a browser or a token, then unlock with a 4-digit PIN. From the prompt, list and enter repositories, read files, and change visibility, settings, or collaborators. Runs in any normal terminal.

Developed by SoftNox.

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

If `pipx` is already installed, this is enough:

```bash
pipx install gitnox
```

Python 3.9 or newer is required. The same command works in Terminal, PowerShell, and Windows Terminal. There is no separate window.

From a checkout of this repository:

```bash
cd gitnox
pipx install .
```

## First launch

`gitnox` opens a sign-in screen.

```text
1. Login
2. Access token
```

**Login** opens GitHub in the browser. Your password and two-factor code are entered there, then you paste the token GitHub shows you. Set `GITNOX_GITHUB_CLIENT_ID` if you want that browser login to finish without a paste.

**Access token** is a hidden paste if you already have a personal access token.

After a successful sign-in, choose a 4-digit PIN. Each digit shows as `*`. The next `gitnox` asks only for that PIN. Type `login` at the PIN prompt to switch accounts. `exit` or Ctrl+D closes the shell. `Ctrl+C` does not.

A correct PIN shows:

```text
Welcome to gitnox
developed by SoftNox
```

The shell then lists your repositories and opens `gitnox (you) / >`.

## Where you are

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

`cd` with no argument at `/` offers a numbered list of repositories. `cd ..` climbs one level. This is not a local git checkout. There is no commit or push.

Inside a repository, leave the name off and the command applies there:

```text
visibility public
settings
```

From anywhere, naming the repository wins:

```text
visibility other-repo private
```

## Commands

| Command | Example |
| --- | --- |
| `login [token]` | `login` |
| `token` | Shows login, token type, and whether a PIN is set. Never prints the token. |
| `logout` | `logout` |
| `ls [path]` | `ls` or `ls src` |
| `list` | Repositories, from any location |
| `cd [repo-or-path]` | `cd widget` |
| `pwd` | `pwd` |
| `cat <file>` | `cat README.md` |
| `settings [repo]` | `settings` |
| `create <repo> [public\|private]` | `create widget private` |
| `delete [repo]` | `delete widget` |
| `visibility [repo] <public\|private>` | `visibility public` |
| `add_contributor [repo] <user> [perm]` | `add_contributor octocat push` |
| `remove_contributor [repo] <user>` | `remove_contributor octocat` |
| `transfer [repo] <new_owner>` | `transfer new-owner` |
| `phrase` | Sets the local confirm phrase |
| `help` | `help delete` |
| `exit` / `quit` | `exit` |

Collaborator permissions: `pull`, `push` (default), `admin`, `maintain`, `triage`.

`settings` shows visibility, description, homepage, default branch, issues, and wiki, then a numbered list of what you can change.

`Tab` completes command names, cached repository names, and folder names inside the open repository.

## Token scopes

| Scope | Used for |
| --- | --- |
| `repo` | List, create, files, settings, collaborators |
| `delete_repo` | `delete` |
| `admin:org` | `transfer` into an organization |

Fine-grained tokens need **Contents** and **Administration** on the repositories you use, instead of those classic scope names.

If GitHub returns 403, gitnox names the command and prints only the steps for the token you saved. An SSO refusal tells you to authorize the token and not to change scopes. It can open the GitHub token page and accept a replacement paste. `token` never prints the secret.

## Confirmations

| Kind | Commands | What you must do |
| --- | --- | --- |
| Look | `ls`, `cat`, `pwd`, `list` | nothing |
| Change | `visibility`, `settings`, `add_contributor`, `remove_contributor` | `y/N` |
| Destroy | `delete`, `transfer` | confirm phrase, then type the line exactly |

Nothing is sent to GitHub until both destroy steps match.

## Where the token lives

1. The OS keyring, when it answers quickly.
2. `~/.gitnox/config.json`, mode `0600`, when the keyring is unavailable (WSL, SSH, headless Linux).

The PIN and confirm phrase are stored as hashes in that file. `logout` clears the token and the phrase.

## Resilience

A bad token, a dead network, or stray flags such as `gitnox --anything` do not crash the process. Errors return to the prompt. `gitnox --help` runs `help` and stays open.

## License

[MIT](gitnox/LICENSE)
