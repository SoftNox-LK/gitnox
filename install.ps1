# Install gitnox on Windows.
# From PowerShell:
#   irm https://raw.githubusercontent.com/SoftNox-LK/gitnox/main/install.ps1 | iex

$ErrorActionPreference = "Stop"

function Clear-BrokenCertVar([string]$Name) {
    $value = [Environment]::GetEnvironmentVariable($Name, "Process")
    if ([string]::IsNullOrWhiteSpace($value)) {
        return
    }
    if (-not (Test-Path -LiteralPath $value)) {
        Remove-Item "Env:$Name" -ErrorAction SilentlyContinue
    }
}

Clear-BrokenCertVar "SSL_CERT_FILE"
Clear-BrokenCertVar "REQUESTS_CA_BUNDLE"
Clear-BrokenCertVar "CURL_CA_BUNDLE"

$python = $null
foreach ($candidate in @("py", "python")) {
    if (Get-Command $candidate -ErrorAction SilentlyContinue) {
        $python = $candidate
        break
    }
}

if (-not $python) {
    Write-Host "Python is not installed."
    Write-Host "Download it from https://www.python.org/downloads/windows/ and tick Add python.exe to PATH."
    Write-Host "Then open a new PowerShell window and run this installer again."
    exit 1
}

Write-Host "Installing gitnox..."
& $python -m pip install --user --upgrade pipx
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $python -m pipx install gitnox
if ($LASTEXITCODE -ne 0) {
    & $python -m pipx upgrade gitnox
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& $python -m pipx ensurepath | Out-Null

$gitnox = Join-Path $env:USERPROFILE ".local\bin\gitnox.exe"
Write-Host ""
Write-Host "gitnox is installed."
Write-Host "Close this window, open a new PowerShell, and run: gitnox"
if (Test-Path -LiteralPath $gitnox) {
    Write-Host "Or run it once from here:"
    Write-Host "  & `"$gitnox`""
}
