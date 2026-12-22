# Criée : installation et mise à jour des prix (Windows).
#   -Installer     copie l'addon dans World of Warcraft et crée une tâche planifiée qui rafraîchit les prix
#   -Desinstaller  enlève la tâche, l'addon et ses fichiers
#   (sans option)  télécharge les prix s'ils ont changé : c'est ce que lance la tâche toutes les 10 minutes
# Ne télécharge que des prix, depuis le site de Criée, et n'écrit que dans les dossiers Criee* des AddOns.
param([switch]$Installer, [switch]$Desinstaller, [string]$AddOns, [string]$Site = 'https://yomsman33.github.io/criee/addon')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Tache = 'Criee - prix WoW Forever'
$Emplacements = 20
$Base = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { $HOME }
$Dossier = Join-Path $Base 'Criee'
$Reglages = Join-Path $Dossier 'reglages.json'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

function Trouver-AddOns {
    $racines = @()
    foreach ($cle in 'HKLM:\SOFTWARE\WOW6432Node\Blizzard Entertainment\World of Warcraft', 'HKLM:\SOFTWARE\Blizzard Entertainment\World of Warcraft') {
        try { $racines += (Get-ItemProperty $cle -ErrorAction Stop).InstallPath } catch { }
    }
    foreach ($d in (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue)) {
        foreach ($r in 'Program Files (x86)\World of Warcraft', 'Program Files\World of Warcraft', 'World of Warcraft', 'Games\World of Warcraft', 'Jeux\World of Warcraft', 'Battle.net\World of Warcraft') {
            $racines += (Join-Path $d.Root $r)
        }
    }
    foreach ($r in ($racines | Where-Object { $_ } | Select-Object -Unique)) {
        # le registre peut pointer sur World of Warcraft ou directement sur une version (_retail_…)
        foreach ($c in $r, (Split-Path $r.TrimEnd('\', '/') -Parent)) {
            if ($c -and (Test-Path (Join-Path $c '_forever_'))) { return (Join-Path $c '_forever_\Interface\AddOns') }
        }
    }
}

function Ecrire([string]$chemin, [byte[]]$octets) {
    # fichier temporaire puis remplacement : le jeu ne peut pas lire un fichier à moitié écrit
    $tmp = "$chemin.tmp"
    [IO.File]::WriteAllBytes($tmp, $octets)
    Move-Item -LiteralPath $tmp -Destination $chemin -Force
}

function Empreinte([byte[]]$octets) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($octets)) -replace '-', '').ToLower() } finally { $sha.Dispose() }
}

function Telecharger([string]$nom, [string]$attendu) {
    $tmp = Join-Path $Dossier "$nom.tele"
    Invoke-WebRequest -UseBasicParsing -Uri "$Site/$nom`?v=$($attendu.Substring(0, 12))" -OutFile $tmp -TimeoutSec 60
    $octets = [IO.File]::ReadAllBytes($tmp)
    Remove-Item -LiteralPath $tmp -Force
    if ((Empreinte $octets) -ne $attendu) { throw "$nom : téléchargement incomplet, on réessaiera." }
    return , $octets
}

function Mettre-A-Jour([string]$cible, [switch]$Tout) {
    $r = Invoke-WebRequest -UseBasicParsing -Uri "$Site/version.txt?t=$([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())" -TimeoutSec 30
    $texte = if ($r.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($r.Content) } else { [string]$r.Content }
    $v = $texte.Trim() -split '\s+'
    if ($v.Count -lt 3 -or $v[0] -notmatch '^[0-9a-f]{64}$' -or $v[1] -notmatch '^[0-9a-f]{64}$') { throw 'Réponse inattendue du site.' }
    $etat = Join-Path $Dossier 'version.txt'
    $avant = if ((Test-Path $etat) -and -not $Tout) { (Get-Content $etat -Raw).Trim() -split '\s+' } else { @('', '') }
    if ($avant[0] -eq $v[0] -and $avant[1] -eq $v[1]) { return $false }
    if ($avant[1] -ne $v[1]) { Ecrire (Join-Path $cible 'Criee\Static.lua') (Telecharger 'static.lua' $v[1]) }
    if ($avant[0] -ne $v[0]) {
        $prix = Telecharger 'data.lua' $v[0]
        Ecrire (Join-Path $cible 'Criee\Data.lua') $prix
        for ($i = 1; $i -le $Emplacements; $i++) {
            $d = Join-Path $cible ('Criee_MAJ{0:00}' -f $i)
            if (Test-Path $d) { Ecrire (Join-Path $d 'Data.lua') $prix }
        }
    }
    [IO.File]::WriteAllText($etat, ($v[0..2] -join ' '))
    return $true
}

