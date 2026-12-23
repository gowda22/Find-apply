$ErrorActionPreference='Stop'
$patch=Join-Path $PSScriptRoot 'patch'
$download=Join-Path $env:USERPROFILE 'Downloads'
$candidates=@(
    (Join-Path $download 'Fresher_IT_Job_Agent_Windows\Fresher_IT_Job_Agent'),
    (Join-Path $download 'Fresher_IT_Job_Agent_Windows'),
    (Join-Path $download 'Fresher_IT_Job_Agent'),
    (Join-Path $download 'Fresher_IT_Job_Agent\Fresher_IT_Job_Agent'),
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Fresher_IT_Job_Agent')
)
$target=$null
foreach($item in $candidates){
    if((Test-Path (Join-Path $item 'dashboard.py')) -and
        (Test-Path (Join-Path $item 'run_daily.bat')) -and
        (Test-Path (Join-Path $item 'agent\cli.py'))){
        $target=$item
        break
    }
}
if(-not $target){
    Write-Host 'Please choose the ORIGINAL Fresher_IT_Job_Agent folder (the folder containing run_dashboard.bat).' -ForegroundColor Yellow
    Add-Type -AssemblyName System.Windows.Forms
    $chooser=New-Object System.Windows.Forms.FolderBrowserDialog
    $chooser.Description='Select your existing Fresher_IT_Job_Agent folder'
    if($chooser.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK){throw 'No folder selected.'}
    $target=$chooser.SelectedPath
}
foreach($f in @('dashboard.py','run_daily.bat','agent\cli.py','agent\store.py','private\profile.json')){
    if(-not (Test-Path (Join-Path $target $f))){throw "This is not your original agent folder. Missing: $f"}
}
Write-Host "Existing job agent: $target" -ForegroundColor Cyan
$backup=Join-Path $target ('upgrade_backup_'+(Get-Date -Format 'yyyyMMdd_HHmmss'))
New-Item -ItemType Directory -Path $backup | Out-Null
foreach($relative in @('dashboard.py','agent\cli.py','agent\store.py','agent\apply.py')){
    $src=Join-Path $target $relative
    if(Test-Path $src){
        $out=Join-Path $backup $relative
        New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
        Copy-Item -LiteralPath $src -Destination $out -Force
    }
}
$files=@('dashboard.py','agent\cli.py','agent\store.py','agent\apply.py','fill_one_application.bat','auto_apply_one.bat')
foreach($rel in $files){
    $src=Join-Path $patch $rel
    $dest=Join-Path $target $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
    Copy-Item -LiteralPath $src -Destination $dest -Force
}
Write-Host 'Source code updated. Your private data and Task Scheduler entry were NOT changed.' -ForegroundColor Green
$python=Join-Path $target '.venv\Scripts\python.exe'
if(Test-Path $python){
    & $python -m py_compile (Join-Path $target 'dashboard.py') (Join-Path $target 'agent\cli.py') (Join-Path $target 'agent\store.py') (Join-Path $target 'agent\apply.py')
    if($LASTEXITCODE -ne 0){throw 'A Python compilation check failed. Restore files from the backup folder.'}
    Write-Host 'Python syntax check: PASSED' -ForegroundColor Green
} else {
    Write-Host 'The Python environment was not found. Run setup_windows.bat if required.' -ForegroundColor Yellow
}
Write-Host "Backup of previous source files: $backup"
