# Определитель клавиш кликера.
# Запуск: powershell -NoProfile -ExecutionPolicy Bypass -File .\key-tester.ps1
# Результат пишется в ..\tmp\keylog.txt и показывается в окне.

param(
    [string]$LogPath = (Join-Path $PSScriptRoot '..\tmp\keylog.txt')
)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$logFull = [System.IO.Path]::GetFullPath($LogPath)
$logDir = Split-Path $logFull -Parent
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
Set-Content -Path $logFull -Value '' -Encoding UTF8

$hookCode = @"
using System;
using System.Collections.Concurrent;
using System.Runtime.InteropServices;
using System.Windows.Forms;

public static class LLKeyHook
{
    private const int WH_KEYBOARD_LL = 13;
    private const int WM_KEYDOWN = 0x0100;
    private const int WM_KEYUP = 0x0101;
    private const int WM_SYSKEYDOWN = 0x0104;
    private const int WM_SYSKEYUP = 0x0105;

    private delegate IntPtr HookProc(int nCode, IntPtr wParam, IntPtr lParam);

    [StructLayout(LayoutKind.Sequential)]
    private struct KBDLLHOOKSTRUCT
    {
        public uint vkCode;
        public uint scanCode;
        public uint flags;
        public uint time;
        public IntPtr dwExtraInfo;
    }

    [DllImport("user32.dll", SetLastError = true)]
    private static extern IntPtr SetWindowsHookEx(int idHook, HookProc lpfn, IntPtr hMod, uint dwThreadId);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool UnhookWindowsHookEx(IntPtr hhk);

    [DllImport("user32.dll")]
    private static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);

    [DllImport("kernel32.dll", CharSet = CharSet.Auto)]
    private static extern IntPtr GetModuleHandle(string lpModuleName);

    private static HookProc _proc;
    private static IntPtr _hook = IntPtr.Zero;

    public static readonly ConcurrentQueue<string> Queue = new ConcurrentQueue<string>();

    public static bool Start()
    {
        _proc = HookCallback;
        _hook = SetWindowsHookEx(WH_KEYBOARD_LL, _proc, GetModuleHandle(null), 0);
        return _hook != IntPtr.Zero;
    }

    public static void Stop()
    {
        if (_hook != IntPtr.Zero) { UnhookWindowsHookEx(_hook); _hook = IntPtr.Zero; }
    }

    private static IntPtr HookCallback(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0)
        {
            int msg = wParam.ToInt32();
            bool down = (msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN);
            bool up = (msg == WM_KEYUP || msg == WM_SYSKEYUP);
            if (down || up)
            {
                KBDLLHOOKSTRUCT d = (KBDLLHOOKSTRUCT)Marshal.PtrToStructure(lParam, typeof(KBDLLHOOKSTRUCT));
                bool extended = (d.flags & 1) != 0;
                string name;
                try { name = ((Keys)d.vkCode).ToString(); } catch { name = "Unknown"; }
                Queue.Enqueue(string.Format("{0}|VK=0x{1:X2}|Scan=0x{2:X2}|Ext={3}|{4}",
                    down ? "DOWN" : "UP", d.vkCode, d.scanCode, extended ? 1 : 0, name));
            }
        }
        return CallNextHookEx(_hook, nCode, wParam, lParam);
    }
}
"@

Add-Type -TypeDefinition $hookCode -ReferencedAssemblies System.Windows.Forms

$form = New-Object System.Windows.Forms.Form
$form.Text = 'Определитель клавиш кликера'
$form.Width = 760
$form.Height = 540
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.BackColor = [System.Drawing.Color]::FromArgb(32, 32, 36)
$form.ForeColor = [System.Drawing.Color]::White
$form.Font = New-Object System.Drawing.Font('Segoe UI', 10)

$hint = New-Object System.Windows.Forms.Label
$hint.Text = ("Нажимайте кнопки кликера по 2-3 раза." + [Environment]::NewLine +
    "Окно можно не активировать — клавиши ловятся глобально." + [Environment]::NewLine +
    "Другие клавиши не нажимайте. Когда закончите — нажмите «Готово».")
$hint.Dock = 'Top'
$hint.Height = 78
$hint.Padding = New-Object System.Windows.Forms.Padding(10)
$hint.Font = New-Object System.Drawing.Font('Segoe UI', 11)
$form.Controls.Add($hint)

$big = New-Object System.Windows.Forms.Label
$big.Text = 'Ожидание нажатия...'
$big.Dock = 'Top'
$big.Height = 60
$big.TextAlign = 'MiddleCenter'
$big.Font = New-Object System.Drawing.Font('Consolas', 20, [System.Drawing.FontStyle]::Bold)
$big.ForeColor = [System.Drawing.Color]::FromArgb(120, 220, 140)
$form.Controls.Add($big)

$closeBtn = New-Object System.Windows.Forms.Button
$closeBtn.Text = 'Готово (закрыть)'
$closeBtn.Dock = 'Bottom'
$closeBtn.Height = 46
$closeBtn.Font = New-Object System.Drawing.Font('Segoe UI', 11)
$form.Controls.Add($closeBtn)

$list = New-Object System.Windows.Forms.ListBox
$list.Dock = 'Fill'
$list.Font = New-Object System.Drawing.Font('Consolas', 11)
$list.BackColor = [System.Drawing.Color]::FromArgb(22, 22, 26)
$list.ForeColor = [System.Drawing.Color]::White
$form.Controls.Add($list)

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 100
$timer.Add_Tick({
    $line = $null
    while ([LLKeyHook]::Queue.TryDequeue([ref]$line)) {
        $stamp = (Get-Date).ToString('HH:mm:ss.fff')
        $full = "$stamp  $line"

        Add-Content -Path $logFull -Value $full -Encoding UTF8
        [void]$list.Items.Add($full)
        if ($list.Items.Count -gt 300) { $list.Items.RemoveAt(0) }
        $list.TopIndex = [Math]::Max(0, $list.Items.Count - 1)

        $parts = $line.Split('|')
        if ($parts.Length -ge 5) {
            $big.Text = "$($parts[4])   $($parts[1])   ($($parts[0]))"
        }
    }
})
$timer.Start()

if (-not [LLKeyHook]::Start()) {
    [System.Windows.Forms.MessageBox]::Show('Не удалось установить перехват клавиатуры.', 'Ошибка') | Out-Null
    return
}

$closeBtn.Add_Click({ $form.Close() })
$form.Add_FormClosed({ $timer.Stop(); [LLKeyHook]::Stop() })

Add-Type -MemberDefinition '[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow); [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);' -Name WinShow -Namespace Native
$form.Add_Shown({
    [Native.WinShow]::ShowWindow($form.Handle, 9) | Out-Null
    [Native.WinShow]::SetForegroundWindow($form.Handle) | Out-Null
})

[void]$form.ShowDialog()
