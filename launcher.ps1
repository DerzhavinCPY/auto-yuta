param([switch]$NoBrowser, [switch]$CheckOnly, [switch]$Stop)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (Test-Path -LiteralPath (Join-Path $root 'distribution/runtime.json')) {$root=Join-Path $root 'distribution'}
$runtime = Join-Path $root 'runtime'
$manifest = Get-Content (Join-Path $root 'runtime.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$wsl = Join-Path $env:SystemRoot 'System32\wsl.exe'
if (!(Test-Path -LiteralPath $wsl)) { throw 'Для запуска требуется WSL 2. В PowerShell администратора выполните wsl --install --no-distribution, затем перезагрузите компьютер.' }
$identity = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToLowerInvariant()))
$name = 'AutoYuta-' + ([BitConverter]::ToString($identity).Replace('-','').Substring(0,12))
$previousEncoding = [Console]::OutputEncoding
[Console]::OutputEncoding = [Text.Encoding]::Unicode
try { $names = (& $wsl --list --quiet 2>$null) -replace "`0",'' } finally { [Console]::OutputEncoding=$previousEncoding }
if ($LASTEXITCODE -ne 0) { throw 'WSL недоступен. Включите WSL 2 командой wsl --install --no-distribution из PowerShell администратора и перезагрузите компьютер.' }
$exists = @($names | ForEach-Object {$_.Trim()}) -contains $name
if ($Stop) {
    if ($exists) { & $wsl --distribution $name --user root --exec /usr/bin/python3 /opt/auto-yuta/runtime.py stop; if ($LASTEXITCODE -ne 0) {throw 'Не удалось остановить процессы комплекта'} }
    exit 0
}
$archive = Join-Path $runtime 'rootfs.tar.gz'
if (!(Test-Path -LiteralPath $archive)) {
    if ($CheckOnly) {throw 'В комплекте отсутствует runtime/rootfs.tar.gz'}
    if (!$manifest.download_url -and !$manifest.parts) {throw 'В комплекте отсутствует образ Linux и адрес его загрузки'}
    New-Item -ItemType Directory -Force -Path $runtime | Out-Null
    $partial = $archive + '.part'
    Write-Host 'Загрузка среды Auto-YUTA. При следующих запусках загрузка не потребуется.'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    if ($manifest.parts) {
        $combined=[IO.File]::Open($partial,'Create','Write','None')
        try {
            foreach ($part in $manifest.parts) {
                $partFile=Join-Path $runtime $part.name
                if (!(Test-Path -LiteralPath $partFile) -or (Get-Item -LiteralPath $partFile).Length -ne $part.bytes -or (Get-FileHash -LiteralPath $partFile -Algorithm SHA256).Hash.ToLowerInvariant() -ne $part.sha256) {
                    Invoke-WebRequest -UseBasicParsing -Uri $part.url -OutFile $partFile
                }
                if ((Get-Item -LiteralPath $partFile).Length -ne $part.bytes -or (Get-FileHash -LiteralPath $partFile -Algorithm SHA256).Hash.ToLowerInvariant() -ne $part.sha256) {throw 'Контрольная сумма части среды не совпала'}
                $inputPart=[IO.File]::OpenRead($partFile)
                try {$inputPart.CopyTo($combined)} finally {$inputPart.Dispose()}
            }
        } finally {$combined.Dispose()}
    } else {Invoke-WebRequest -UseBasicParsing -Uri $manifest.download_url -OutFile $partial}
    if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.sha256) {throw 'Контрольная сумма загруженного образа не совпала'}
    Move-Item -LiteralPath $partial -Destination $archive
}
if ((Get-Item -LiteralPath $archive).Length -ne $manifest.bytes -or (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.sha256) {throw 'Образ среды повреждён. Скачайте полный комплект повторно.'}
if ($CheckOnly) {Write-Host 'Файлы комплекта и SHA-256 проверены.';exit 0}
if (!$exists) {
    New-Item -ItemType Directory -Force -Path (Join-Path $runtime 'wsl') | Out-Null
    Write-Host 'Подготовка Linux-среды при первом запуске.'
    & $wsl --import $name (Join-Path $runtime 'wsl') $archive --version 2
    if ($LASTEXITCODE -ne 0) {throw 'Не удалось импортировать среду WSL 2. Проверьте поддержку виртуализации и свободное место на диске.'}
}
$linuxRuntime=Join-Path $root 'runtime.py'
if (!(Test-Path -LiteralPath $linuxRuntime)) {$linuxRuntime=Join-Path $root 'site/operations/portable/runtime.py'}
if (!(Test-Path -LiteralPath $linuxRuntime)) {$linuxRuntime=Join-Path $root 'source/site/operations/portable/runtime.py'}
if (!(Test-Path -LiteralPath $linuxRuntime)) {throw 'В комплекте отсутствует исходник управления Linux-средой'}
$savedOutputEncoding=$OutputEncoding
try {
    $OutputEncoding=[Text.UTF8Encoding]::new($false)
    [Convert]::ToBase64String([IO.File]::ReadAllBytes($linuxRuntime)) | & $wsl --distribution $name --user root --exec /usr/bin/python3 -c "import base64,sys,os;from pathlib import Path;p=Path('/opt/auto-yuta/runtime.py');p.write_bytes(base64.b64decode(sys.stdin.read()));os.chmod(p,0o644)"
    if ($LASTEXITCODE -ne 0) {throw 'Не удалось подготовить управление Linux-средой'}
} finally {$OutputEncoding=$savedOutputEncoding}
$privateRecords=Join-Path $root 'private-records.json'
if (Test-Path -LiteralPath $privateRecords) {
    $savedOutputEncoding=$OutputEncoding
    try {
        $OutputEncoding=[Text.UTF8Encoding]::new($false)
        [Convert]::ToBase64String([IO.File]::ReadAllBytes($privateRecords)) | & $wsl --distribution $name --user root --exec /usr/bin/python3 -c "import base64,sys,os;from pathlib import Path;p=Path('/opt/auto-yuta/private-records.json');p.write_bytes(base64.b64decode(sys.stdin.read()));os.chmod(p,0o640);os.chown(p,0,1000)"
        if ($LASTEXITCODE -ne 0) {throw 'Не удалось подготовить частную копию данных'}
    } finally {$OutputEncoding=$savedOutputEncoding}
}
$lockPath=Join-Path $runtime 'launcher.lock'
try {$lock=[IO.File]::Open($lockPath,'OpenOrCreate','ReadWrite','None')} catch {throw 'Этот комплект уже запускается в другом окне'}
try {
    & $wsl --distribution $name --user root --exec /usr/bin/python3 /opt/auto-yuta/runtime.py start
    if ($LASTEXITCODE -ne 0) {throw 'Запуск Auto-YUTA завершился ошибкой. Журнал находится внутри среды в /var/log/auto-yuta.'}
    $accessRaw = & $wsl --distribution $name --user root --exec /bin/cat /opt/auto-yuta/access.json
    if ($LASTEXITCODE -ne 0) {throw 'Не удалось прочитать адрес готового сайта'}
    $access = ($accessRaw -join "`n") | ConvertFrom-Json
    $ready=$false
    for ($attempt=0;$attempt -lt 90;$attempt++) {
        try {$ping=Invoke-RestMethod -Uri ($access.url+'/api/method/ping') -TimeoutSec 3; if ($ping.message -eq 'pong') {$ready=$true;break}} catch {}
        Start-Sleep -Seconds 2
    }
    if (!$ready) {throw 'Сайт запущен в WSL, но недоступен из Windows. Проверьте перенаправление localhost в настройках WSL.'}
    Write-Host ('Сайт  '+$access.url)
    Write-Host ('Админка  '+$access.url+'/login')
    Write-Host ('Логин  Administrator')
    Write-Host ('Пароль  '+$access.password)
    Write-Host 'Пароль относится только к этому автономному комплекту.'
    if (!$NoBrowser) {Start-Process ($access.url)}
} finally {if ($lock) {$lock.Dispose()}}
