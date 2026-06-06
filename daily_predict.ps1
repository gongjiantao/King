param(
    [string]$Date = "today",
    [int]$Count = 5
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Data = Join-Path $Root "lot_zhcw_ssq.txt"
$Script = Join-Path $Root "lottery_predictor.py"
$OutDir = Join-Path $Root "predictions"

python $Script predict --data $Data --date $Date --count $Count --out-dir $OutDir
