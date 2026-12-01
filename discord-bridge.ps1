param([Parameter(ValueFromRemainingArguments = $true)][string[]]$ArgsRest)
uv run --no-project --with discord.py --with pyyaml python "$PSScriptRoot\_workflow\discord_bridge.py" @ArgsRest
exit $LASTEXITCODE
