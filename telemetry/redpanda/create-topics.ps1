$Brokers = $env:REDPANDA_BOOTSTRAP_SERVERS
if (-not $Brokers) { $Brokers = "localhost:9092" }

function Create-Topic {
    param (
        [string]$Name,
        [string]$RetentionMs
    )
    Write-Host "Creating topic: $Name"
    rpk topic create "$Name" `
        --brokers "$Brokers" `
        --partitions 3 `
        --replicas 1 `
        --config retention.ms="$RetentionMs" `
        --config cleanup.policy=delete `
        2>$null | Out-Null
}

# raw: 7d (604800000), norm: 14d (1209600000), dlq: 30d (2592000000)
Create-Topic "xdr.raw.flow" "604800000"
Create-Topic "xdr.raw.dhcp" "604800000"
Create-Topic "xdr.raw.dns" "604800000"

Create-Topic "xdr.norm.flow" "1209600000"
Create-Topic "xdr.norm.dhcp" "1209600000"
Create-Topic "xdr.norm.dns" "1209600000"

Create-Topic "xdr.dlq" "2592000000"

Write-Host "Redpanda topics ensured."
