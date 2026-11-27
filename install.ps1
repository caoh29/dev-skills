#Requires -Version 5.1
<#
.SYNOPSIS
  Link every skills/* folder into the Claude Code, OpenCode and Gemini skill directories.

.DESCRIPTION
  Creates a directory junction per skill (no admin rights needed):
    ~/.claude/skills/<name>, ~/.config/opencode/skills/<name>, ~/.gemini/skills/<name>
  An existing target is left alone and reported, unless it is already a junction to this repo.

  -Schedule (opt-in) also registers a Windows Task Scheduler job that runs
  _workflow/collect_brief.py --project all on weekdays at 07:00. It is never registered
  without the switch.

.EXAMPLE
  ./install.ps1            # junctions only
  ./install.ps1 -WhatIf    # show what would happen
  ./install.ps1 -Schedule  # junctions + weekday 07:00 brief job
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [switch]$Schedule,
    [string]$Python = "python",
    [string]$TaskName = "dev-skills collect_brief"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsDir = Join-Path $RepoRoot "skills"
$Targets = @(
    (Join-Path $HOME ".claude\skills"),
    (Join-Path $HOME ".config\opencode\skills"),
    (Join-Path $HOME ".gemini\skills")
)

function Get-JunctionTarget([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.LinkType -in @("Junction", "SymbolicLink")) {
        return [string]($item.Target | Select-Object -First 1)
    }
    return $null
}

$report = @()
foreach ($skill in Get-ChildItem -LiteralPath $SkillsDir -Directory) {
    if (-not (Test-Path (Join-Path $skill.FullName "SKILL.md"))) { continue }
    foreach ($root in $Targets) {
        $dest = Join-Path $root $skill.Name
        if (-not (Test-Path -LiteralPath $root)) {
            if ($PSCmdlet.ShouldProcess($root, "Create skills directory")) {
                New-Item -ItemType Directory -Path $root -Force | Out-Null
            }
        }
        if (Test-Path -LiteralPath $dest) {
            $current = Get-JunctionTarget $dest
            if ($current -and ((Resolve-Path -LiteralPath $current).Path -eq $skill.FullName)) {
                $report += [pscustomobject]@{ Skill = $skill.Name; Target = $dest; Result = "already linked" }
            } else {
                $why = if ($current) { "SKIPPED: links elsewhere ($current)" } else { "SKIPPED: exists and is not our junction" }
                $report += [pscustomobject]@{ Skill = $skill.Name; Target = $dest; Result = $why }
            }
            continue
        }
        if ($PSCmdlet.ShouldProcess($dest, "Create junction -> $($skill.FullName)")) {
            New-Item -ItemType Junction -Path $dest -Target $skill.FullName | Out-Null
            $report += [pscustomobject]@{ Skill = $skill.Name; Target = $dest; Result = "linked" }
        }
    }
}
$report | Format-Table -AutoSize

# Install global `run-card` CLI shim into ~/.local/bin (already on PATH on Windows).
$BinDir = Join-Path $HOME ".local\bin"
$RunCardPy = Join-Path $RepoRoot "_workflow\run_card.py"
if (Test-Path -LiteralPath $RunCardPy) {
    if (-not (Test-Path -LiteralPath $BinDir)) {
        if ($PSCmdlet.ShouldProcess($BinDir, "Create bin directory")) {
            New-Item -ItemType Directory -Path $BinDir -Force | Out-Null
        }
    }
    $CmdShim = Join-Path $BinDir "run-card.cmd"
    $CmdContent = "@echo off`r`n$Python `"$RunCardPy`" %*`r`n"
    if ($PSCmdlet.ShouldProcess($CmdShim, "Install global run-card.cmd shim")) {
        [System.IO.File]::WriteAllText($CmdShim, $CmdContent, [System.Text.UTF8Encoding]::new($false))
        Write-Host "Installed global shim: $CmdShim"
    }
}

if ($Schedule) {
    $script = Join-Path $RepoRoot "_workflow\collect_brief.py"
    $action = New-ScheduledTaskAction -Execute $Python -Argument "`"$script`" --project all" -WorkingDirectory $RepoRoot
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At 7:00am
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
    if ($PSCmdlet.ShouldProcess($TaskName, "Register weekday 07:00 scheduled task")) {
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
            -Description "Writes state/<project>/brief-YYYY-MM-DD.md (read-only collectors)" -Force | Out-Null
        Write-Host "Registered scheduled task '$TaskName' (weekdays 07:00). Remove with: Unregister-ScheduledTask -TaskName '$TaskName'"
    }
}
