$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:GIT_TERMINAL_PROMPT = "0"
$env:GCM_INTERACTIVE = "Never"

function Invoke-WebsiteGit {
    $result = & git @args
    if ($LASTEXITCODE) { throw "git $args failed" }
    return $result
}

$latest = Get-Content -Raw models/open_forecast/latest.json | ConvertFrom-Json
$run = Get-Content -Raw "data/predictions/open_10d/$($latest.run_id)/metadata.json" | ConvertFrom-Json
$js = Get-Content -Raw -Encoding UTF8 web/data.js
if ($js -notmatch '(?s)^const market = (.+);\s*$') { throw "Invalid web/data.js" }
$market = $Matches[1] | ConvertFrom-Json
if ($run.status -ne "completed" -or $run.as_of_date -ne $market.prices[-1][0] -or
    $run.selected_model -ne $market.model -or $market.forecast.Count -ne 10) {
    throw "Website does not match latest completed forecast"
}

if ((Invoke-WebsiteGit branch --show-current) -ne "main") { throw "Expected main" }
Invoke-WebsiteGit fetch origin main
# Never include unrelated local commits in a scheduled push.
$pending = @(Invoke-WebsiteGit log --format=%s FETCH_HEAD..HEAD)
if ($pending.Count -gt 0) {
    $paths = @(Invoke-WebsiteGit diff --name-only FETCH_HEAD HEAD)
    if ($pending.Count -ne 1 -or $pending[0] -notmatch '^Gold forecast \d{6}$' -or
        $paths.Count -ne 1 -or $paths[0] -ne "web/data.js") { throw "Review local commits" }
    Invoke-WebsiteGit push origin main
} elseif ((Invoke-WebsiteGit rev-parse HEAD) -ne (Invoke-WebsiteGit rev-parse FETCH_HEAD)) {
    throw "Sync main with origin before publishing"
}
if (Invoke-WebsiteGit diff --name-only HEAD -- web/data.js) {
    Invoke-WebsiteGit commit --only -m "Gold forecast $(Get-Date -Format yyMMdd)" -- web/data.js
    Invoke-WebsiteGit push origin main
}
