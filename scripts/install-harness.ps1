[CmdletBinding()]
param(
    [Alias("d")]
    [string]$Directory = $env:HARNESS_TARGET_DIR,
    [Alias("y")]
    [switch]$Yes,
    [switch]$Merge,
    [switch]$WithEngineeringWisdom,
    [switch]$RefreshAgentShim,
    [switch]$Override,
    [switch]$Force,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

function Write-Step([string]$Message) {
    Write-Host $Message
}

function Fail([string]$Message) {
    throw "Error: $Message"
}

function Resolve-TargetPath([string]$PathValue) {
    if ([string]::IsNullOrWhiteSpace($PathValue)) {
        $PathValue = (Get-Location).Path
    }

    $expanded = [Environment]::ExpandEnvironmentVariables($PathValue)
    if ($expanded.StartsWith("~")) {
        $expanded = Join-Path $HOME $expanded.Substring(1).TrimStart("\", "/")
    }
    if ([System.IO.Path]::IsPathRooted($expanded)) {
        return [System.IO.Path]::GetFullPath($expanded)
    }
    return [System.IO.Path]::GetFullPath((Join-Path (Get-Location).Path $expanded))
}

function Get-SourceMode {
    if ($PSScriptRoot) {
        $candidate = Split-Path -Parent $PSScriptRoot
        if ((Test-Path (Join-Path $candidate "AGENTS.md")) -and (Test-Path (Join-Path $candidate "docs/HARNESS.md"))) {
            return @{ Mode = "local"; Root = $candidate }
        }
    }
    return @{ Mode = "remote"; Root = "" }
}

function Read-RemoteText([string]$Url) {
    if ($Url.StartsWith("file://")) {
        return Get-Content -LiteralPath ([uri]$Url).LocalPath -Raw
    }
    return (Invoke-WebRequest -UseBasicParsing -Uri $Url).Content
}

function Write-SourceFile([string]$Relative, [string]$Target) {
    if ($Relative -eq "AGENTS.md") {
        $block = (Read-SourceText "scripts/agent-harness-block.md").TrimEnd("`r", "`n")
        Set-Content -LiteralPath $Target -Value ("# Agent Instructions`n`n" + $block + "`n") -NoNewline
        return
    }

    if ($script:Source.Mode -eq "local") {
        $source = Join-Path $script:Source.Root $Relative
        if (!(Test-Path $source)) {
            Fail "Source file missing: $source"
        }
        Copy-Item -LiteralPath $source -Destination $Target -Force
        return
    }

    $url = "$script:SourceBaseUrl/$($Relative -replace '\\','/')"
    if ($url.StartsWith("file://")) {
        Copy-Item -LiteralPath ([uri]$url).LocalPath -Destination $Target -Force
    } else {
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $Target
    }
}

function Read-SourceText([string]$Relative) {
    if ($script:Source.Mode -eq "local") {
        $source = Join-Path $script:Source.Root $Relative
        if (!(Test-Path $source)) {
            Fail "Source file missing: $source"
        }
        return Get-Content -LiteralPath $source -Raw
    }

    $url = "$script:SourceBaseUrl/$($Relative -replace '\\','/')"
    return Read-RemoteText $url
}

function Read-PayloadManifest([string]$Manifest) {
    if ($script:Source.Mode -eq "local") {
        $path = Join-Path $script:Source.Root $Manifest
        if (!(Test-Path $path)) {
            Fail "Payload manifest missing: $path"
        }
        return Get-Content -LiteralPath $path
    }

    $url = "$script:SourceBaseUrl/$Manifest"
    try {
        return ((Read-RemoteText $url) -split "\r?\n")
    } catch {
        Fail "Could not download $url"
    }
}

function Get-PayloadFiles([string]$Manifest) {
    foreach ($line in (Read-PayloadManifest $Manifest)) {
        $relative = $line.Trim()
        if ([string]::IsNullOrWhiteSpace($relative) -or $relative.StartsWith("#")) {
            continue
        }
        $relative
    }
}

function Copy-HarnessFile([string]$Relative) {
    $target = Join-Path $script:TargetDir $Relative

    if (Test-Path $target) {
        if ($script:ConflictAction -eq "merge") {
            Write-Step "skip     $Relative (merge keeps existing file)"
            $script:Skipped++
        } elseif ($Force) {
            if ($DryRun) {
                Write-Step "overwrite $Relative (backup first)"
            } else {
                $backup = Join-Path $script:BackupDir $Relative
                New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backup) | Out-Null
                Copy-Item -LiteralPath $target -Destination $backup -Force
                Write-SourceFile $Relative $target
                Write-Step "updated  $Relative (backup: $($backup.Substring($script:TargetDir.Length + 1)))"
            }
            $script:Updated++
        } else {
            Write-Step "skip     $Relative (already exists)"
            $script:Skipped++
        }
        return
    }

    if ($DryRun) {
        Write-Step "create   $Relative"
    } else {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
        Write-SourceFile $Relative $target
        Write-Step "created  $Relative"
    }
    $script:Created++
}

function Get-AgentShimBlock {
    return (Read-SourceText "scripts/agent-harness-block.md").TrimEnd("`r", "`n")
}

function Assert-HarnessMarkers([string]$Content, [string]$Label) {
    $begin = [regex]::Matches($Content, '<!-- HARNESS:BEGIN -->')
    $end = [regex]::Matches($Content, '<!-- HARNESS:END -->')
    if ($begin.Count -eq 0 -and $end.Count -eq 0) {
        return
    }
    if ($begin.Count -ne 1 -or $end.Count -ne 1) {
        Fail "$Label must contain exactly one complete Harness marker pair"
    }
    if ($begin[0].Index -ge $end[0].Index) {
        Fail "$Label Harness markers are out of order"
    }
}

function Get-CustomSectionsInBlock([string]$Content) {
    # Sections an older install or a person added inside the markers whose
    # heading is not a Harness heading; a refresh moves them below the block.
    $match = [regex]::Match($Content, "(?s)<!-- HARNESS:BEGIN -->(.*?)<!-- HARNESS:END -->")
    if (!$match.Success) { return "" }
    $kept = New-Object System.Collections.Generic.List[string]
    $capture = $false
    foreach ($line in ($match.Groups[1].Value -split "`r?`n")) {
        if ($line -match '^## ') { $capture = ($line -notmatch '^## Harness') }
        if ($capture) { $kept.Add($line) }
    }
    return (($kept -join "`n").TrimEnd())
}

function Refresh-AgentShimFile {
    # The marked block belongs to Harness, so a merge or an update keeps it
    # current too; a fresh install already wrote it.
    if (!$RefreshAgentShim -and $script:ConflictAction -ne "merge") {
        return
    }
    $target = Join-Path $script:TargetDir "AGENTS.md"
    if (!(Test-Path $target)) {
        return
    }

    $content = Get-Content -LiteralPath $target -Raw
    Assert-HarnessMarkers $content "AGENTS.md"

    $block = Get-AgentShimBlock
    $current = [regex]::Match($content, "(?s)<!-- HARNESS:BEGIN -->.*?<!-- HARNESS:END -->")
    if ($current.Success -and $current.Value -eq $block) {
        Write-Step "skip     AGENTS.md (Harness block current)"
        return
    }
    if ($current.Success -and $current.Value -match "harness-cli") {
        Write-Step "note     AGENTS.md has a protocol-v1 Harness block; replacing it (see docs/product/migrating-from-protocol-v1.md in the Harness source)"
    }
    $custom = Get-CustomSectionsInBlock $content

    if ($DryRun) {
        Write-Step "refresh  AGENTS.md (replace marked Harness block, backup first)"
        $script:Updated++
        return
    }

    New-Item -ItemType Directory -Force -Path $script:BackupDir | Out-Null
    $backup = Join-Path $script:BackupDir "AGENTS.md"
    if (!(Test-Path $backup)) {
        Copy-Item -LiteralPath $target -Destination $backup
    }

    if ($current.Success) {
        $replacement = if ($custom) { $block + "`n`n" + $custom } else { $block }
        $content = [regex]::Replace($content, "(?s)<!-- HARNESS:BEGIN -->.*?<!-- HARNESS:END -->", [System.Text.RegularExpressions.MatchEvaluator]{ param($m) $replacement })
        foreach ($heading in ($custom -split "`n" | Where-Object { $_ -match '^## ' })) {
            Write-Step "moved    AGENTS.md section `"$($heading.Substring(3))`" outside the Harness block"
        }
    } else {
        $content = $content.TrimEnd() + "`n`n" + $block + "`n"
    }
    Set-Content -LiteralPath $target -Value $content -NoNewline
    Write-Step "updated  AGENTS.md (refreshed Harness block; backup: $($backup.Substring($script:TargetDir.Length + 1)))"
    $script:Updated++
}

function Get-HarnessReleaseTag {
    if ($env:HARNESS_CORE_RELEASE_TAG) { return $env:HARNESS_CORE_RELEASE_TAG.Trim() }
    if ($script:Source.Mode -eq "local") {
        $path = Join-Path $script:Source.Root "scripts/harness-release-tag"
        if (!(Test-Path $path)) { Fail "Harness core release tag is missing: $path" }
        return ((Get-Content -LiteralPath $path | Where-Object { $_ -match "\S" -and $_ -notmatch "^\s*#" } | Select-Object -First 1) -as [string]).Trim()
    }
    if ($env:HARNESS_CORE_SOURCE_BASE_URL) {
        # An explicit source names its own release pointer.
        try {
            $text = Read-RemoteText "$script:CoreSourceBaseUrl/scripts/harness-release-tag"
            return (($text -split "`n" | Where-Object { $_ -match "\S" -and $_ -notmatch "^\s*#" } | Select-Object -First 1) -as [string]).Trim()
        } catch {
            Fail "Harness core release tag is missing"
        }
    }
    # The default source reads the pointer from the latest published release,
    # never from main: main names a new release before its binaries exist.
    try {
        $text = Read-RemoteText "$script:CoreLatestReleaseUrl/download/harness-release-tag"
        $tag = (($text -split "`n" | Where-Object { $_ -match "\S" -and $_ -notmatch "^\s*#" } | Select-Object -First 1) -as [string])
        if ($tag) { return $tag.Trim() }
    } catch {}
    # Releases published before the pointer asset existed: follow the redirect.
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $script:CoreLatestReleaseUrl
        $final = if ($response.BaseResponse.ResponseUri) { $response.BaseResponse.ResponseUri.AbsoluteUri } else { $response.BaseResponse.RequestMessage.RequestUri.AbsoluteUri }
        if ($final -match "/releases/tag/(harness-v[^/?#]+)$") { return $Matches[1] }
    } catch {}
    Fail "Harness core release tag is missing"
}

function Merge-CoreGitignore([string]$Target) {
    $rules = @("# Harness core maintenance binary", "scripts/bin/harness", "scripts/bin/harness.exe", ".harness-backup/")
    $existing = if (Test-Path $Target) { Get-Content -LiteralPath $Target } else { @() }
    $missing = @($rules | Where-Object { $existing -notcontains $_ })
    if ($missing.Count -eq 0) {
        Write-Step "skip     .gitignore (Harness rules already present)"
        return
    }
    if ($DryRun) {
        Write-Step "update   .gitignore (append Harness core binary and backup rules)"
        return
    }
    $prefix = if ((Test-Path $Target) -and ((Get-Item $Target).Length -gt 0)) { "`n" } else { "" }
    Add-Content -LiteralPath $Target -Value ($prefix + (($missing -join "`n") + "`n")) -NoNewline
    Write-Step "updated  .gitignore (appended Harness core binary and backup rules)"
}

function Assert-NotReparsePoint([string]$Path, [string]$Label) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($null -ne $item -and (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)) {
        Fail "refusing symlink or reparse point for $Label"
    }
}

