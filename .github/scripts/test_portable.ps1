param([string]$PackageDirectory = 'dist/xjtu-ww')

$ErrorActionPreference = 'Stop'
$package = (Resolve-Path -LiteralPath $PackageDirectory).Path
$buildRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../build'))
New-Item -ItemType Directory -Path $buildRoot -Force | Out-Null
$smokeDirectory = Join-Path $buildRoot "portable-smoke-$([guid]::NewGuid().ToString('N'))"
$stdout = Join-Path $buildRoot 'portable-smoke.stdout.log'
$stderr = Join-Path $buildRoot 'portable-smoke.stderr.log'
$environmentNames = @('PATH', 'QT_QPA_PLATFORM', 'ONEDNN_MAX_CPU_ISA', 'XJTU_WW_TELEMETRY_DISABLED')
$oldEnvironment = @{}
foreach ($name in $environmentNames) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$process = $null

try {
    Copy-Item -LiteralPath $package -Destination $smokeDirectory -Recurse
    foreach ($required in @('xjtu-ww.exe', 'version.txt', 'src/gui/CharacterCodeTab.cp312-win_amd64.pyd',
                            'src/char/BaseChar.cp312-win_amd64.pyd', 'workshop_bundle/teams.json',
                            'workshop_bundle/samples.json', 'THIRD_PARTY_NOTICES.md',
                            'src/char/Workshop.cp312-win_amd64.pyd', 'src/char/TeamVariants.cp312-win_amd64.pyd',
                            'src/gui/EndgameTab.cp312-win_amd64.pyd', 'src/gui/CombatReviewTab.cp312-win_amd64.pyd',
                            'src/gui/DailyDialogs.cp312-win_amd64.pyd', 'src/endgame/planner.cp312-win_amd64.pyd',
                            'src/task/account/DailyProgress.cp312-win_amd64.pyd',
                            'assets/char_heads/Yangyang.png', 'assets/nests/CureA.png',
                            'char_sources/BaseChar.py', 'char_sources/Lily.py',
                            'char_sources/Zani.py',
                            'onnxocr/models/ppocrv6/small/det/det.onnx',
                            'onnxocr/models/ppocrv6/small/rec/rec.onnx', 'playwright/driver/node.exe',
                            'src/task/GalGameTask.cp312-win_amd64.pyd', 'src/task/RahaiBlocksTask.cp312-win_amd64.pyd',
                            'src/task/rahai_blocks.cp312-win_amd64.pyd')) {
        if (-not (Test-Path -LiteralPath (Join-Path $smokeDirectory $required))) {
            throw "Missing portable runtime file: $required"
        }
    }
    foreach ($source in @('GalGameTask', 'RahaiBlocksTask', 'rahai_blocks', 'TowerTask', 'MatrixTask', 'WastesTask')) {
        if (Test-Path -LiteralPath (Join-Path $smokeDirectory "src/task/$source.py")) {
            throw "Unexpected plaintext task source: $source.py"
        }
    }
    $executable = Join-Path $smokeDirectory 'xjtu-ww.exe'
    $identity = [Diagnostics.FileVersionInfo]::GetVersionInfo($executable)
    $version = (Get-Content -LiteralPath (Join-Path $smokeDirectory 'version.txt') -Raw).Trim()
    if ($identity.ProductName -ne 'XJTU-WW' -or
        $identity.FileDescription -ne 'XJTU-WW' -or
        $identity.OriginalFilename -ne 'xjtu-ww.exe' -or
        $identity.ProductVersion -ne $version) {
        throw 'Portable executable metadata does not match the XJTU-WW package.'
    }
    # Exclude developer-installed DLLs from the portable runtime's search path.
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    $env:QT_QPA_PLATFORM = 'offscreen'
    $env:XJTU_WW_TELEMETRY_DISABLED = '1'
    $env:ONEDNN_MAX_CPU_ISA = 'AVX2'
    $process = Start-Process -FilePath $executable `
        -WorkingDirectory $buildRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    $deadline = (Get-Date).AddSeconds(90)
    do {
        Start-Sleep -Milliseconds 250
        $process.Refresh()
        [string]$output = Get-Content -LiteralPath $stdout -Raw
        [string]$errors = Get-Content -LiteralPath $stderr -Raw
        if ($errors -match 'Traceback \(most recent call last\)') {
            throw "Portable startup failed. See $stderr"
        }
        if ($process.HasExited) {
            throw "Portable app exited during startup ($($process.ExitCode)). See $stderr"
        }
        if ($output -match 'Window has fully displayed' -and $output -match 'default ocr init end') {
            Write-Host 'Portable app opened its main window and initialized OCR with an isolated PATH.'
            return
        }
    } while ((Get-Date) -lt $deadline)
    throw "Portable startup timed out. See $stdout and $stderr"
} finally {
    if ($process -and -not $process.HasExited) {
        Stop-Process -Id $process.Id
        $process.WaitForExit()
    }
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], 'Process')
    }
    $smokeDirectory = [IO.Path]::GetFullPath($smokeDirectory)
    if (-not $smokeDirectory.StartsWith($buildRoot + [IO.Path]::DirectorySeparatorChar,
                                       [StringComparison]::OrdinalIgnoreCase)) {
        throw "Cleanup path is outside the build directory: $smokeDirectory"
    }
    if (Test-Path -LiteralPath $smokeDirectory) {
        Remove-Item -LiteralPath $smokeDirectory -Recurse -Force
    }
}
