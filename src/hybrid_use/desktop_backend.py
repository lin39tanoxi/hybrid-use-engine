"""Windows UIA focus-isolated desktop backend (ValuePattern, InvokePattern, Focus Monitor).

Uses PowerShell + .NET UIAutomationClient + User32 GetForegroundWindow so it works
out-of-the-box on Windows 10/11 without C++ toolchains and never hijacks physical mouse.
"""

from __future__ import annotations

import json
import platform
import subprocess
from typing import Any, Dict, List, Optional


class WindowsDesktopBackend:
    """Focus-isolated Windows UIA backend using UIA Control Patterns."""

    def is_supported(self) -> bool:
        return platform.system().lower() == "windows"

    @staticmethod
    def _run_ps(script: str, timeout: int = 12) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def get_foreground_window_handle(self) -> int:
        """Return current OS foreground HWND for focus-isolation drift verification."""
        if not self.is_supported():
            return 0
        ps = (
            "Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; "
            "public static class HuWin32 { [DllImport(\"user32.dll\")] public static extern IntPtr GetForegroundWindow(); }'; "
            "[HuWin32]::GetForegroundWindow().ToInt64()"
        )
        proc = self._run_ps(ps, timeout=8)
        if proc.returncode != 0 or not proc.stdout.strip():
            return 0
        try:
            return int(proc.stdout.strip())
        except ValueError:
            return 0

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
        proc = self._run_ps(ps, timeout=10)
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
            "if ($n -or $ct -match 'Edit|Button|ComboBox|CheckBox|Text') { "
            "$out += @{ name = $n; control_type = $ct; automation_id = $el.Current.AutomationId; enabled = $el.Current.IsEnabled } } }; "
            "$out | ConvertTo-Json -Compress"
        )
        proc = self._run_ps(ps, timeout=12)
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        parsed = json.loads(proc.stdout.strip())
        return parsed if isinstance(parsed, list) else [parsed]

    def set_value(self, title_substring: str, automation_id: str, value: str) -> Dict[str, Any]:
        """Set text on a Windows UIA control with zero-focus-theft priority:
        1) Win32 WM_SETTEXT if control exposes a NativeWindowHandle (0ms focus drift)
        2) UIA ValuePattern + AttachThreadInput Focus-Guard fallback for windowless WPF/XAML controls.
        """
        if not self.is_supported():
            return {"ok": False, "error": "Windows UIA not supported on this OS"}
        safe_title = title_substring.replace("'", "''")
        safe_aid = automation_id.replace("'", "''")
        safe_val = value.replace("'", "''")
        ps = (
            "Add-Type -AssemblyName UIAutomationClient; "
            "Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; "
            "public static class HuFg { "
            "[DllImport(\"user32.dll\")] public static extern IntPtr GetForegroundWindow(); "
            "[DllImport(\"user32.dll\")] public static extern bool SetForegroundWindow(IntPtr hWnd); "
            "[DllImport(\"user32.dll\")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid); "
            "[DllImport(\"kernel32.dll\")] public static extern uint GetCurrentThreadId(); "
            "[DllImport(\"user32.dll\")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach); "
            "[DllImport(\"user32.dll\", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr hWnd, uint Msg, IntPtr wParam, string lParam); "
            "}'; "
            "$prevFg = [HuFg]::GetForegroundWindow(); "
            "$root = [System.Windows.Automation.AutomationElement]::RootElement; "
            "$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition); "
            f"$target = $null; foreach ($w in $wins) {{ if ($w.Current.Name -like '*{safe_title}*') {{ $target = $w; break }} }}; "
            "if (-not $target) { Write-Output '{\"ok\":false,\"error\":\"window_not_found\"}'; exit 0 }; "
            f"$aidCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty, '{safe_aid}'); "
            "$ctrl = $target.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $aidCond); "
            "if (-not $ctrl) { Write-Output '{\"ok\":false,\"error\":\"control_not_found\"}'; exit 0 }; "
            "$hwnd = [IntPtr]$ctrl.Current.NativeWindowHandle; "
            "if ($hwnd -ne [IntPtr]::Zero) { "
            f"  $null = [HuFg]::SendMessage($hwnd, 0x000C, [IntPtr]::Zero, '{safe_val}'); "
            "  Write-Output '{\"ok\":true,\"pattern\":\"WM_SETTEXT\",\"focus_restored\":true}'; exit 0 "
            "}; "
            "$pat = $null; "
            "if ($ctrl.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pat)) { "
            f"  $pat.SetValue('{safe_val}'); "
            "  Start-Sleep -Milliseconds 60; "
            "  $afterFg = [HuFg]::GetForegroundWindow(); "
            "  $restored = ($afterFg -eq $prevFg); "
            "  if ($prevFg -ne [IntPtr]::Zero -and -not $restored) { "
            "    [uint32]$p1 = 0; [uint32]$p2 = 0; "
            "    $curTid = [HuFg]::GetCurrentThreadId(); "
            "    $fgTid = [HuFg]::GetWindowThreadProcessId($afterFg, [ref]$p1); "
            "    $prevTid = [HuFg]::GetWindowThreadProcessId($prevFg, [ref]$p2); "
            "    $null = [HuFg]::AttachThreadInput($curTid, $fgTid, $true); "
            "    $null = [HuFg]::AttachThreadInput($curTid, $prevTid, $true); "
            "    $null = [HuFg]::SetForegroundWindow($prevFg); "
            "    $null = [HuFg]::AttachThreadInput($curTid, $prevTid, $false); "
            "    $null = [HuFg]::AttachThreadInput($curTid, $fgTid, $false); "
            "    Start-Sleep -Milliseconds 30; "
            "    $restored = ([HuFg]::GetForegroundWindow() -eq $prevFg); "
            "  }; "
            "  Write-Output ('{\"ok\":true,\"pattern\":\"ValuePattern\",\"focus_restored\":' + ($restored.ToString().ToLower()) + '}'); "
            "} else { Write-Output '{\"ok\":false,\"error\":\"value_pattern_unsupported\"}'; }"
        )
        proc = self._run_ps(ps, timeout=12)
        if not proc.stdout.strip():
            return {"ok": False, "error": proc.stderr.strip() or "empty_output"}
        return json.loads(proc.stdout.strip())

    def invoke_button(self, title_substring: str, automation_id: str) -> Dict[str, Any]:
        """Invoke a Windows UIA button via InvokePattern without stealing window focus."""
        if not self.is_supported():
            return {"ok": False, "error": "Windows UIA not supported on this OS"}
        safe_title = title_substring.replace("'", "''")
        safe_aid = automation_id.replace("'", "''")
        ps = (
            "Add-Type -AssemblyName UIAutomationClient; "
            "$root = [System.Windows.Automation.AutomationElement]::RootElement; "
            "$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition); "
            f"$target = $null; foreach ($w in $wins) {{ if ($w.Current.Name -like '*{safe_title}*') {{ $target = $w; break }} }}; "
            "if (-not $target) { Write-Output '{\"ok\":false,\"error\":\"window_not_found\"}'; exit 0 }; "
            f"$aidCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty, '{safe_aid}'); "
            "$ctrl = $target.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $aidCond); "
            "if (-not $ctrl) { Write-Output '{\"ok\":false,\"error\":\"control_not_found\"}'; exit 0 }; "
            "$pat = $null; "
            "if ($ctrl.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pat)) { "
            "  $pat.Invoke(); "
            "  Write-Output '{\"ok\":true,\"pattern\":\"InvokePattern\"}'; "
            "} else { Write-Output '{\"ok\":false,\"error\":\"invoke_pattern_unsupported\"}'; }"
        )
        proc = self._run_ps(ps, timeout=12)
        if not proc.stdout.strip():
            return {"ok": False, "error": proc.stderr.strip() or "empty_output"}
        return json.loads(proc.stdout.strip())

    def read_control_text(self, title_substring: str, automation_id: str) -> Optional[str]:
        """Read Name or ValuePattern text of a UIA control for desktop post-action verification."""
        if not self.is_supported():
            return None
        safe_title = title_substring.replace("'", "''")
        safe_aid = automation_id.replace("'", "''")
        ps = (
            "Add-Type -AssemblyName UIAutomationClient; "
            "$root = [System.Windows.Automation.AutomationElement]::RootElement; "
            "$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition); "
            f"$target = $null; foreach ($w in $wins) {{ if ($w.Current.Name -like '*{safe_title}*') {{ $target = $w; break }} }}; "
            "if (-not $target) { exit 1 }; "
            f"$aidCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty, '{safe_aid}'); "
            "$ctrl = $target.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $aidCond); "
            "if (-not $ctrl) { exit 1 }; "
            "$pat = $null; "
            "if ($ctrl.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pat)) { "
            "  Write-Output $pat.Current.Value "
            "} else { Write-Output $ctrl.Current.Name }"
        )
        proc = self._run_ps(ps, timeout=12)
        if proc.returncode != 0:
            return None
        return proc.stdout.strip()
