<#
.SYNOPSIS
Prepara el entorno compartido por los tres módulos y el launcher.
.PARAMETER Python
Ruta a una instalación de Python 3.13 de 64 bits.
#>
param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Repository = Split-Path -Parent $MyInvocation.MyCommand.Path
$Environment = Join-Path $Repository ".venv"

if ($Python) {
    if (-not (Test-Path -LiteralPath $Python)) {
        throw "No se encontró Python en '$Python'."
    }
    $PythonCommand = $Python
    $PythonArguments = @()
} else {
    $PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
    $PythonExecutable = Get-Command python -ErrorAction SilentlyContinue
    if ($PythonLauncher) {
        $PythonCommand = $PythonLauncher.Source
        $PythonArguments = @("-3.13")
    } elseif ($PythonExecutable) {
        $PythonCommand = $PythonExecutable.Source
        $PythonArguments = @()
    } else {
        throw "No se encontró Python 3.13. Instálelo o indique su ruta con -Python."
    }
}

if (-not (Test-Path -LiteralPath $Environment)) {
    & $PythonCommand @PythonArguments -c "import struct, sys; sys.exit(0 if sys.version_info[:2] == (3, 13) and struct.calcsize('P') == 8 else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "Use Python 3.13 de 64 bits para crear el entorno de CamTrapFlow."
    }
    & $PythonCommand @PythonArguments -m venv $Environment
    if ($LASTEXITCODE -ne 0) {
        throw "No fue posible crear el entorno virtual de CamTrapFlow."
    }
}

$EnvironmentPython = Join-Path $Environment "Scripts\python.exe"
& $EnvironmentPython -c "import struct, sys; sys.exit(0 if sys.version_info[:2] == (3, 13) and struct.calcsize('P') == 8 else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "El entorno .venv debe usar Python 3.13 de 64 bits. Mueva el entorno anterior y vuelva a ejecutar este script."
}
& $EnvironmentPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "No fue posible actualizar pip. Revise la conexión a Internet."
}
& $EnvironmentPython -m pip install -r (Join-Path $Repository "requirements-dev.txt")
if ($LASTEXITCODE -ne 0) {
    throw "No fue posible instalar las dependencias de CamTrapFlow. Revise la conexión a Internet."
}

Write-Host "Entorno listo: $EnvironmentPython"
Write-Host "En VS Code seleccione el intérprete .venv\Scripts\python.exe."
