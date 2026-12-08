# Graba las dos antenas con las herramientas de Windows, copia a WSL y abre la app.
# Uso normal: doble clic en medir.bat
param(
  [ValidateRange(60,900)][int]$Segundos = 180,
  [switch]$Intercambiar,          # dongle 1 = referencia
  [switch]$SoloApp,               # no grabar, solo abrir la app
  [string]$Distro = "",            # vacio = distro WSL por defecto
  [string]$Ganancia = "49.6"
)
$ErrorActionPreference = "Stop"
$Fs = 2048000
$L1 = 1575420000
$wslArgs = @()
if ($Distro) { $wslArgs = @("-d", $Distro) }

function Abrir-App {
  $arriba = Test-NetConnection 127.0.0.1 -Port 5173 -InformationLevel Quiet -WarningAction SilentlyContinue
  if (-not $arriba) {
    Start-Process wsl.exe -ArgumentList ($wslArgs + @("--cd", "~", "--", "bash", "TwoMice-DGPS/windows/app.sh"))
    Write-Host "Arrancando la app..."
    for ($i = 0; $i -lt 30 -and -not $arriba; $i++) {
      Start-Sleep 2
      $arriba = Test-NetConnection 127.0.0.1 -Port 5173 -InformationLevel Quiet -WarningAction SilentlyContinue
    }
  }
  if (-not $arriba) { throw "La app no respondio en el puerto 5173. Revise la ventana de WSL." }
  Start-Process "http://127.0.0.1:5173"
}

if ($SoloApp) { Abrir-App; return }

$tools = Join-Path $PSScriptRoot "rtl-sdr"
$rtlSdr  = Join-Path $tools "rtl_sdr.exe"
$rtlBias = Join-Path $tools "rtl_biast.exe"
$rtlTest = Join-Path $tools "rtl_test.exe"
foreach ($f in $rtlSdr, $rtlBias, $rtlTest) {
  if (-not (Test-Path $f)) { throw "Falta $f (ver windows\LEEME.md, paso 2)" }
}

# Comprobar WSL ANTES de grabar, para no perder una medicion
$destino = (& wsl.exe @wslArgs --cd ~ -- wslpath -a -w TwoMice-DGPS/data/raw)
if ($LASTEXITCODE -ne 0 -or -not $destino -or -not (Test-Path $destino)) {
  throw "No encuentro TwoMice-DGPS en WSL. Ejecute windows/instalar.sh (ver LEEME.md)."
}

# Las herramientas rtl_* escriben en stderr: no tratarlo como error
$ErrorActionPreference = "Continue"
$lista = (& $rtlTest -t 2>&1 | Out-String)
$ErrorActionPreference = "Stop"
Write-Host $lista
if ($lista -notmatch "Found\s+([2-9])\s+device") { throw "No se detectan dos RTL-SDR (revise USB y Zadig)." }

$idx = @(0, 1)
if ($Intercambiar) { $idx = @(1, 0) }
Write-Host "Referencia = dongle $($idx[0]) | Movil = dongle $($idx[1])"
Write-Host "Antenas a cielo abierto y quietas."
Read-Host "Pulse Enter para grabar $Segundos s"

$local = Join-Path $PSScriptRoot "grabaciones"
New-Item -ItemType Directory -Force $local | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$muestras = [long]$Fs * $Segundos
$nombres = @("$stamp-ref", "$stamp-rover")
$procs = @()

try {
  foreach ($i in $idx) {
    $ErrorActionPreference = "Continue"
    & $rtlBias -d $i -b 1 2>&1 | Out-Host
    $ErrorActionPreference = "Stop"
    if ($LASTEXITCODE -ne 0) { throw "No se pudo encender el bias-tee del dongle $i" }
  }
  for ($k = 0; $k -lt 2; $k++) {
    $salida = Join-Path $local "$($nombres[$k]).u8"
    $log = Join-Path $local "$($nombres[$k]).log"
    $procs += Start-Process $rtlSdr -PassThru -NoNewWindow -RedirectStandardError $log `
      -ArgumentList "-d $($idx[$k]) -f $L1 -s $Fs -g $Ganancia -n $muestras `"$salida`""
  }
  $limite = (Get-Date).AddSeconds($Segundos + 30)
  while (($procs | Where-Object { -not $_.HasExited }) -and (Get-Date) -lt $limite) {
    $faltan = [int]($limite.AddSeconds(-30) - (Get-Date)).TotalSeconds
    Write-Progress -Activity "Grabando las dos antenas" -Status "faltan $([Math]::Max(0,$faltan)) s"
    Start-Sleep 1
  }
}
finally {
  foreach ($p in $procs) { if (-not $p.HasExited) { $p.Kill(); $p.WaitForExit() } }
  $ErrorActionPreference = "Continue"
  foreach ($i in $idx) { & $rtlBias -d $i -b 0 2>&1 | Out-Host }
  $ErrorActionPreference = "Stop"
}

# Tamano exacto (no detecta huecos dentro de la grabacion)
$esperado = $muestras * 2
foreach ($n in $nombres) {
  $f = Join-Path $local "$n.u8"
  $tam = 0
  if (Test-Path $f) { $tam = (Get-Item $f).Length }
  if ($tam -ne $esperado) { throw "$n.u8 incompleto ($tam de $esperado bytes). Ver $n.log" }
}

Write-Host "Copiando a WSL..."
foreach ($n in $nombres) { Copy-Item (Join-Path $local "$n.u8") $destino }

Abrir-App
Write-Host "En la app elija '$stamp-ref.u8 + $stamp-rover.u8' y pulse Procesar."
Write-Host "Las copias de Windows quedan en $local (borrelas cuando ya no las necesite)."