function Install-HarnessCore {
    $platform = if ($env:HARNESS_CORE_CLI_PLATFORM) { $env:HARNESS_CORE_CLI_PLATFORM } else { "windows-x64" }
    if ($platform -ne "windows-x64") { Fail "Unsupported Windows Harness core platform: $platform" }
    $stageRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("harness-core-" + [guid]::NewGuid().ToString("N"))
    $staged = Join-Path $stageRoot "harness.exe"
    $command = if (Test-Path (Join-Path $script:TargetDir ".harness-core/manifest.json")) { "update" } else { "install" }
    $pendingVersion = $null
    $sessionPath = Join-Path $script:TargetDir ".harness-core/update/session.json"
    if ($command -eq "update" -and (Test-Path $sessionPath)) {
        $pendingVersion = (Get-Content -LiteralPath $sessionPath -Raw | ConvertFrom-Json).to_version
        if ([string]::IsNullOrWhiteSpace($pendingVersion)) { Fail "could not read pending Harness update version" }
    }
    New-Item -ItemType Directory -Force -Path $stageRoot | Out-Null
    try {
        if ($env:HARNESS_CORE_BINARY) {
            if (!(Test-Path $env:HARNESS_CORE_BINARY)) { Fail "HARNESS_CORE_BINARY does not exist: $env:HARNESS_CORE_BINARY" }
            Copy-Item -LiteralPath $env:HARNESS_CORE_BINARY -Destination $staged
        } elseif ($script:Source.Mode -eq "local") {
            & cargo build --quiet --manifest-path (Join-Path $script:Source.Root "Cargo.toml") -p harness --locked
            if ($LASTEXITCODE -ne 0) { Fail "could not build the local Rust harness CLI" }
            Copy-Item -LiteralPath (Join-Path $script:Source.Root "target/debug/harness.exe") -Destination $staged
        } else {
            $releaseTag = if ($pendingVersion) { "harness-v$pendingVersion" } else { Get-HarnessReleaseTag }
            if ($releaseTag -notmatch '^harness-v[0-9]+\.[0-9]+\.[0-9]+(?:[-.][A-Za-z0-9]+)*$') { Fail "invalid Harness core release tag: $releaseTag" }
            $baseUrl = if ($env:HARNESS_CORE_CLI_BASE_URL) { $env:HARNESS_CORE_CLI_BASE_URL.TrimEnd("/") } else { "https://github.com/amagumolabs/repository-harness/releases/download/$releaseTag" }
            $binaryUrl = "$baseUrl/harness-windows-x64.exe"
            $checksumUrl = "$binaryUrl.sha256"
            $checksum = "$staged.sha256"
            if ($binaryUrl.StartsWith("file://")) {
                Copy-Item -LiteralPath ([uri]$binaryUrl).LocalPath -Destination $staged
                Copy-Item -LiteralPath ([uri]$checksumUrl).LocalPath -Destination $checksum
            } else {
                Invoke-WebRequest -UseBasicParsing -Uri $binaryUrl -OutFile $staged
                Invoke-WebRequest -UseBasicParsing -Uri $checksumUrl -OutFile $checksum
            }
            $expected = ((Get-Content -LiteralPath $checksum -Raw) -split "\s+")[0].ToLowerInvariant()
            $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $staged).Hash.ToLowerInvariant()
            if ([string]::IsNullOrWhiteSpace($expected) -or $expected -ne $actual) { Fail "Checksum mismatch for harness-windows-x64.exe: expected $expected, got $actual" }
            $reportedVersion = ((& $staged --version) -split "\s+")[-1]
            if ($LASTEXITCODE -ne 0 -or $reportedVersion -ne $releaseTag.Substring(9)) {
                Fail "Harness core release identity mismatch: tag=$($releaseTag.Substring(9)), binary=$reportedVersion"
            }
        }

        $runner = $staged
        $arguments = @($command, "--directory", $script:TargetDir)
        if ($command -eq "update") { $arguments += "--candidate" }
        if ($pendingVersion) { $arguments += "--continue" }
        if ($DryRun) { $arguments += "--dry-run" }
        $target = $null
        $targetTemp = $null
        if (!$DryRun) {
            $target = Join-Path $script:TargetDir "scripts/bin/harness.exe"
            Assert-NotReparsePoint (Join-Path $script:TargetDir "scripts") "repository scripts directory"
            Assert-NotReparsePoint (Join-Path $script:TargetDir "scripts/bin") "repository scripts/bin directory"
            Assert-NotReparsePoint $target "repository Harness executable"
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
            $targetTemp = Join-Path (Split-Path -Parent $target) (".harness." + [guid]::NewGuid().ToString("N") + ".tmp")
            Copy-Item -LiteralPath $staged -Destination $targetTemp
            if ((Test-Path $target) -and ((Get-FileHash -LiteralPath $target).Hash -ne (Get-FileHash -LiteralPath $staged).Hash)) {
                $backup = Join-Path $script:BackupDir "scripts/bin/harness.exe"
                New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backup) | Out-Null
                Copy-Item -LiteralPath $target -Destination $backup -Force
            }
        }
        & $runner @arguments
        $commandStatus = $LASTEXITCODE
        if ($commandStatus -eq 2 -and !$DryRun) {
            $retained = Join-Path $script:TargetDir ".harness-core/update-candidate/harness.exe"
            Assert-NotReparsePoint (Join-Path $script:TargetDir ".harness-core") ".harness-core"
            Assert-NotReparsePoint (Join-Path $script:TargetDir ".harness-core/update-candidate") "retained candidate directory"
            Assert-NotReparsePoint $retained "retained update candidate"
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $retained) | Out-Null
            Copy-Item -LiteralPath $staged -Destination $retained -Force
        }
        if ($commandStatus -eq 0 -and !$DryRun) {
            if (Test-Path $target) {
                [System.IO.File]::Replace($targetTemp, $target, $null)
            } else {
                Move-Item -LiteralPath $targetTemp -Destination $target
            }
            Remove-Item -LiteralPath (Join-Path $script:TargetDir ".harness-core/update-candidate") -Recurse -Force -ErrorAction SilentlyContinue
            Merge-CoreGitignore (Join-Path $script:TargetDir ".gitignore")
            Write-Step "installed scripts/bin/harness.exe ($platform)"
        } elseif ($targetTemp) {
            Remove-Item -LiteralPath $targetTemp -Force -ErrorAction SilentlyContinue
        }
        if ($commandStatus -eq 2) { Fail "Harness core update needs resolution; edit .harness-core/update/resolved/, then rerun this installer or harness update --continue" }
        if ($commandStatus -ne 0) { Fail "harness $command failed with exit code $commandStatus" }
    } finally {
        Remove-Item -LiteralPath $stageRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Install-EngineeringWisdom {
    if (!$WithEngineeringWisdom) { return }
    foreach ($file in (Get-PayloadFiles $script:EngineeringWisdomPayloadManifest)) {
        Copy-HarnessFile $file
    }
}

$script:Created = 0
$script:Updated = 0
$script:Skipped = 0
$script:Source = Get-SourceMode
$script:SourceBaseUrl = if ($env:HARNESS_SOURCE_BASE_URL) { $env:HARNESS_SOURCE_BASE_URL.TrimEnd("/") } else { "https://raw.githubusercontent.com/amagumolabs/repository-harness/main" }
$script:CoreSourceBaseUrl = if ($env:HARNESS_CORE_SOURCE_BASE_URL) { $env:HARNESS_CORE_SOURCE_BASE_URL.TrimEnd("/") } else { "https://raw.githubusercontent.com/amagumolabs/repository-harness/main" }
$script:CoreLatestReleaseUrl = if ($env:HARNESS_CORE_LATEST_RELEASE_URL) { $env:HARNESS_CORE_LATEST_RELEASE_URL.TrimEnd("/") } else { "https://github.com/amagumolabs/repository-harness/releases/latest" }
$script:PayloadManifest = "scripts/harness-install-files.txt"
$script:EngineeringWisdomPayloadManifest = "scripts/engineering-wisdom-install-files.txt"
$script:TargetDir = Resolve-TargetPath $Directory
$script:BackupDir = Join-Path $script:TargetDir (".harness-backup/" + (Get-Date -Format "yyyyMMddHHmmss"))
$script:ConflictAction = "install"

if ($Merge -and $Override) {
    Fail "Use only one of -Merge or -Override"
}

if (!$DryRun -and !(Test-Path $script:TargetDir)) {
    New-Item -ItemType Directory -Force -Path $script:TargetDir | Out-Null
}

$protectedPaths = @("AGENTS.md", "docs")
$conflicts = @($protectedPaths | Where-Object { Test-Path (Join-Path $script:TargetDir $_) })
if (!$Merge -and !$Override -and (Test-Path (Join-Path $script:TargetDir ".harness-core/manifest.json"))) {
    $script:ConflictAction = "merge"
    Write-Step "Harness is already installed here; updating it and keeping existing files."
} elseif ($conflicts.Count -gt 0) {
    if ($Merge) {
        $script:ConflictAction = "merge"
        Write-Step "Continuing with merge. Existing files are kept; the marked Harness block in AGENTS.md is refreshed."
    } elseif ($Override) {
        $script:ConflictAction = "override"
        foreach ($protected in $protectedPaths) {
            $path = Join-Path $script:TargetDir $protected
            if (!(Test-Path $path)) { continue }
            if ($DryRun) {
                Write-Step "override $protected (backup first)"
            } else {
                New-Item -ItemType Directory -Force -Path $script:BackupDir | Out-Null
                Move-Item -LiteralPath $path -Destination (Join-Path $script:BackupDir $protected)
                Write-Step "removed  $protected (backup: $($script:BackupDir.Substring($script:TargetDir.Length + 1))/$protected)"
            }
        }
    } elseif ($Yes) {
        Fail "target already contains protected Harness paths: $($conflicts -join ', '). Re-run with -Merge to add Harness beside them (existing files are kept, the marked Harness block in AGENTS.md is refreshed), or with -Override to back them up and replace them."
    } else {
        Write-Host "Warning: target already contains protected Harness paths: $($conflicts -join ', ')"
        $choice = Read-Host "Choose Merge, Override, or Stop [Stop]"
        switch -Regex ($choice) {
            "^(m|merge)$" { $script:ConflictAction = "merge"; Write-Step "Continuing with merge. Existing files are kept; the marked Harness block in AGENTS.md is refreshed." }
            "^(o|override)$" {
                $script:ConflictAction = "override"
                foreach ($protected in $protectedPaths) {
                    $path = Join-Path $script:TargetDir $protected
                    if (Test-Path $path) {
                        New-Item -ItemType Directory -Force -Path $script:BackupDir | Out-Null
                        Move-Item -LiteralPath $path -Destination (Join-Path $script:BackupDir $protected)
                    }
                }
            }
            default { Fail "installation stopped" }
        }
    }
}

if ($script:Source.Mode -eq "local") {
    Write-Step "Harness source: $($script:Source.Root)"
} else {
    Write-Step "Harness source: $script:SourceBaseUrl"
}
Write-Step "Harness profile: core"
if ($WithEngineeringWisdom) {
    Write-Step "Engineering wisdom: included (explicit opt-in)"
} else {
    Write-Step "Engineering wisdom: excluded"
}
Write-Step "Target project: $script:TargetDir"

Install-HarnessCore

Install-EngineeringWisdom
Refresh-AgentShimFile

Write-Step ""
Write-Step "Done. Core files are listed above by the harness binary; opt-in files and shims: created $script:Created, updated $script:Updated, skipped $script:Skipped."
if ($script:Skipped -gt 0 -and !$Force) {
    Write-Step "Existing files were left untouched. Re-run with -Force to overwrite with backups."
}
if ($Force -and $script:Updated -gt 0 -and !$DryRun) {
    Write-Step "Backups were written to: $script:BackupDir"
}
