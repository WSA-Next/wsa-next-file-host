param(
    [Parameter(Mandatory = $true)][string]$File,
    [string]$Path = "",
    [string]$DestinationPath = "",
    [long]$ModifiedAt = 0,
    [string]$Thumbprint = "4363C88D29B7E2B7015760885EF3AF97AAB455E6",
    [string]$SevenZip = ""
)
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$item = Get-Item -LiteralPath $File -ErrorAction Stop
if ($item.PSIsContainer) {
    throw "Input must be a compressed 7z payload file, not a directory: $File"
}
$filePath = $item.FullName

if ([string]::IsNullOrWhiteSpace($Path)) {
    $fullRoot = [IO.Path]::GetFullPath($repoRoot).TrimEnd('\') + '\'
    if ($filePath.StartsWith($fullRoot, [StringComparison]::OrdinalIgnoreCase)) {
        $Path = $filePath.Substring($fullRoot.Length)
    } else {
        $Path = [IO.Path]::GetFileName($filePath)
    }
}
$Path = $Path.Replace('\', '/').TrimStart('/')

if ([string]::IsNullOrWhiteSpace($DestinationPath)) {
    $manifestPath = Join-Path $repoRoot 'manifest.json'
    if (Test-Path -LiteralPath $manifestPath) {
        try {
            $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
            if ($manifest.destination_path) {
                $DestinationPath = [string]$manifest.destination_path
            }
        } catch {
            $DestinationPath = ""
        }
    }
    if ([string]::IsNullOrWhiteSpace($DestinationPath)) {
        $DestinationPath = '/'
    }
}

if ($ModifiedAt -le 0) {
    $ModifiedAt = ([DateTimeOffset]$item.LastWriteTimeUtc).ToUnixTimeSeconds()
}

$seven = $SevenZip
if ([string]::IsNullOrWhiteSpace($seven) -and $env:SEVENZIP) {
    $seven = $env:SEVENZIP
}
if ([string]::IsNullOrWhiteSpace($seven)) {
    $cmd = Get-Command 7z.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        $seven = $cmd.Source
    }
}
if ([string]::IsNullOrWhiteSpace($seven)) {
    foreach ($candidate in @(
        "$env:ProgramFiles\7-Zip\7z.exe",
        "${env:ProgramFiles(x86)}\7-Zip\7z.exe",
        "D:\WSA-Next\assets\7z.exe"
    )) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            $seven = $candidate
            break
        }
    }
}
if ([string]::IsNullOrWhiteSpace($seven)) {
    throw "7z.exe not found. Pass -SevenZip or set SEVENZIP."
}

function Get-Sha256Hex([string]$Target) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [IO.File]::OpenRead($Target)
        try {
            $hash = $sha.ComputeHash($stream)
        } finally {
            $stream.Dispose()
        }
    } finally {
        $sha.Dispose()
    }
    return ([BitConverter]::ToString($hash) -replace '-', '').ToLowerInvariant()
}

$archiveSize = [long]$item.Length
$archiveSha256 = Get-Sha256Hex $filePath

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("wsa-sign-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
try {
    & $seven x -y -bd "-o$tmp" $filePath | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "7z extraction failed for $filePath"
    }
    $extracted = @(Get-ChildItem -LiteralPath $tmp -Recurse -File -Force)
    if ($extracted.Count -ne 1) {
        throw "Expected exactly one file inside $filePath, found $($extracted.Count)"
    }
    $inner = $extracted[0]
    $innerSize = [long]$inner.Length
    $innerSha256 = Get-Sha256Hex $inner.FullName
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

$lines = @(
    "wsa-next-file-v2",
    $DestinationPath,
    $Path,
    [string]$ModifiedAt,
    "7z",
    [string]$archiveSize,
    $archiveSha256,
    [string]$innerSize,
    $innerSha256
)
$canonical = $lines -join "`n"
$canonicalBytes = (New-Object System.Text.UTF8Encoding($false)).GetBytes($canonical)

$cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$Thumbprint" -ErrorAction Stop
if (-not $cert.HasPrivateKey) {
    throw "Code-signing certificate private key is missing for thumbprint $Thumbprint"
}
$rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($cert)
if (-not $rsa) {
    throw "RSA private key is unavailable for thumbprint $Thumbprint"
}
$signatureBytes = $rsa.SignData(
    $canonicalBytes,
    [System.Security.Cryptography.HashAlgorithmName]::SHA256,
    [System.Security.Cryptography.RSASignaturePadding]::Pkcs1
)
$signatureB64 = [Convert]::ToBase64String($signatureBytes)

$metadata = [ordered]@{
    scheme = "wsa-next-file-v2"
    algorithm = "RSA-SHA256"
    path = $Path
    modified_at = $ModifiedAt
    compression = "7z"
    archive_size = $archiveSize
    archive_sha256 = $archiveSha256
    size = $innerSize
    sha256 = $innerSha256
    signature = $signatureB64
}
$sigPath = "$filePath.sig"
$json = ($metadata | ConvertTo-Json -Depth 4) + "`n"
[IO.File]::WriteAllText($sigPath, $json, (New-Object System.Text.UTF8Encoding($false)))

Write-Host "Signed: $Path"
Write-Host "Modified at: $ModifiedAt"
Write-Host "Archive SHA-256: $archiveSha256"
Write-Host "Original SHA-256: $innerSha256"
Write-Host "Signature file: $sigPath"
