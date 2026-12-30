# SPDX-License-Identifier: AGPL-3.0-or-later
<#
.SYNOPSIS
  kisk-scan — scanner Windows de kisk (PowerShell 5.1 ou 7). Lecture seule : rien n'est écrit sur les disques.

.DESCRIPTION
  Détecte les disques USB et cartes SD/MMC branchés (Get-Disk, BusType USB/SD/MMC), parcourt le contenu de
  leurs volumes qui ont une lettre de lecteur, puis envoie le rapport au serveur kisk (ou l'écrit dans un fichier).
  Avec -Share, inventorie un partage de NAS (chemin UNC, ou lecteur réseau déjà connecté) avec les droits de la session
  Windows : utile quand le serveur kisk ne joint pas ce NAS.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -List
  powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -Server https://kisk.example.com -Token JETON
  powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -Server URL -Token JETON -DiskNumber 2
  powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -DiskNumber 2 -Out C:\temp\rapport.json.gz
  powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -Server URL -Token JETON -Send C:\temp\rapport.json.gz
  powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -Server URL -Token JETON -Share \\nas.example\photos
  powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -Server URL -Token JETON -Share Z:\
#>
[CmdletBinding()]
param(
  [string]$Server,
  [string]$Token = $env:KISK_TOKEN,
  [int[]]$DiskNumber,
  [switch]$List,
  [string]$Out,
  [string]$Send,
  [string[]]$Share,
  [string]$Nas,
  [string]$NasName,
  [string[]]$Exclude = @('@Recycle', '#recycle', '$RECYCLE.BIN', 'System Volume Information', '@eaDir', '.snapshot',
    '.snapshots', '~snapshot', '.zfs', '@Recently-Snapshot', 'lost+found')
)
$ErrorActionPreference = 'Stop'
$Version = '1.1.0'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression

function Write-Info($m) { [Console]::Error.WriteLine($m) }

function Format-Taille([double]$n) {
  foreach ($u in 'o','Ko','Mo','Go','To') { if ($n -lt 1000 -or $u -eq 'To') { return ('{0:N1} {1}' -f $n, $u) }; $n /= 1000 }
}

function ConvertTo-JsonString([string]$s) {
  $sb = New-Object System.Text.StringBuilder ($s.Length + 2)
  [void]$sb.Append('"')
  foreach ($c in $s.ToCharArray()) {
    switch ([int]$c) {
      34 { [void]$sb.Append('\"') } 92 { [void]$sb.Append('\\') }
      8 { [void]$sb.Append('\b') } 12 { [void]$sb.Append('\f') } 10 { [void]$sb.Append('\n') }
      13 { [void]$sb.Append('\r') } 9 { [void]$sb.Append('\t') }
      default { if ([int]$c -lt 32) { [void]$sb.AppendFormat('\u{0:x4}', [int]$c) } else { [void]$sb.Append($c) } }
    }
  }
  [void]$sb.Append('"')
  $sb.ToString()
}

function Get-Epoch([datetime]$d) { [long]([DateTimeOffset]$d.ToUniversalTime()).ToUnixTimeSeconds() }

function Get-UsbDisks {
  Get-Disk | Where-Object { $_.BusType -in 'USB','SD','MMC' }
}

function Invoke-Walk([string]$root, [System.Text.StringBuilder]$sb, [string[]]$skip = @()) {
  # Parcours itératif, sans suivre les points de jonction / liens. Écrit les entrées JSON dans $sb.
  $count = 0; $errors = 0; $first = $true
  $stack = New-Object System.Collections.Stack
  $stack.Push((New-Object System.IO.DirectoryInfo $root))
  $rootLen = (New-Object System.IO.DirectoryInfo $root).FullName.TrimEnd('\').Length + 1
  while ($stack.Count -gt 0) {
    $dir = $stack.Pop()
    try { $items = $dir.GetFileSystemInfos() } catch { $errors++; continue }
    foreach ($it in $items) {
      if ($skip -contains $it.Name) { continue }
      try {
        $rel = $it.FullName.Substring($rootLen).Replace('\','/')
        $isDir = [bool]($it.Attributes -band [IO.FileAttributes]::Directory)
        $mt = Get-Epoch $it.LastWriteTime
        if ($isDir) {
          $size = 0
          if (-not ($it.Attributes -band [IO.FileAttributes]::ReparsePoint)) { $stack.Push($it) }
        } else { $size = $it.Length }
        if (-not $first) { [void]$sb.Append(',') }; $first = $false
        [void]$sb.Append('[').Append((ConvertTo-JsonString $rel)).Append(',').Append([int]$isDir).Append(',').Append($size).Append(',').Append($mt).Append(']')
        $count++
      } catch { $errors++ }
    }
  }
  @{ Count = $count; Errors = $errors }
}

function Get-Report($disk) {
  $t0 = Get-Date
  $sb = New-Object System.Text.StringBuilder
  $transport = if ($disk.BusType -eq 'USB') { 'usb' } else { 'mmc' }
  $media = $null
  try { $media = (Get-PhysicalDisk | Where-Object { $_.DeviceId -eq [string]$disk.Number }).MediaType } catch { }
  $rot = ($media -eq 'HDD')
  $removable = $false
  try { $removable = [bool]((Get-CimInstance Win32_DiskDrive | Where-Object { $_.Index -eq $disk.Number }).MediaType -match 'Removable') } catch { }
  $vendor = ''; $model = [string]$disk.FriendlyName
  if ($disk.Manufacturer) { $vendor = ([string]$disk.Manufacturer).Trim() }
  [void]$sb.Append('{"version":1,"scanner":"kisk-scan.ps1 ').Append($Version).Append('","host":').Append((ConvertTo-JsonString $env:COMPUTERNAME.ToLower()))
  [void]$sb.Append(',"scanned_at":"').Append((Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz')).Append('"')
  [void]$sb.Append(',"disk":{"device":').Append((ConvertTo-JsonString ("disk" + $disk.Number)))
  [void]$sb.Append(',"vendor":').Append((ConvertTo-JsonString $vendor)).Append(',"model":').Append((ConvertTo-JsonString $model.Trim()))
  [void]$sb.Append(',"serial":').Append((ConvertTo-JsonString ([string]$disk.SerialNumber).Trim())).Append(',"size":').Append([long]$disk.Size)
  [void]$sb.Append(',"transport":"').Append($transport).Append('","rotational":').Append($rot.ToString().ToLower()).Append(',"removable":').Append($removable.ToString().ToLower()).Append('}')
  [void]$sb.Append(',"partitions":[')
  $firstPart = $true
  foreach ($p in (Get-Partition -DiskNumber $disk.Number -ErrorAction SilentlyContinue)) {
    $vol = $null
    try { $vol = $p | Get-Volume -ErrorAction Stop } catch { }
    if (-not $vol -or -not $vol.FileSystem) { continue }
    if (-not $firstPart) { [void]$sb.Append(',') }; $firstPart = $false
    $uuid = ''
    if ($vol.UniqueId -match '\{([0-9a-fA-F-]+)\}') { $uuid = $Matches[1] }
    $used = [long]$vol.Size - [long]$vol.SizeRemaining
    [void]$sb.Append('{"number":').Append($p.PartitionNumber).Append(',"device":').Append((ConvertTo-JsonString ("disk{0}p{1}" -f $disk.Number, $p.PartitionNumber)))
    [void]$sb.Append(',"fstype":').Append((ConvertTo-JsonString ([string]$vol.FileSystem).ToLower())).Append(',"fslabel":').Append((ConvertTo-JsonString ([string]$vol.FileSystemLabel)))
    [void]$sb.Append(',"fsuuid":').Append((ConvertTo-JsonString $uuid)).Append(',"size":').Append([long]$vol.Size).Append(',"used":').Append($used)
    [void]$sb.Append(',"entries":[')
    $r = @{ Count = 0; Errors = 0 }
    if ($p.DriveLetter -and [char]$p.DriveLetter -ne [char]0) {
      $root = "$($p.DriveLetter):\"
      Write-Info "  $root ($($vol.FileSystem)) : parcours…"
      $r = Invoke-Walk $root $sb
      Write-Info ("  {0} : {1} éléments, {2} erreur(s) de lecture" -f $root, $r.Count, $r.Errors)
    } else {
      Write-Info "  partition $($p.PartitionNumber) sans lettre de lecteur : contenu non indexé"
      $r.Errors = 1
    }
    [void]$sb.Append('],"errors":').Append($r.Errors).Append('}')
  }
  [void]$sb.Append('],"duration_s":').Append([math]::Round(((Get-Date) - $t0).TotalSeconds, 1).ToString([Globalization.CultureInfo]::InvariantCulture)).Append('}')
  $sb.ToString()
}

function Resolve-Partage([string]$chemin) {
  # Chemin UNC, ou lecteur réseau (lettre) ramené à son chemin UNC -> NAS, partage (sous-dossier compris), racine à lire
  $c = $chemin.Replace('/', '\')
  if ($c -match '^([A-Za-z]):(\\.*)?$') {
    $lettre = $Matches[1]; $suite = [string]$Matches[2]
    $lecteur = Get-CimInstance Win32_LogicalDisk -Filter ("DeviceID='{0}:'" -f $lettre) -ErrorAction SilentlyContinue
    if (-not $lecteur -or -not $lecteur.ProviderName) { throw "$chemin n'est pas un lecteur réseau" }
    $c = $lecteur.ProviderName.TrimEnd('\') + $suite
  }
  if ($c -notmatch '^\\\\([^\\?.][^\\]*)\\([^\\]+)(\\.*)?$') { throw "chemin UNC attendu (\\nas\partage) : $chemin" }
  $serveur = $Matches[1]; $partage = ($Matches[2] + [string]$Matches[3]).Trim('\')
  @{ Nas = $serveur; Partage = $partage.Replace('\', '/'); Racine = "\\$serveur\$partage" }
}

function Get-ShareReport([string]$chemin) {
  $t0 = Get-Date
  $p = Resolve-Partage $chemin
  if (-not (Test-Path -LiteralPath $p.Racine -PathType Container)) { throw "partage inaccessible : $($p.Racine)" }
  $adresse = if ($Nas) { $Nas } else { $p.Nas }
  $nom = if ($NasName) { $NasName } else { $adresse }
  $size = [long]0; $used = [long]0
  try {
    # place du partage : objet FileSystem de Windows (accepte un chemin UNC, contrairement à DriveInfo)
    $d = (New-Object -ComObject Scripting.FileSystemObject).GetDrive($p.Racine)
    $size = [long]$d.TotalSize; $used = $size - [long]$d.FreeSpace
  } catch { }
  $sb = New-Object System.Text.StringBuilder
  [void]$sb.Append('{"version":1,"scanner":"kisk-scan.ps1 ').Append($Version).Append('","host":').Append((ConvertTo-JsonString ([Environment]::MachineName.ToLower())))
  [void]$sb.Append(',"scanned_at":"').Append((Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz')).Append('"')
  [void]$sb.Append(',"nas":{"adresse":').Append((ConvertTo-JsonString $adresse)).Append(',"nom":').Append((ConvertTo-JsonString $nom)).Append('}')
  [void]$sb.Append(',"partitions":[{"proto":"smb","partage":').Append((ConvertTo-JsonString $p.Partage)).Append(',"size":').Append($size).Append(',"used":').Append($used)
  [void]$sb.Append(',"entries":[')
  Write-Info "  $($p.Racine) : parcours…"
  $r = Invoke-Walk $p.Racine $sb $Exclude
  Write-Info ("  {0} : {1} éléments, {2} erreur(s) de lecture" -f $p.Racine, $r.Count, $r.Errors)
  [void]$sb.Append('],"errors":').Append($r.Errors).Append('}]')
  [void]$sb.Append(',"duration_s":').Append([math]::Round(((Get-Date) - $t0).TotalSeconds, 1).ToString([Globalization.CultureInfo]::InvariantCulture)).Append('}')
  $sb.ToString()
}

function Compress-Text([string]$s) {
  $bytes = [Text.Encoding]::UTF8.GetBytes($s)
  $ms = New-Object IO.MemoryStream
  $gz = New-Object IO.Compression.GZipStream($ms, [IO.Compression.CompressionMode]::Compress)
  $gz.Write($bytes, 0, $bytes.Length); $gz.Close()
  $ms.ToArray()
}

function Send-Report([byte[]]$data) {
  $uri = $Server.TrimEnd('/') + '/api/v1/ingest'
  # kisk redémarre pendant sa mise à jour, ou reçoit un autre rapport : même rapport renvoyé (10 fois au plus), l'inventaire
  # déjà lu n'est pas perdu
  for ($essai = 1; ; $essai++) {
    try {
      $r = Invoke-WebRequest -Uri $uri -Method Post -Body $data -ContentType 'application/json' -UseBasicParsing `
        -Headers @{ Authorization = "Bearer $Token"; 'User-Agent' = "kisk-scan/$Version" } -TimeoutSec 600
      return ($r.Content | ConvertFrom-Json)
    } catch {
      $message = "envoi refusé : $($_.Exception.Message) $($_.ErrorDetails.Message)"
      $attente = 0
      if ($_.Exception.Response) {
        $code = [int]$_.Exception.Response.StatusCode
        $h = $_.Exception.Response.Headers
        # Windows PowerShell 5.1 : WebHeaderCollection ; PowerShell 7 : HttpResponseHeaders
        $ra = if ($h -is [System.Net.WebHeaderCollection]) { $h['Retry-After'] } elseif ($h.RetryAfter) { [string]$h.RetryAfter }
        if ($code -in 429, 503 -and "$ra" -match '^\d{1,6}$') { $attente = [math]::Min([math]::Max([int]$ra, 1), 60) }
        elseif ($code -in 502, 504) { $attente = 15 }
      } else {
        # connexion refusée ou coupée ; un nom inconnu, un certificat refusé ou un délai dépassé arrêtent tout de suite
        for ($e = $_.Exception; $e; $e = $e.InnerException) {
          if ($e -is [System.Net.Sockets.SocketException] -and $e.SocketErrorCode -in 'ConnectionRefused', 'ConnectionReset', 'ConnectionAborted') { $attente = 15 }
        }
      }
      if (-not $attente -or $essai -gt 10) { throw $message }
      Write-Info "  $message ; nouvel essai dans $attente s ($essai/10)"
      Start-Sleep -Seconds $attente
    }
  }
}

if ($Send) {
  if (-not ($Server -and $Token)) { throw '-Send exige -Server et -Token' }
  Send-Report ([IO.File]::ReadAllBytes((Resolve-Path $Send))) | ConvertTo-Json -Compress
  return
}

function Out-Report([string]$json, [string]$suffixe) {
  # rapport écrit dans un fichier (-Out) ou envoyé au serveur
  if ($Out) {
    $f = if ($suffixe) { $Out -replace '(\.json(\.gz)?)?$', ("-{0}`$1" -f $suffixe) } else { $Out }
    if ($f.EndsWith('.gz')) { [IO.File]::WriteAllBytes($f, (Compress-Text $json)) } else { [IO.File]::WriteAllText($f, $json, (New-Object Text.UTF8Encoding $false)) }
    Write-Info "  rapport écrit : $f"
  } else {
    $r = Send-Report (Compress-Text $json)
    Write-Info ("  envoyé : {0} ({1}), {2} fichiers, {3} dossiers" -f $r.code, $(if ($r.created) { 'nouveau' } else { 'mis à jour' }), $r.files, $r.dirs)
    $r | ConvertTo-Json -Compress
  }
}

if ($Share) {
  if (-not $Out -and -not ($Server -and $Token)) { throw '-Server et -Token requis (ou -Out FICHIER)' }
  $i = 0
  foreach ($s in $Share) {
    $i++
    Write-Info "Partage $s"
    Out-Report (Get-ShareReport $s) $(if ($Share.Count -gt 1) { "partage$i" } else { '' })
  }
  return
}

$disks = @(Get-UsbDisks)
if ($DiskNumber) {
  $disks = @(Get-Disk | Where-Object { $DiskNumber -contains $_.Number })
  $missing = $DiskNumber | Where-Object { $disks.Number -notcontains $_ }
  if ($missing) { throw "disque introuvable : $($missing -join ', ')" }
}
if ($List -or $disks.Count -eq 0) {
  if ($disks.Count -eq 0) { Write-Info 'Aucun disque USB ni carte SD détecté.' }
  foreach ($d in $disks) {
    $vols = (Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue | ForEach-Object {
      $v = $null; try { $v = $_ | Get-Volume -ErrorAction Stop } catch { }
      if ($v) { '{0}:{1}:{2}' -f $_.DriveLetter, $v.FileSystem, $v.FileSystemLabel } }) -join ', '
    '{0,-4} {1,-4} {2,10}  {3}  série={4}  [{5}]' -f $d.Number, $d.BusType, (Format-Taille $d.Size), $d.FriendlyName, ([string]$d.SerialNumber).Trim(), $vols
  }
  return
}
if (-not $Out -and -not ($Server -and $Token)) { throw '-Server et -Token requis (ou -Out FICHIER)' }

foreach ($d in $disks) {
  Write-Info ("Scan du disque {0} — {1} ({2})" -f $d.Number, $d.FriendlyName, (Format-Taille $d.Size))
  Out-Report (Get-Report $d) $(if ($disks.Count -gt 1) { "disk$($d.Number)" } else { '' })
}
