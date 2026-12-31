param([switch]$SkipCopilotInstall, [switch]$NonInteractive, [string]$ProtovertaWheel, [switch]$NoPathChanges, [string]$SourceBranch = 'main')
$adapterVersion = '0.1.0'
$ErrorActionPreference = 'Stop'
$previousProgress = $ProgressPreference
$ProgressPreference = 'SilentlyContinue'  # The progress bar slows downloads and clutters updates.
$sourceTempRoot = $null
$wheelTempRoot = $null
$installLock = $null

function Write-Step([string]$Message) {
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Test-CopilApterSource([string]$Directory) {
    $project = Join-Path $Directory 'pyproject.toml'
    if (-not (Test-Path -LiteralPath $project)) { return $false }
    return [bool]([regex]::IsMatch((Get-Content -LiteralPath $project -Raw), '(?m)^name\s*=\s*"copilapter"\s*$'))
}

function Get-SupportedPython {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        $installed = & $py.Source -0p 2>$null
        foreach ($line in $installed) {
            $match = [regex]::Match([string]$line, '^\s*-\S+\s+(?:\*\s+)?(.+?pythonw?\.exe)\s*$', 'IgnoreCase')
            if ($match.Success) {
                $pythonPath = $match.Groups[1].Value.Trim()
                if (Test-Path -LiteralPath $pythonPath) {
                    & $pythonPath -c 'import sys; raise SystemExit(sys.version_info < (3, 11))' 2>$null
                    if ($LASTEXITCODE -eq 0) { return $pythonPath }
                }
            }
        }
    }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        & $python.Source -c 'import sys; raise SystemExit(sys.version_info < (3, 11))' 2>$null
        if ($LASTEXITCODE -eq 0) { return $python.Source }
    }
    return $null
}

