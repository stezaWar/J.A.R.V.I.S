$dir = Split-Path -Parent $MyInvocation.MyCommand.Path

# Ищем pythonw.exe (запуск без чёрного окна)
$pythonw = $null
$candidates = @(
    @{ exe = 'python'; extra = @() },
    @{ exe = 'py'; extra = @('-3') }
)
foreach ($c in $candidates) {
    try {
        $a = @($c.extra) + @('-c', 'import sys; print(sys.executable)')
        $exe = & $c.exe @a 2>$null | Select-Object -First 1
        if ($exe) {
            $cand = ($exe.Trim()) -replace 'python\.exe$', 'pythonw.exe'
            if (Test-Path $cand) { $pythonw = $cand; break }
        }
    } catch {}
}

$shell = New-Object -ComObject WScript.Shell
function New-JarvisLink($path) {
    $lnk = $shell.CreateShortcut($path)
    if ($pythonw) {
        $lnk.TargetPath = $pythonw
        $lnk.Arguments = '"' + (Join-Path $dir 'launch.pyw') + '"'
    } else {
        $lnk.TargetPath = (Join-Path $dir 'START_JARVIS.vbs')
    }
    $lnk.WorkingDirectory = $dir
    $lnk.IconLocation = (Join-Path $dir 'jarvis_icon.ico')
    $lnk.Description = 'Джарвис — голосовой помощник'
    $lnk.Save()
}

$desktop = [Environment]::GetFolderPath('Desktop')
New-JarvisLink (Join-Path $desktop 'Джарвис.lnk')
New-JarvisLink (Join-Path $dir 'Джарвис.lnk')
try { New-JarvisLink (Join-Path ([Environment]::GetFolderPath('Programs')) 'Джарвис.lnk') } catch {}

Write-Host ''
Write-Host 'Ярлык «Джарвис» создан на рабочем столе, в меню Пуск и в этой папке.'