function Enlever-Addon([string]$cible) {
    # un vrai dossier AddOns de Forever, sinon on ne supprime rien
    if ($cible -notmatch '[\\/]_forever_[\\/]Interface[\\/]AddOns$') { throw "Dossier des AddOns inattendu : $cible" }
    foreach ($n in @('Criee') + (1..$Emplacements | ForEach-Object { 'Criee_MAJ{0:00}' -f $_ })) {
        $d = Join-Path $cible $n
        if (Test-Path $d) { Remove-Item -LiteralPath $d -Recurse -Force }
    }
}

if ($Installer) {
    try {
        Write-Host 'Installation de Criée' -ForegroundColor Yellow
        if (-not $AddOns) { $AddOns = Trouver-AddOns }
        while (-not $AddOns) {
            Write-Host "Je ne trouve pas World of Warcraft: Forever. Colle ici le chemin du dossier « _forever_ » (Battle.net > roue crantée > Afficher dans l'explorateur) :"
            $rep = (Read-Host).Trim().Trim('"')
            if (-not $rep) { throw 'Installation annulée.' }
            if (Test-Path (Join-Path $rep '_forever_')) { $rep = Join-Path $rep '_forever_' }
            if ((Split-Path $rep -Leaf) -eq '_forever_' -and (Test-Path $rep)) { $AddOns = Join-Path $rep 'Interface\AddOns' }
        }
        $source = Split-Path $PSScriptRoot -Parent
        if (-not (Test-Path (Join-Path $source 'Criee\Criee.toc'))) { throw "Extrais d'abord tout le zip dans un dossier, puis relance l'installeur depuis ce dossier." }
        New-Item -ItemType Directory -Force -Path $AddOns, $Dossier | Out-Null
        Enlever-Addon $AddOns
        Copy-Item -LiteralPath (Join-Path $source 'Criee') -Destination $AddOns -Recurse -Force
        $toc = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'emplacement.toc'))
        for ($i = 1; $i -le $Emplacements; $i++) {
            $n = '{0:00}' -f $i
            $d = Join-Path $AddOns "Criee_MAJ$n"
            New-Item -ItemType Directory -Force -Path $d | Out-Null
            [IO.File]::WriteAllText((Join-Path $d "Criee_MAJ$n.toc"), $toc.Replace('{N}', $n))
            [IO.File]::Copy((Join-Path $AddOns 'Criee\Data.lua'), (Join-Path $d 'Data.lua'), $true)
        }
        Write-Host "  Addon copié dans $AddOns"
        Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $Dossier 'criee.ps1') -Force
        [IO.File]::WriteAllText($Reglages, (@{ AddOns = $AddOns; Site = $Site } | ConvertTo-Json))
        try { [void](Mettre-A-Jour $AddOns -Tout); Write-Host '  Derniers prix téléchargés' }
        catch { Write-Host "  Prix du zip utilisés pour l'instant ($($_.Exception.Message))" -ForegroundColor DarkYellow }

        # conhost --headless : aucune fenêtre qui clignote pendant le jeu
        $arg = '--headless powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + (Join-Path $Dossier 'criee.ps1') + '"'
        $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\conhost.exe') -Argument $arg
        $quand = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 10)
        $opt = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $Tache -Action $action -Trigger $quand -Settings $opt -Description "Télécharge les prix de l'HV pour l'addon Criée. Pour l'enlever : Desinstaller Criee.cmd" -Force | Out-Null
        Write-Host '  Mise à jour automatique toutes les 10 minutes activée'
        Write-Host ''
        if (Get-Process -Name 'Wow*' -ErrorAction SilentlyContinue) { Write-Host "C'est installé. Le jeu est ouvert : ferme-le complètement et relance-le." -ForegroundColor Yellow }
        else { Write-Host "C'est installé. Lance le jeu, puis tape /criee." -ForegroundColor Green }
    }
    catch { Write-Host "Échec : $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
    exit 0
}

if ($Desinstaller) {
    try { Unregister-ScheduledTask -TaskName $Tache -Confirm:$false -ErrorAction Stop } catch { }
    if (Test-Path $Reglages) { Enlever-Addon ((Get-Content $Reglages -Raw | ConvertFrom-Json).AddOns) }
    foreach ($f in 'criee.ps1', 'reglages.json', 'version.txt', 'erreur.txt') {
        $p = Join-Path $Dossier $f
        if (Test-Path $p) { Remove-Item -LiteralPath $p -Force }
    }
    Write-Host 'Criée est désinstallé : addon, tâche planifiée et fichiers enlevés.' -ForegroundColor Green
    exit 0
}

# Mise à jour silencieuse (tâche planifiée)
$journal = Join-Path $Dossier 'erreur.txt'
try {
    $r = Get-Content $Reglages -Raw | ConvertFrom-Json
    $Site = $r.Site
    if (-not (Test-Path (Join-Path $r.AddOns 'Criee'))) { exit 0 }      # addon enlevé à la main : rien à faire
    [void](Mettre-A-Jour $r.AddOns)
    if (Test-Path $journal) { Remove-Item -LiteralPath $journal -Force }
}
catch { [IO.File]::WriteAllText($journal, "$(Get-Date -Format s) $($_.Exception.Message)") }
