# Lanceur de SQL Agent pour Windows : vérifie Docker, choisit l'option A ou B,
# lance les services, génère le trafic de démo, précharge le modèle et ouvre l'interface.
#
#   Double-clic sur lancer.bat                        (ou : powershell -File lancer.ps1)
#   lancer.bat -SansPrechauffage                      (ne pas précharger le modèle)
#   lancer.bat -Arreter                               (arrêter les services)

param(
    [switch]$Arreter,
    [switch]$SansPrechauffage
)

Set-Location -Path $PSScriptRoot
$ProgressPreference = "SilentlyContinue"   # barres de progression d'Invoke-WebRequest : plus lent sous PS 5.1

function Write-Etape([string]$Texte) { Write-Host ""; Write-Host "==> $Texte" -ForegroundColor Cyan }
function Write-Ok([string]$Texte) { Write-Host "    OK : $Texte" -ForegroundColor Green }
function Write-Info([string]$Texte) { Write-Host "    $Texte" }
function Stop-Lanceur([string]$Texte) {
    Write-Host ""
    Write-Host "ERREUR : $Texte" -ForegroundColor Red
    exit 1
}

# Lit une valeur dans .env (s'il existe), sinon renvoie la valeur par défaut.
function Get-ValeurEnv([string]$Nom, [string]$Defaut) {
    if (Test-Path ".env") {
        foreach ($ligne in Get-Content ".env" -Encoding UTF8) {
            $l = $ligne.Trim().TrimStart([char]0xFEFF)
            if ($l -match "^$Nom=(.+)$") { return $Matches[1].Trim() }
        }
    }
    return $Defaut
}

function Test-Url([string]$Url) {
    try { Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3 | Out-Null; return $true }
    catch { return $false }
}

$ApiPort = Get-ValeurEnv "API_PORT" "8000"
$UiPort = Get-ValeurEnv "UI_PORT" "8501"
$Modele = Get-ValeurEnv "OLLAMA_MODEL" "qwen2.5-coder:3b"
$Api = "http://localhost:$ApiPort"

# --- 1. Docker est-il installé et lancé ? ---
Write-Etape "Vérification de Docker"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Stop-Lanceur ("Docker n'est pas installé (ou PowerShell a été ouvert avant son installation).`n" +
        "  1. Installer Docker Desktop : https://www.docker.com/products/docker-desktop/`n" +
        "     (garder « Use WSL 2 » coché, redémarrer le PC si demandé)`n" +
        "  2. Ouvrir Docker Desktop et attendre « Engine running »`n" +
        "  3. Relancer ce script.")
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    $desktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if (-not (Test-Path $desktop)) {
        Stop-Lanceur "Docker est installé mais ne répond pas. Ouvrir Docker Desktop, attendre « Engine running », puis relancer."
    }
    Write-Info "Docker Desktop n'est pas lancé : démarrage (jusqu'à 2 minutes)..."
    Start-Process -FilePath $desktop
    $limite = (Get-Date).AddSeconds(120)
    do {
        Start-Sleep -Seconds 5
        docker info *> $null
    } while ($LASTEXITCODE -ne 0 -and (Get-Date) -lt $limite)
    if ($LASTEXITCODE -ne 0) {
        Stop-Lanceur "Docker Desktop n'a pas démarré à temps. Attendre « Engine running » dans Docker Desktop, puis relancer."
    }
}
Write-Ok "Docker répond."

# --- Arrêt demandé ---
if ($Arreter) {
    Write-Etape "Arrêt des services"
    docker compose --profile ollama down
    if ($LASTEXITCODE -ne 0) { Stop-Lanceur "L'arrêt a échoué (voir les messages ci-dessus)." }
    Write-Ok "Services arrêtés. Les données (base, modèle, journal) sont conservées."
    exit 0
}