function Add-UserPath([string]$Directory) {
    if ($NoPathChanges) { return }
    if (-not (Test-Path -LiteralPath $Directory)) { return }
    $current = [Environment]::GetEnvironmentVariable('Path', 'User')
    $entries = @($current -split ';' | Where-Object { $_ })
    if (-not ($entries | Where-Object { $_.TrimEnd('\') -ieq $Directory.TrimEnd('\') })) {
        [Environment]::SetEnvironmentVariable('Path', ((@($Directory) + $entries) -join ';'), 'User')
    }
    if (-not (($env:Path -split ';') | Where-Object { $_.TrimEnd('\') -ieq $Directory.TrimEnd('\') })) {
        $env:Path = "$Directory;$env:Path"
    }
}

function Remove-UserPath([string]$Directory) {
    if ($NoPathChanges) { return }
    $current = [Environment]::GetEnvironmentVariable('Path', 'User')
    $entries = @($current -split ';' | Where-Object { $_ })
    $kept = @($entries | Where-Object { $_.TrimEnd('\') -ine $Directory.TrimEnd('\') })
    if ($kept.Count -ne $entries.Count) {
        [Environment]::SetEnvironmentVariable('Path', ($kept -join ';'), 'User')
    }
    $env:Path = (@($env:Path -split ';' | Where-Object { $_ -and $_.TrimEnd('\') -ine $Directory.TrimEnd('\') }) -join ';')
}

function Get-CopilotCommand {
    # Visual Studio Code puts a placeholder named copilot on PATH, which is not the CLI.
    $found = Get-Command copilot -CommandType Application -All -ErrorAction SilentlyContinue |
        Where-Object { (Split-Path -Leaf (Split-Path -Parent $_.Source)) -ine 'copilot-shim' } | Select-Object -First 1
    if ($found) { return $found.Source }
    return $null
}

function Install-Copilot {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget) {
        & $winget.Source install --id GitHub.Copilot --exact --accept-package-agreements --accept-source-agreements | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "GitHub Copilot CLI installation failed (winget exit code $LASTEXITCODE)." }
        Add-UserPath (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links')
        return
    }
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npm) { throw 'GitHub Copilot CLI needs winget or npm to install. Install it yourself, then rerun with -SkipCopilotInstall.' }
    & $npm.Source install --global '@github/copilot' | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "GitHub Copilot CLI installation failed (npm exit code $LASTEXITCODE)." }
}

try {
    if ($SourceBranch -notmatch '^[A-Za-z0-9][A-Za-z0-9._/-]*$' -or $SourceBranch.Contains('..')) {
        throw 'SourceBranch must be a valid Git branch name.'
    }
    $repoRoot = $null
    if ($PSScriptRoot -and -not $PSBoundParameters.ContainsKey('SourceBranch')) {
        $candidate = Split-Path -Parent $PSScriptRoot
        if (Test-CopilApterSource $candidate) { $repoRoot = $candidate }
    }
    Write-Host 'This installs or updates CopilApter (copilot-ca) for your Windows user.' -ForegroundColor White
    Write-Host 'Missing Python or the official coding CLI may be installed. No administrator access is requested.'
    if (-not $repoRoot) { Write-Host 'CopilApter source will be downloaded from its GitHub repository.' }
    if (-not $NonInteractive -and (Read-Host 'Continue? [y/N]') -notmatch '^(y|yes)$') { return }

    if (-not $repoRoot) {
        Write-Step 'Downloading CopilApter source from GitHub'
        $sourceTempRoot = Join-Path ([IO.Path]::GetTempPath()) ("copilapter-source-{0}" -f [guid]::NewGuid())
        $archivePath = "$sourceTempRoot.zip"
        New-Item -ItemType Directory -Path $sourceTempRoot -Force | Out-Null
        try {
            # A remote install downloads the release this installer belongs to, so the
            # same command always installs the same code; -SourceBranch picks a branch.
            $sourceArchive = if ($PSBoundParameters.ContainsKey('SourceBranch')) { "https://github.com/HaianCao/CopilApter/archive/refs/heads/${SourceBranch}.zip" } else { "https://github.com/HaianCao/CopilApter/archive/refs/tags/v$adapterVersion.zip" }
            Invoke-WebRequest -UseBasicParsing -Uri $sourceArchive -OutFile $archivePath
            Expand-Archive -LiteralPath $archivePath -DestinationPath $sourceTempRoot -Force
        }
        finally {
            Remove-Item -LiteralPath $archivePath -Force -ErrorAction SilentlyContinue
        }
        $projectFile = Get-ChildItem -LiteralPath $sourceTempRoot -Filter 'pyproject.toml' -File -Recurse | Where-Object { Test-CopilApterSource $_.Directory.FullName } | Select-Object -First 1
        if (-not $projectFile) { throw 'Downloaded archive does not contain a CopilApter project.' }
        $repoRoot = $projectFile.Directory.FullName
    }

    Write-Step 'Checking Python 3.11 or newer'
    $pythonExe = Get-SupportedPython
    if (-not $pythonExe) {
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if (-not $winget) { throw 'Python 3.11+ is required and winget is unavailable. Install Python from python.org, then rerun this file.' }
        Write-Host 'Installing Python 3.13 for the current Windows user through winget...'
        & $winget.Source install --id Python.Python.3.13 --exact --scope user --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -ne 0) { throw "Python installation failed (winget exit code $LASTEXITCODE)." }
        $pythonExe = Get-SupportedPython
        if (-not $pythonExe) { throw 'Python was installed, but this terminal cannot discover it yet. Open a new terminal and rerun the installer.' }
    }
    Write-Host "Using Python: $pythonExe"

    $installRoot = Join-Path $env:LOCALAPPDATA 'Programs\copilapter'
    . (Join-Path $repoRoot 'scripts\install-environment.ps1')
    $installLock = Open-AdapterInstallLock $installRoot
    $previousPython = Get-AdapterInstalledPython $installRoot
    $isUpdate = [bool]$previousPython
    if ($isUpdate) { Write-Step 'Updating CopilApter' }
    else { Write-Step 'Installing CopilApter' }
    $installTarget = $repoRoot
    $protovertaVersion = '0.6.1'
    $protovertaSha256 = 'f4be521c01510575050e0b79294af5cfa74f451a98cd9ee54a1edc208ed5bcd4'
    if ($ProtovertaWheel) {
        if (-not (Test-Path -LiteralPath $ProtovertaWheel -PathType Leaf) -or [IO.Path]::GetExtension($ProtovertaWheel) -ne '.whl') {
            throw 'ProtovertaWheel must point to a local Protoverta wheel file.'
        }
        $gatewayPackages = @((Resolve-Path -LiteralPath $ProtovertaWheel).Path)
    }
    else {
        $wheelTempRoot = Join-Path ([IO.Path]::GetTempPath()) ("protoverta-wheel-{0}" -f [guid]::NewGuid())
        New-Item -ItemType Directory -Path $wheelTempRoot | Out-Null
        $protovertaAsset = "https://github.com/HaianCao/Protoverta/releases/download/v$protovertaVersion/protoverta-$protovertaVersion-py3-none-any.whl"
        $gatewayPackages = @(Get-AdapterVerifiedWheel -Uri $protovertaAsset -Sha256 $protovertaSha256 -Directory $wheelTempRoot)
    }
    $candidate = New-AdapterEnvironment -Root $installRoot -Python $pythonExe -Target $installTarget -GatewayPackages $gatewayPackages -Module 'copilapter' -Command 'copilot-ca'

    Write-Step 'Checking the official GitHub Copilot CLI'
    if ($SkipCopilotInstall) { Write-Host 'Skipped official CLI installation (-SkipCopilotInstall).' }
    elseif (Get-CopilotCommand) { Write-Host 'Official CLI is already available; left unchanged.' }
    else {
        Write-Step 'Installing the official GitHub Copilot CLI'
        Install-Copilot
        if (-not (Get-CopilotCommand)) {
            Write-Warning 'GitHub Copilot CLI is not on PATH yet. Open a new terminal and verify: copilot --version'
        }
    }
    Set-AdapterCurrentEnvironment $installRoot $candidate.Id
    Add-UserPath $candidate.Bin
    Remove-UserPath (Join-Path $installRoot 'venv\Scripts')
    if ($isUpdate) { Write-Host 'CopilApter update complete. Provider settings and API keys were preserved.' -ForegroundColor Green }
    else { Write-Host 'CopilApter installation complete.' -ForegroundColor Green }
    Write-Host 'Open a new CMD, PowerShell, or Windows Terminal tab and run: copilot-ca (setup opens the first time; copilot-ca setup changes providers later)'
}
catch {
    Write-Host "`nSetup failed: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally {
    $ProgressPreference = $previousProgress
    if ($installLock) { $installLock.Dispose() }
    if ($wheelTempRoot -and (Test-Path -LiteralPath $wheelTempRoot)) { Remove-Item -LiteralPath $wheelTempRoot -Recurse -Force -ErrorAction SilentlyContinue }
    if ($sourceTempRoot) {
        $tempParent = [IO.Path]::GetFullPath((Split-Path -Parent $sourceTempRoot)).TrimEnd('\')
        $expectedParent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
        if ($tempParent -ieq $expectedParent -and (Split-Path -Leaf $sourceTempRoot) -like 'copilapter-source-*' -and (Test-Path -LiteralPath $sourceTempRoot)) {
            Remove-Item -LiteralPath $sourceTempRoot -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}
