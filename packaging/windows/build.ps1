param(
    [string] $CairoDirectory = $env:CAIROCFFI_DLL_DIRECTORIES,
    [string] $Python,
    [string] $InnoSetupCompiler,
    [switch] $PortableOnly
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$dist = Join-Path $repo 'dist'
$build = Join-Path $repo 'build'
$venv = Join-Path $build 'windows-venv'
$buildPython = Join-Path $venv 'Scripts\python.exe'

function Invoke-BuildCommand([string] $Program, [string[]] $Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program exited with code $LASTEXITCODE." }
}

if (-not $CairoDirectory) { $CairoDirectory = 'C:\msys64\ucrt64\bin' }
if (-not (Test-Path -LiteralPath (Join-Path $CairoDirectory 'libcairo-2.dll') -PathType Leaf)) {
    throw "Cairo was not found in '$CairoDirectory'. Install the MSYS2 UCRT64 Cairo package and pass its bin directory with -CairoDirectory."
}
$CairoDirectory = (Resolve-Path -LiteralPath $CairoDirectory).Path

if (-not $PortableOnly -and -not $InnoSetupCompiler) {
    $iscc = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($iscc) { $InnoSetupCompiler = $iscc.Source }
    $userPrograms = Join-Path $env:LOCALAPPDATA 'Programs'
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $userPrograms)) {
        if ($InnoSetupCompiler -or -not $base) { continue }
        foreach ($folder in @('Inno Setup 7', 'Inno Setup 6')) {
            $candidate = Join-Path $base "$folder\ISCC.exe"
            if (Test-Path -LiteralPath $candidate -PathType Leaf) {
                $InnoSetupCompiler = $candidate
                break
            }
        }
    }
    if (-not $InnoSetupCompiler) {
        throw 'Install Inno Setup 6.3 or newer, pass -InnoSetupCompiler with the path to ISCC.exe, or use -PortableOnly.'
    }
}

$oldPath = $env:PATH
$oldCairo = $env:CAIROCFFI_DLL_DIRECTORIES
Push-Location $repo
try {
    if (-not (Test-Path -LiteralPath $buildPython -PathType Leaf)) {
        if ($Python) {
            Invoke-BuildCommand $Python @('-m', 'venv', $venv)
        } else {
            Invoke-BuildCommand 'py' @('-3.12', '-m', 'venv', $venv)
        }
    }
    Invoke-BuildCommand $buildPython @(
        '-c', "import platform, sys; assert sys.platform == 'win32' and sys.maxsize > 2**32 and platform.machine() == 'AMD64', 'Use x64 Windows Python'"
    )
    Invoke-BuildCommand $buildPython @('-m', 'pip', 'install', '.[web]', 'pyinstaller>=6,<7')

    $env:PATH = "$CairoDirectory;$oldPath"
    $env:CAIROCFFI_DLL_DIRECTORIES = $CairoDirectory
    Invoke-BuildCommand $buildPython @(
        '-m', 'PyInstaller', '--noconfirm', '--distpath', $dist, '--workpath', $build,
        (Join-Path $PSScriptRoot 'ScoreTransposer.spec')
    )
    if (-not $PortableOnly) {
        $version = & $buildPython -c "from importlib.metadata import version; print(version('scoretranspose'))"
        if ($LASTEXITCODE -ne 0) { throw 'Could not read the Score Transposer version.' }
        Invoke-BuildCommand $InnoSetupCompiler @(
            "/DAppVersion=$version", "/O$dist", (Join-Path $PSScriptRoot 'ScoreTransposer.iss')
        )
        Write-Host "Installer: $(Join-Path $dist 'ScoreTransposerSetup.exe')"
    }
    Write-Host "Portable app: $(Join-Path $dist 'ScoreTransposer.exe')"
} finally {
    Pop-Location
    $env:PATH = $oldPath
    $env:CAIROCFFI_DLL_DIRECTORIES = $oldCairo
}
