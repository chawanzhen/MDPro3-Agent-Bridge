param(
    [Parameter(Position=0)][ValidateSet('state','probe','act','solo','step','wait','speed','plan')][string]$Operation = 'state',
    [string]$Ticket,
    [int]$Index = -1,
    [string]$Deck,
    [string]$PlanFile,
    [switch]$NormalBot,
    [switch]$ConfirmCard,
    [ValidateRange(1,16)][int]$Speed = 1
)
$ErrorActionPreference = 'Stop'
$settings = Join-Path $PSScriptRoot '../headless/local-settings.json'
$root = if (![string]::IsNullOrWhiteSpace($env:MDPRO3_GAME_DIR)) {
    $env:MDPRO3_GAME_DIR.Trim()
} elseif (Test-Path -LiteralPath $settings -PathType Leaf) {
    (Get-Content -LiteralPath $settings -Raw -Encoding UTF8 | ConvertFrom-Json).game
} else {
    Join-Path $PSScriptRoot '../MDPro3-1.4.9.2-Test'
}
$gameDir = (Resolve-Path -LiteralPath $root).Path
$gameExe = Join-Path $gameDir 'MDPro3.exe'
$instances = @(Get-Process -Name MDPro3 -ErrorAction SilentlyContinue | Where-Object Path -eq $gameExe)
if ($instances.Count -ne 1) { throw "Expected one running instance of $gameExe. Found $($instances.Count)." }
$folder = Join-Path $gameDir "BepInEx/PlayerBridge/$($instances[0].Id)"
if (!(Test-Path -LiteralPath $folder -PathType Container)) { throw 'The player bridge has not finished loading.' }
if ($Operation -in 'act','step' -and (!$Ticket -or $Index -lt 0)) { throw "$Operation requires -Ticket and -Index." }
if ($ConfirmCard -and $Operation -ne 'step') { throw '-ConfirmCard requires step.' }
if ($Operation -in 'step','wait','speed','plan') {
    $options = @($instances[0].Id, $Operation)
    if ($Operation -eq 'step') { $options += @($Ticket, $Index) }
    if ($Operation -eq 'speed') { $options += $Speed }
    if ($Operation -eq 'plan') {
        if (!$PlanFile) { throw 'plan requires -PlanFile.' }
        $options += (Resolve-Path -LiteralPath $PlanFile).Path
    }
    if ($ConfirmCard) { $options += 'confirm' }
    & node (Join-Path $PSScriptRoot 'player-client.mjs') @options
    if ($LASTEXITCODE -ne 0) { throw 'Player request failed.' }
    return
}
if ($Operation -eq 'solo' -and !$Deck) { throw 'solo requires -Deck (deck filename without .ydk).' }
if ($Operation -in 'probe','act','solo') {
    $snapshot = & $PSCommandPath state | ConvertFrom-Json
    $version = $snapshot.bridgeVersion
    if ($snapshot.PSObject.Properties['bridgeVersion'] -and
        (($version -isnot [int] -and $version -isnot [long]) -or $version -notin 1,2,3)) {
        throw 'Unsupported PlayerBridge bridgeVersion. Check the client and plugin before acting.'
    }
    if ($snapshot.ticket -isnot [string] -or $snapshot.ticket -cnotmatch '^[0-9a-f]{32}-([0-9]+)$' -or $snapshot.playing -isnot [bool] -or
        $snapshot.scene -isnot [string] -or $snapshot.actions -isnot [array] -or $snapshot.cards -isnot [array] -or
        @($snapshot.actions | Where-Object { $_ -isnot [string] }).Count) {
        throw 'Incompatible PlayerBridge state or ticket. No action submitted.'
    }
    if ($version -eq 3 -and (($snapshot.revision -isnot [int] -and $snapshot.revision -isnot [long]) -or
        $snapshot.revision -ne [long]$Matches[1] -or $snapshot.chainKnown -isnot [bool] -or
        $snapshot.chain -isnot [array] -or $snapshot.events -isnot [array] -or $snapshot.priority.mine -isnot [bool] -or
        ($snapshot.eventSeq -isnot [int] -and $snapshot.eventSeq -isnot [long]))) {
        throw 'Incomplete PlayerBridge v3 state. Check revision, chain, events and priority.'
    }
    if ($Operation -eq 'probe') {
        [ordered]@{ bridgeVersion = $version; scene = $snapshot.scene; playing = $snapshot.playing
            protocol = if ($version -eq 3) { 'v3' } else { 'legacy-single' }
            plans = ($version -eq 3) } | ConvertTo-Json
        return
    }
    if ($Operation -eq 'act' -and ($snapshot.ticket -cne $Ticket -or $Index -ge $snapshot.actions.Count)) {
        throw 'Decision changed. Read state again.'
    }
}
$deadline = [DateTimeOffset]::UtcNow.AddSeconds(10)
$argsJson = @{ op = $Operation; ticket = $Ticket; index = $Index; deck = $Deck; normalBot = [bool]$NormalBot; expires = $deadline.ToUnixTimeMilliseconds() } | ConvertTo-Json -Compress
$prefix = Join-Path $folder ([guid]::NewGuid().ToString('N'))
[IO.File]::WriteAllText("$prefix.tmp", $argsJson)
[IO.File]::Move("$prefix.tmp", "$prefix.request")
while (!(Test-Path -LiteralPath "$prefix.response")) {
    if ([DateTimeOffset]::UtcNow -gt $deadline) { throw 'Timed out. Read state before retrying.' }
    Start-Sleep -Milliseconds 80
}
$reply = [IO.File]::ReadAllText("$prefix.response")
[IO.File]::Delete("$prefix.response")
$parsed = $reply | ConvertFrom-Json
if ($parsed.error) { throw $parsed.error }
$parsed | ConvertTo-Json -Depth 8
