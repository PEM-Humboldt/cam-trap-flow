[CmdletBinding()]
param(
    [string]$PythonPath = ".venv\Scripts\python.exe",
    [string]$FFmpegPath
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$moduleRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $moduleRoot $PythonPath
$spec = Join-Path $moduleRoot "Img2WI.spec"
$ffmpeg = if ($FFmpegPath) { $FFmpegPath } else { Join-Path $moduleRoot "app\bin\ffmpeg.exe" }
$distRoot = Join-Path $moduleRoot "dist"
$executable = Join-Path $distRoot "Img2WI.exe"
$checksumFile = Join-Path $distRoot "Img2WI.exe.sha256.txt"
$buildInfoFile = Join-Path $distRoot "BUILD_INFO.txt"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "No se encontró el entorno de desarrollo: $python. Consulte README.md."
}
if (-not (Test-Path -LiteralPath $ffmpeg -PathType Leaf)) {
    throw "No se encontró el ejecutable de FFmpeg en $ffmpeg. Consulte README.md."
}
$ffmpeg = (Resolve-Path -LiteralPath $ffmpeg).ProviderPath
if ([System.IO.Path]::GetFileName($ffmpeg) -ine 'ffmpeg.exe') {
    throw "Seleccione un archivo llamado ffmpeg.exe."
}

$previousFFmpeg = $env:CAMTRAPFLOW_BUILD_FFMPEG
Push-Location $moduleRoot
try {
    $env:CAMTRAPFLOW_BUILD_FFMPEG = $ffmpeg
    & $python -m PyInstaller $spec --noconfirm
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $executable -PathType Leaf)) {
        throw "PyInstaller no generó dist\Img2WI.exe correctamente."
    }

    $executableHash = (Get-FileHash -LiteralPath $executable -Algorithm SHA256).Hash
    Set-Content -LiteralPath $checksumFile -Value "$executableHash *Img2WI.exe" -Encoding ascii

    # FFmpeg escribe su identificación por stderr. cmd.exe combina los flujos
    # sin provocar NativeCommandError en Windows PowerShell 5.1.
    $versionCommand = "`"$ffmpeg`" -version 2>&1"
    $licenseCommand = "`"$ffmpeg`" -L 2>&1"
    $ffmpegVersion = (& $env:ComSpec /d /s /c $versionCommand | Select-Object -First 3) -join [Environment]::NewLine
    $ffmpegLicense = (& $env:ComSpec /d /s /c $licenseCommand | Select-Object -Last 13) -join [Environment]::NewLine
    $ffmpegHash = (Get-FileHash -LiteralPath $ffmpeg -Algorithm SHA256).Hash

    $buildInfo = @"
Img2WI — información de compilación
===================================

Código fuente propio: GNU GPL v3 o posterior (GPL-3.0-or-later).
Distribución pública: consulte los avisos de terceros y docs/DISTRIBUCION_WINDOWS.md.

SHA-256 de Img2WI.exe: $executableHash
SHA-256 de ffmpeg.exe incorporado: $ffmpegHash

FFmpeg utilizado:
$ffmpegVersion

Declaración del binario FFmpeg:
$ffmpegLicense
"@
    Set-Content -LiteralPath $buildInfoFile -Value $buildInfo -Encoding utf8

    [PSCustomObject]@{
        Executable = $executable
        Checksum = $checksumFile
        BuildInfo = $buildInfoFile
        Sha256 = $executableHash
    }
}
finally {
    $env:CAMTRAPFLOW_BUILD_FFMPEG = $previousFFmpeg
    Pop-Location
}
