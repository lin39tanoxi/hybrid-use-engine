"""Windows UIA focus-isolated desktop backend (zero physical mouse hijacking).

Uses PowerShell + .NET UIAutomationClient directly so it works out-of-the-box on
Windows without requiring C++ build tools, while maintaining focus isolation.
"""

from __future__ import annotations

import json
import platform
import subprocess
from typing import Any, Dict, List


class WindowsDesktopBackend:
    """Focus-isolated Windows UIA backend using UIA Control Patterns."""

    def is_supported(self) -> bool:
        return platform.system().lower() == "windows"

    def list_windows(self, limit: int = 20) -> List[Dict[str, Any]]:
        if not self.is_supported():
            return []
        ps = (
            "Add-Type -AssemblyName UIAutomationClient; "
            "$root = [System.Windows.Automation.AutomationElement]::RootElement; "
            "$cond = [System.Windows.Automation.Condition]::TrueCondition; "
            "$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond); "
            "$out = @(); "
            f"foreach ($w in $wins) {{ if ($out.Count -ge {int(limit)}) {{ break }}; "
            "$name = $w.Current.Name; "
            "if ($name) { $out += @{ name = $name; class = $w.Current.ClassName; pid = $w.Current.ProcessId; handle = $w.Current.NativeWindowHandle } } }; "
            "$out | ConvertTo-Json -Compress"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        parsed = json.loads(proc.stdout.strip())
        return parsed if isinstance(parsed, list) else [parsed]

    def inspect_window_controls(self, title_substring: str, max_nodes: int = 40) -> List[Dict[str, Any]]:
        """Extract compact interactive UIA controls from a window without focusing it."""
        if not self.is_supported():
            return []
        safe_title = title_substring.replace("'", "''")
        ps = (
            "Add-Type -AssemblyName UIAutomationClient; "
            "$root = [System.Windows.Automation.AutomationElement]::RootElement; "
            "$cond = [System.Windows.Automation.Condition]::TrueCondition; "
            "$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond); "
            f"$target = $null; foreach ($w in $wins) {{ if ($w.Current.Name -like '*{safe_title}*') {{ $target = $w; break }} }}; "
            "if (-not $target) { '[]'; exit 0 }; "
            "$kids = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond); "
            "$out = @(); "
            f"foreach ($el in $kids) {{ if ($out.Count -ge {int(max_nodes)}) {{ break }}; "
            "$n = $el.Current.Name; $ct = $el.Current.ControlType.ProgrammaticName; "
            "if ($n -or $ct -match 'Edit|Button|ComboBox|CheckBox') { "
            "$out += @{ name = $n; control_type = $ct; automation_id = $el.Current.AutomationId; enabled = $el.Current.IsEnabled } } }; "
            "$out | ConvertTo-Json -Compress"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        parsed = json.loads(proc.stdout.strip())
        return parsed if isinstance(parsed, list) else [parsed]