# --- 2. Option A ou B : Ollama est-il installé sur le PC ? ---
Write-Etape "Recherche d'Ollama sur le PC"
$ollamaExe = $null
$cmd = Get-Command ollama -ErrorAction SilentlyContinue
if ($cmd) { $ollamaExe = $cmd.Source }
elseif (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe") { $ollamaExe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }

if ($ollamaExe) {
    Write-Ok "Ollama trouvé : option B (le LLM tourne sur le PC, plus léger)."
    if (-not (Test-Url "http://localhost:11434/api/version")) {
        Write-Info "Ollama n'est pas lancé : démarrage..."
        Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden
        $limite = (Get-Date).AddSeconds(30)
        while (-not (Test-Url "http://localhost:11434/api/version") -and (Get-Date) -lt $limite) { Start-Sleep -Seconds 2 }
        if (-not (Test-Url "http://localhost:11434/api/version")) {
            Stop-Lanceur "Ollama ne démarre pas. Lancer l'application Ollama depuis le menu Démarrer, puis relancer."
        }
    }
    $liste = & $ollamaExe list 2>$null | Out-String
    if ($liste -notmatch [regex]::Escape($Modele)) {
        Write-Info "Téléchargement du modèle $Modele (environ 2 Go, une seule fois)..."
        & $ollamaExe pull $Modele
        if ($LASTEXITCODE -ne 0) { Stop-Lanceur "Le téléchargement du modèle a échoué (connexion ?)." }
    }
    Write-Ok "Modèle $Modele disponible."
    $env:OLLAMA_URL = "http://host.docker.internal:11434"   # pour cette fenêtre seulement, .env n'est pas modifié
    $profil = @()
}
else {
    Write-Ok "Ollama absent du PC : option A (le LLM tourne dans Docker, ~6 Go de RAM conseillés)."
    $env:OLLAMA_URL = "http://ollama:11434"
    $profil = @("--profile", "ollama")
}

# --- 3. Lancement des services ---
Write-Etape "Lancement des services (le premier lancement peut prendre 5 à 15 minutes)"
docker compose @profil up -d --build
if ($LASTEXITCODE -ne 0) { Stop-Lanceur "docker compose a échoué (voir les messages ci-dessus). Un port est peut-être déjà pris (5433, 8000, 8501)." }

Write-Info "Attente de l'API..."
$limite = (Get-Date).AddSeconds(180)
$etat = $null
while ((Get-Date) -lt $limite) {
    try { $etat = Invoke-RestMethod -Uri "$Api/status" -TimeoutSec 5; break } catch { Start-Sleep -Seconds 3 }
}
if (-not $etat) { Stop-Lanceur "L'API ne répond pas sur $Api. Voir : docker compose logs api" }
Write-Ok "API prête, mode : $($etat.mode)"
Write-Info "Base : $($etat.database.detail)"
Write-Info "LLM  : $($etat.llm.detail)"

# --- 4. Trafic de démo (seulement si le top des requêtes est presque vide) ---
Write-Etape "Trafic de démo"
$top = @()
try { $top = @(Invoke-RestMethod -Uri "$Api/slow-queries?limit=15" -TimeoutSec 10) } catch { }
if ($top.Count -lt 5) {
    Write-Info "Presque aucune requête enregistrée ($($top.Count)) : génération du trafic de démo..."
    docker compose run --rm workload
    if ($LASTEXITCODE -ne 0) { Write-Host "    Attention : le trafic de démo a échoué (le top sera vide)." -ForegroundColor Yellow }
    else { Write-Ok "Trafic généré." }
}
else {
    Write-Ok "$($top.Count) requêtes déjà enregistrées, rien à faire."
}

# --- 5. Préchargement du modèle (le premier appel au LLM prend environ 1 minute) ---
if (-not $SansPrechauffage -and $etat.llm.ok) {
    Write-Etape "Préchargement du modèle (environ 1 minute, pour une démo fluide)"
    $corps = @{ sql = "SELECT * FROM orders WHERE customer_id = 42" } | ConvertTo-Json
    try {
        $r = Invoke-RestMethod -Uri "$Api/explain" -Method Post -ContentType "application/json; charset=utf-8" `
            -Body ([System.Text.Encoding]::UTF8.GetBytes($corps)) -TimeoutSec 300
        Write-Ok "Modèle chargé (source de l'analyse : $($r.source))."
    }
    catch {
        Write-Host "    Attention : le préchargement a échoué ($($_.Exception.Message)). L'interface marche quand même." -ForegroundColor Yellow
    }
}
elseif (-not $etat.llm.ok) {
    Write-Host "    Attention : LLM injoignable, l'agent fonctionne en mode dégradé (règles + HypoPG)." -ForegroundColor Yellow
}

# --- 6. Interface ---
Write-Etape "Ouverture de l'interface"
Start-Process "http://localhost:$UiPort"
Write-Ok "Interface : http://localhost:$UiPort"
Write-Info "API (documentation) : $Api/docs"
Write-Info "Pour arrêter : lancer.bat -Arreter"
