#!/bin/sh
# Install gitnox on macOS or Linux.
#   curl -LsSf https://raw.githubusercontent.com/SoftNox-LK/gitnox/main/install.sh | sh

set -eu

python=""
if command -v python3 >/dev/null 2>&1; then
  python="python3"
elif command -v python >/dev/null 2>&1; then
  python="python"
else
  echo "Python 3.9+ is not installed."
  echo "Install Python, then run this installer again."
  exit 1
fi

echo "Installing gitnox..."
"$python" -m pip install --user --upgrade pipx
if ! "$python" -m pipx install gitnox; then
  "$python" -m pipx upgrade gitnox
fi
"$python" -m pipx ensurepath >/dev/null 2>&1 || true

echo ""
echo "gitnox is installed."
echo "Open a new terminal and run: gitnox"
