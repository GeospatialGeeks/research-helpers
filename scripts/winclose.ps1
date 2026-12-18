# List a process's visible windows and, optionally, close those whose title contains -Close, with a window message
# (WM_CLOSE). Needs no focus, mouse or keyboard, so it works while the user carries on. Used to clear a modal dialog
# or error box that is blocking an automated QGIS session.
#   pwsh -NoProfile -File winclose.ps1 -Proc qgis-bin [-Close "An error has occurred"]
param([string]$Proc = "qgis-bin", [string]$Close = $null)
Add-Type @"
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public class WinClose { public delegate bool P(IntPtr h, IntPtr l);
[DllImport("user32.dll")] static extern bool EnumWindows(P p, IntPtr l);
[DllImport("user32.dll")] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
[DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
[DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
public static List<string> Run(uint pid, string close) { var r = new List<string>();
 EnumWindows((h, l) => { uint p; GetWindowThreadProcessId(h, out p);
  if (p == pid && IsWindowVisible(h)) { var s = new StringBuilder(256); GetWindowText(h, s, 256); var t = s.ToString(); r.Add(t);
   if (!String.IsNullOrEmpty(close) && t.Contains(close)) { PostMessage(h, 0x0010, IntPtr.Zero, IntPtr.Zero); r.Add("  -> closed"); } }
  return true; }, IntPtr.Zero); return r; } }
"@
foreach ($p in Get-Process $Proc -ErrorAction SilentlyContinue) { [WinClose]::Run([uint32]$p.Id, $Close) }
