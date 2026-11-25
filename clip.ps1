<#
.SYNOPSIS
    Script otomatis untuk memotong video YouTube menjadi format Vertikal 9:16 (Shorts/TikTok/Reels).

.DESCRIPTION
    Menjalankan AutoClip Studio dengan seluruh parameter yang sering dipakai.

.EXAMPLE
    # Jalankan interaktif (akan menanyakan URL YouTube):
    .\clip.ps1

.EXAMPLE
    # Jalankan langsung dengan URL:
    .\clip.ps1 "https://www.youtube.com/watch?v=VIDEO_ID"

.EXAMPLE
    # Mengambil top 3 klip terbaik dengan subtitle bahasa Indonesia (id):
    .\clip.ps1 "https://www.youtube.com/watch?v=VIDEO_ID" -Top 3 -SubLang "id"

.EXAMPLE
    # Hanya analisis highlight tanpa render:
    .\clip.ps1 "https://www.youtube.com/watch?v=VIDEO_ID" -AnalyzeOnly
#>

[CmdletBinding()]
param (
    [Parameter(Position = 0, Mandatory = $false, HelpMessage = "URL YouTube yang ingin dipotong")]
    [string]$Url,

    [Parameter(Mandatory = $false)]
    [int]$Top = 1,

    [Parameter(Mandatory = $false)]
    [ValidateSet("9:16", "1:1", "16:9")]
    [string]$Aspect = "9:16",

    [Parameter(Mandatory = $false)]
    [ValidateSet("blur_background", "center_crop", "fit")]
    [string]$Mode = "blur_background",

    [Parameter(Mandatory = $false)]
    [double]$MinDur = 25.0,

    [Parameter(Mandatory = $false)]
    [double]$MaxDur = 60.0,

    [Parameter(Mandatory = $false)]
    [string]$SubLang = "id",  # Ganti dengan 'en', 'id', dll.

    [Parameter(Mandatory = $false)]
    [string]$Bitrate = "6000k",

    [Parameter(Mandatory = $false)]
    [ValidateSet("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow")]
    [string]$Preset = "fast",

    [Parameter(Mandatory = $false)]
    [string]$OutDir = "./output",

    [Parameter(Mandatory = $false)]
    [switch]$NoSubs,

    [Parameter(Mandatory = $false)]
    [switch]$AnalyzeOnly,

    [Parameter(Mandatory = $false)]
    [switch]$Wormhole,

    [Parameter(Mandatory = $false)]
    [switch]$Send,

    [Parameter(Mandatory = $false)]
    [switch]$Tebar,

    [Parameter(Mandatory = $false)]
    [string]$TebarCaption,

    [Parameter(Mandatory = $false)]
    [string]$TebarTarget,

    [Parameter(Mandatory = $false)]
    [string]$TebarSchedule,

    [Parameter(Mandatory = $false)]
    [switch]$Draft,

    [Parameter(Mandatory = $false)]
    [switch]$Json
)

# Pastikan eksekusi selalu berada di direktori project
Set-Location -Path $PSScriptRoot

# Jika opsi -Send dipilih langsung, kirim klip yang ada via Wormhole
if ($Send) {
    Write-Host "`n>> [AutoClip Studio Wormhole Sender]" -ForegroundColor Cyan
    & uv run autoclip send
    exit $LASTEXITCODE
}

# Prompt URL jika belum diisi
if ([string]::IsNullOrWhiteSpace($Url)) {
    Write-Host "`n>> [AutoClip Studio PowerShell Runner]" -ForegroundColor Cyan
    $Url = Read-Host ">> Masukkan URL YouTube"
}

if ([string]::IsNullOrWhiteSpace($Url)) {
    Write-Error "URL YouTube tidak boleh kosong!"
    exit 1
}

$subLangInfo = "$SubLang (Indo -> English fallback -> Jika tidak ada: No Subtitle)"
if ($NoSubs) {
    $subLangInfo = "Dinonaktifkan"
}

if (-not $Json) {
    Write-Host "`n========================================================" -ForegroundColor DarkGray
    Write-Host " Memproses URL      : $Url" -ForegroundColor Green
    Write-Host " Jumlah Klip (Top)  : $Top" -ForegroundColor Yellow
    Write-Host " Aspect Ratio       : $Aspect ($Mode)" -ForegroundColor Yellow
    Write-Host " Durasi Klip        : $MinDur s - $MaxDur s" -ForegroundColor Yellow
    Write-Host " Subtitle Bahasa    : $subLangInfo" -ForegroundColor Yellow
    Write-Host " Output Folder      : $OutDir" -ForegroundColor Yellow
    Write-Host "========================================================`n" -ForegroundColor DarkGray
}

if ($AnalyzeOnly) {
    $cmdArgs = @("run", "autoclip", "analyze", $Url)
    if (-not [string]::IsNullOrWhiteSpace($SubLang)) {
        $cmdArgs += @("--sub-lang", $SubLang)
    }
    if ($Json) {
        $cmdArgs += "--json"
    }
    & uv @cmdArgs
    exit $LASTEXITCODE
}

# Susun argumen untuk uv run autoclip clip
$cmdArgs = @(
    "run", "autoclip", "clip", $Url,
    "--top", $Top,
    "--aspect", $Aspect,
    "--mode", $Mode,
    "--min-dur", $MinDur,
    "--max-dur", $MaxDur,
    "--out", $OutDir,
    "--bitrate", $Bitrate,
    "--preset", $Preset
)

if (-not [string]::IsNullOrWhiteSpace($SubLang)) {
    $cmdArgs += @("--sub-lang", $SubLang)
}

if ($NoSubs) {
    $cmdArgs += "--no-subs"
}

if ($Wormhole) {
    $cmdArgs += "--wormhole"
}

if ($Tebar) {
    $cmdArgs += "--tebar"
    if (-not [string]::IsNullOrWhiteSpace($TebarCaption)) {
        $cmdArgs += @("--tebar-caption", $TebarCaption)
    }
    if (-not [string]::IsNullOrWhiteSpace($TebarTarget)) {
        $cmdArgs += @("--tebar-target", $TebarTarget)
    }
    if (-not [string]::IsNullOrWhiteSpace($TebarSchedule)) {
        $cmdArgs += @("--tebar-schedule", $TebarSchedule)
    }
    if ($Draft) {
        $cmdArgs += "--tebar-draft"
    }
}

if ($Json) {
    $cmdArgs += "--json"
}

& uv @cmdArgs

if ($LASTEXITCODE -eq 0 -and (-not $Json)) {
    Write-Host "`n[OK] Selesai! File MP4 tersimpan di: $OutDir`n" -ForegroundColor Green
}
