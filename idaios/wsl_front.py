"""Keeping a Windows program in front of IdaiOS while it starts.

An extension to Aegis.  Windows lets only the program in use bring a window to
the front.  A program started from here isn't that one, and many start with a
small window of their own that closes before the real one opens.  When it has
closed, Windows gives the front back to IdaiOS, which covers the whole screen,
and the real window can come up behind it.

So for a while after starting a program, this looks for new windows behind
IdaiOS and lifts them, each twice at most.  It runs in Windows, in PowerShell, and
changes no setting.  It says what it saw, for ``~/user_data/dm/windows``.
"""

SECONDS = 30          # a first start can take this long
SETTLED = 3           # in front this long, a window is left alone: going back to IdaiOS is then a choice

#: C# 5, which is what the PowerShell that comes with Windows compiles.
CODE = r"""
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

public static class IdaiOSFront {
    delegate bool Each(IntPtr w, IntPtr p);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each f, IntPtr p);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr w);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr w);
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr w, uint which);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr w, int what);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr w, out Rect r);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr w, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w, out uint pid);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr w);
    [DllImport("user32.dll")] static extern bool BringWindowToTop(IntPtr w);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr w, IntPtr after, int x, int y, int cx, int cy, uint how);
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint a, uint b, bool on);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr w, int what, out int value, int size);
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int L, T, R, B; }

    static Stopwatch clock = Stopwatch.StartNew();
    static void Say(string s) {
        Console.WriteLine("{0,5:0.0}  {1}", clock.Elapsed.TotalSeconds, s);
        Console.Out.Flush();
    }

    static uint Pid(IntPtr w) { uint pid; GetWindowThreadProcessId(w, out pid); return pid; }

    static string Name(IntPtr w) {
        try { return Process.GetProcessById((int)Pid(w)).ProcessName; } catch (Exception) { return "?"; }
    }

    static string Title(IntPtr w) {
        StringBuilder s = new StringBuilder(200);
        GetWindowText(w, s, s.Capacity);
        return s.ToString();
    }

    static bool Started(IntPtr w, DateTime since) {
        try { return Process.GetProcessById((int)Pid(w)).StartTime >= since; } catch (Exception) { return false; }
    }

    // The windows a person would call one, from front to back.
    static List<IntPtr> Windows() {
        List<IntPtr> all = new List<IntPtr>();
        EnumWindows(delegate(IntPtr w, IntPtr p) {
            Rect r; int cloaked = 0;
            if (!IsWindowVisible(w) || IsIconic(w) || GetWindow(w, 4) != IntPtr.Zero) return true;
            if ((GetWindowLong(w, -20) & 0x08000088) != 0) return true;     // tool, always on top, never active
            if (!GetWindowRect(w, out r) || r.R - r.L < 150 || r.B - r.T < 100) return true;
            try { DwmGetWindowAttribute(w, 14, out cloaked, 4); } catch (Exception) { }
            if (cloaked == 0) all.Add(w);
            return true;
        }, IntPtr.Zero);
        return all;
    }

    static void Lift(IntPtr w) {
        const uint how = 0x0001 | 0x0002 | 0x0010;                          // not its size, place or focus
        SetWindowPos(w, new IntPtr(-1), 0, 0, 0, 0, how);                   // above all others, and at once
        SetWindowPos(w, new IntPtr(-2), 0, 0, 0, 0, how);                   // an ordinary window again, still in front
        uint pid, me = GetCurrentThreadId(), front = GetWindowThreadProcessId(GetForegroundWindow(), out pid);
        bool joined = front != 0 && front != me && AttachThreadInput(me, front, true);
        BringWindowToTop(w);
        SetForegroundWindow(w);                                             // and the keyboard with it
        if (joined) AttachThreadInput(me, front, false);
    }

    public static void Watch(string host, string title, int seconds, int settled) {
        DateTime since = Process.GetCurrentProcess().StartTime.AddSeconds(-3);
        HashSet<IntPtr> old = null, lifted = new HashSet<IntPtr>(), done = new HashSet<IntPtr>();
        Dictionary<IntPtr, double> ahead = new Dictionary<IntPtr, double>();
        Dictionary<IntPtr, string> names = new Dictionary<IntPtr, string>();
        IntPtr was = IntPtr.Zero;
        while (clock.Elapsed.TotalSeconds < seconds) {
            double now = clock.Elapsed.TotalSeconds;
            List<IntPtr> all = Windows();
            int ours = all.FindIndex(delegate(IntPtr w) { return Title(w).StartsWith(title) && Name(w) == host; });
            if (old == null) {
                if (ours < 0) { Say("IdaiOS's window is not there"); return; }
                old = new HashSet<IntPtr>();
                foreach (IntPtr w in all) if (!Started(w, since)) old.Add(w);
            }
            IntPtr front = GetForegroundWindow();
            if (front != was) { Say("in front: " + (front == IntPtr.Zero ? "nothing" : Name(front))); was = front; }
            foreach (IntPtr w in new List<IntPtr>(names.Keys))
                if (!all.Contains(w)) { Say("gone: a window of " + names[w]); names.Remove(w); ahead.Remove(w); }
            for (int i = 0; i < all.Count; i++) {
                IntPtr w = all[i];
                if (old.Contains(w) || i == ours) continue;
                if (!names.ContainsKey(w)) { names[w] = Name(w); Say("new: a window of " + names[w]); }
                if (names[w] == host || done.Contains(w)) continue;
                if (ours < 0 || i < ours) {
                    if (!ahead.ContainsKey(w)) ahead[w] = now;
                    else if (now - ahead[w] >= settled) done.Add(w);
                } else {
                    Lift(w);
                    ahead.Remove(w);
                    if (!lifted.Add(w)) done.Add(w);
                    Say("was behind IdaiOS, lifted: " + names[w]);
                }
            }
            Thread.Sleep(150);
        }
    }
}
"""


def script(host: str = "msrdc", title: str = "IdaiOS") -> str:
    """What PowerShell runs.  ``host`` is the Windows program that shows WSL's windows."""
    return f"Add-Type -TypeDefinition @'\n{CODE.strip()}\n'@\n[IdaiOSFront]::Watch('{host}', '{title}', {SECONDS}, {SETTLED})"
