# Arma el instalador de MEF Cusco. Correr en Windows.
#
#   powershell -ExecutionPolicy Bypass -File empaquetar\construir.ps1
#   (o doble clic en empaquetar\Construir.bat)
#
# Hace, en orden: prepara el entorno, empaqueta con PyInstaller y compila el
# instalador con Inno Setup. La version sale de app\version.py y de ningun
# otro lado.

param([string]$Iscc = "")

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz

# ---- version: unica fuente de verdad ----
$version = (Select-String -Path "app\version.py" -Pattern '^VERSION\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
if (-not $version) { throw "No pude leer VERSION de app\version.py" }
Write-Host "Version a construir: $version" -ForegroundColor Cyan

$repo = (Select-String -Path "app\version.py" -Pattern '^REPO\s*=\s*"([^"]*)"').Matches[0].Groups[1].Value
if (-not $repo) {
  Write-Host "AVISO: REPO esta vacio en app\version.py." -ForegroundColor Yellow
  Write-Host "       La app NO va a buscar actualizaciones." -ForegroundColor Yellow
}

# ---- entorno ----
$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
  Write-Host "Creando el entorno virtual..." -ForegroundColor Cyan
  $base = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
  if ($base -eq "py") { & py -3 -m venv .venv } else { & python -m venv .venv }
}
& $py -m pip install --upgrade pip --quiet
& $py -m pip install -r requisitos.txt pyinstaller --quiet
if ($LASTEXITCODE -ne 0) { throw "Fallo la instalacion de dependencias" }

# ---- empaquetado ----
Write-Host "Empaquetando con PyInstaller (tarda varios minutos)..." -ForegroundColor Cyan
if (Test-Path "dist\MefCusco") { Remove-Item -Recurse -Force "dist\MefCusco" }
& $py -m PyInstaller "empaquetar\MefCusco.spec" --noconfirm --clean
if ($LASTEXITCODE -ne 0) { throw "Fallo PyInstaller" }
if (-not (Test-Path "dist\MefCusco\MefCusco.exe")) { throw "No se genero dist\MefCusco\MefCusco.exe" }

$mb = [math]::Round((Get-ChildItem -Recurse "dist\MefCusco" | Measure-Object -Sum Length).Sum / 1MB, 1)
Write-Host "  dist\MefCusco  ->  $mb MB" -ForegroundColor Green

# ---- instalador ----
# Inno Setup NO se agrega al PATH al instalarse, y la carpeta cambia segun la
# version. Se busca en este orden: PATH, el registro (que es donde el propio
# instalador deja la ruta), las carpetas habituales de las versiones 5 a 7, y
# por ultimo una busqueda acotada en Archivos de programa.
function Buscar-ISCC {
  $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }

  $claves = @(
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*_is1",
    "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*_is1"
  )
  foreach ($k in $claves) {
    foreach ($e in (Get-ItemProperty $k -ErrorAction SilentlyContinue)) {
      if ($e.DisplayName -like "Inno Setup*" -and $e.InstallLocation) {
        $p = Join-Path $e.InstallLocation "ISCC.exe"
        if (Test-Path $p) { return $p }
      }
    }
  }

  foreach ($base in @(${env:ProgramFiles(x86)}, $env:ProgramFiles)) {
    if (-not $base) { continue }
    foreach ($v in @(7, 6, 5)) {
      $p = Join-Path $base "Inno Setup $v\ISCC.exe"
      if (Test-Path $p) { return $p }
    }
  }

  foreach ($base in @(${env:ProgramFiles(x86)}, $env:ProgramFiles)) {
    if (-not $base) { continue }
    $hit = Get-ChildItem -Path $base -Filter ISCC.exe -Recurse -Depth 2 `
             -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($hit) { return $hit.FullName }
  }
  return $null
}

if ($Iscc -and (Test-Path $Iscc)) { $iscc = $Iscc } else { $iscc = Buscar-ISCC }
if (-not $iscc) {
  Write-Host ""
  Write-Host "No encontre ISCC.exe, el compilador de Inno Setup." -ForegroundColor Yellow
  Write-Host ""
  Write-Host "OJO: ISCC.exe no es el archivo que se descarga de la web. Es un"
  Write-Host "programa que queda DENTRO de la carpeta de Inno Setup al instalarlo,"
  Write-Host "normalmente en:"
  Write-Host "  C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
  Write-Host ""
  Write-Host "Para encontrarlo en esta maquina, correr:"
  Write-Host '  Get-ChildItem C:\ -Filter ISCC.exe -Recurse -ErrorAction SilentlyContinue | Select FullName'
  Write-Host ""
  Write-Host "Si aparece, pasar la ruta a este script:"
  Write-Host '  .\empaquetar\construir.ps1 -Iscc "C:\ruta\a\ISCC.exe"'
  Write-Host ""
  Write-Host "La carpeta dist\MefCusco ya quedo lista y se puede probar a mano."
  exit 1
}
Write-Host "Inno Setup: $iscc" -ForegroundColor Green

Write-Host "Compilando el instalador..." -ForegroundColor Cyan
& $iscc "/DMiVersion=$version" "empaquetar\instalador.iss"
if ($LASTEXITCODE -ne 0) { throw "Fallo Inno Setup" }

$salida = "empaquetar\Salida\MefCusco-Setup-$version.exe"
$smb = [math]::Round((Get-Item $salida).Length / 1MB, 1)
Write-Host ""
Write-Host "LISTO: $salida  ($smb MB)" -ForegroundColor Green
Write-Host ""
Write-Host "Para publicarlo como actualizacion:" -ForegroundColor Cyan
Write-Host "  gh release create v$version `"$salida`" --title `"v$version`" --notes `"...`""
