param([string]$Docker = 'docker')
$ErrorActionPreference = 'Stop'
$testContainer = 'commerce-pricing-test-' + [guid]::NewGuid().ToString('N')
$testCreated = $false
$previousPassword = $env:POSTGRES_PASSWORD
$previousDsn = $env:PRICING_TEST_DATABASE_URL
try {
    $env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
    & $Docker run --detach --name $testContainer --env POSTGRES_PASSWORD --publish '127.0.0.1::5432' postgres:18.7 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not create isolated test PostgreSQL container' }
    $testCreated = $true
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        & $Docker exec $testContainer pg_isready -U postgres *> $null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    if ($LASTEXITCODE -ne 0) { throw 'Test PostgreSQL did not become ready' }
    $testBinding = & $Docker port $testContainer 5432/tcp
    $testPort = ($testBinding -split ':')[-1].Trim()
    $env:PRICING_TEST_DATABASE_URL = 'postgresql://postgres:' + $env:POSTGRES_PASSWORD + '@127.0.0.1:' + $testPort + '/postgres'
    & .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp=.test-tmp
    if ($LASTEXITCODE -ne 0) { throw 'Pricing tests failed' }
} finally {
    $env:POSTGRES_PASSWORD = $previousPassword
    $env:PRICING_TEST_DATABASE_URL = $previousDsn
    if ($testCreated) {
        & $Docker rm --force --volumes $testContainer | Out-Null
    }
}
