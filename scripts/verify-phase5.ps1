# Run from the Desktop project with Docker Desktop in Linux container mode.
$ErrorActionPreference = 'Stop'
$previousFlag = $env:ANALYST_TEST_DOCKER
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $platform = docker version --format '{{.Server.Os}}'
    if ($LASTEXITCODE -ne 0 -or $platform -ne 'linux') {
        throw 'Start Docker Desktop with the Linux engine, then try again.'
    }

    docker build --tag analyst-sandbox:phase5 ./runner
    if ($LASTEXITCODE -ne 0) { throw 'The Phase 5 image build failed.' }

    # Compare IDs so existing jobs do not affect the cleanup check.
    function Get-AnalystContainerIds {
        docker ps --all --quiet --filter 'name=analyst-'
        if ($LASTEXITCODE -ne 0) { throw 'Cannot check Docker containers.' }
    }
    $before = @(Get-AnalystContainerIds)
    $env:ANALYST_TEST_DOCKER = '1'
    $testRoot = Join-Path $env:TEMP ("analyst-tests-" + [guid]::NewGuid())
    $report = 'var/phase5-tests.xml'
    New-Item -Path var -ItemType Directory -Force | Out-Null
    uv run --locked --with-requirements runner/requirements.txt python -m pytest -q --tb=short -p no:cacheprovider --basetemp $testRoot --junitxml $report
    $testExit = $LASTEXITCODE
    $leftover = @(Get-AnalystContainerIds | Where-Object { $_ -notin $before })
    if ($leftover.Count) { throw "Check remaining containers: $leftover" }
    if ($testExit -ne 0) { throw "Pytest failed. Check the terminal and $report." }
    [xml]$results = Get-Content -LiteralPath $report -Raw -Encoding UTF8
    $cases = @($results.testsuites.testsuite.testcase)
    $dockerCases = @($cases | Where-Object { $_.classname -match '(^|\.)test_docker(_tools|_graph|_checks)?$' })
    if ($cases.Count -lt 95 -or $dockerCases.Count -lt 14 -or $results.SelectNodes('//skipped|//failure|//error').Count) {
        throw "Incomplete Phase 5 coverage. See $report."
    }
    Write-Host "$($cases.Count) tests passed, including $($dockerCases.Count) Docker cases. No new analyst containers remain."
}
finally {
    $env:ANALYST_TEST_DOCKER = $previousFlag
    Pop-Location
}
