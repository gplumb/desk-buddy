"""Runs the bridge, and starts it again if it dies. The DeskBuddyBridge scheduled task runs this:
Task Scheduler itself only retries a program that couldn't be started, not one that crashed later.
DeskBuddyAppWatch runs it too, with the name of the script to run instead: appwatch.py.

Stopping the task only ends this process, so what it runs is tied to it: see die_together().

Installed next to bridge.py by tools/win/Install-Bridge.ps1.
"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), (sys.argv[1:] or ["bridge.py"])[0])
WAIT, WAIT_MAX = 2, 60          # seconds before starting it again; doubles while it keeps dying straight away
STEADY = 60                     # it ran at least this long: not dying straight away


class BasicLimits(ctypes.Structure):               # JOBOBJECT_BASIC_LIMIT_INFORMATION
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class ExtendedLimits(ctypes.Structure):            # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("Basic", BasicLimits), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def die_together():
    """Put this process, and so everything it starts, in a Windows job that ends them all when its
    last handle closes. Ours is the only handle, and Windows closes it however this process ends.
    Without this, pausing the bridge would leave it running and holding Lump's USB port."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype, kernel.CreateJobObjectW.argtypes = wintypes.HANDLE, [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    limits = ExtendedLimits()
    limits.Basic.LimitFlags = 0x2000               # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    job = kernel.CreateJobObjectW(None, None)
    if not (job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))       # 9: extended limits
            and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        raise ctypes.WinError(ctypes.get_last_error())
    # the handle is left open on purpose


def main():
    die_together()
    wait = WAIT
    while True:
        started = time.monotonic()
        subprocess.call([sys.executable, SCRIPT])
        if time.monotonic() - started >= STEADY:
            wait = WAIT
        time.sleep(wait)
        wait = min(wait * 2, WAIT_MAX)


if __name__ == "__main__":
    main()
