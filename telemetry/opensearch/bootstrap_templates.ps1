$OpenSearchUrl = $env:OPENSEARCH_URL
if (-not $OpenSearchUrl) { $OpenSearchUrl = "http://localhost:9200" }

$Username = $env:OPENSEARCH_USERNAME
$Password = $env:OPENSEARCH_PASSWORD

$Headers = @{
    "Content-Type" = "application/json"
}

if ($Username -and $Password) {
    $Encoded = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("${Username}:${Password}"))
    $Headers["Authorization"] = "Basic $Encoded"
}

function Put-Template {
    param (
        [string]$Path,
        [string]$File
    )
    Write-Host "[bootstrap] applying $Path..."
    $Content = Get-Content -Raw -Path "$PSScriptRoot/$File"
    Invoke-RestMethod -Uri "${OpenSearchUrl}${Path}" -Method Put -Headers $Headers -Body $Content | Out-Null
}

try {
    # ISM Policy
    Put-Template "/_plugins/_ism/policies/xdr-telemetry-policy" "policy-hot-warm-delete.json"

    # Index Templates
    Put-Template "/_index_template/xdr-flow-template" "template-flow.json"
    Put-Template "/_index_template/xdr-nsm-template" "template-nsm.json"
    Put-Template "/_index_template/xdr-endpoint-template" "template-endpoint.json"
    Put-Template "/_index_template/xdr-dhcp-template" "template-dhcp.json"
    Put-Template "/_index_template/xdr-dns-template" "template-dns.json"

    Write-Host "[bootstrap] done."
} catch {
    Write-Error "Failed to bootstrap OpenSearch: $_"
}
