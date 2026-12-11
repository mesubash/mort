"""Event rules. Callers pass in what they observed, so the rules can be tested with fake clocks."""
import os
import subprocess
import time


def pid_alive(pid, job_started=None, now=None):
    """True if pid is running. With job_started (epoch seconds), a process that started after
    the job did is a different program that reused the pid, so the job counts as gone."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # the process exists but belongs to another user
    if job_started is None:
        return True
    age = process_age(pid)
    if age is None:
        return True  # cannot tell; keep the old behaviour
    return not reused_pid(job_started, age, now if now is not None else time.time())


def reused_pid(job_started, process_age_s, now, grace=120):
    """The process behind the pid began more than `grace` seconds after the job: macOS and Linux
    hand out freed pids again, so a long-finished job can look alive for days."""
    return now - process_age_s > job_started + grace


def parse_etime(text):
    """Seconds from ps etime, formatted [[dd-]hh:]mm:ss."""
    text = text.strip()
    days, _, rest = text.rpartition("-")
    parts = [int(p) for p in rest.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, s = parts
    return (int(days) if days else 0) * 86400 + h * 3600 + m * 60 + s


def process_age(pid):
    try:
        out = subprocess.run(["ps", "-o", "etime=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout
        return parse_etime(out) if out.strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def job_event(alive, exit_code, last_output, now, stall_after):
    """Return 'finished', 'died', 'stalled' or None.

    exit_code is None when the job ended without writing one (killed, or adopted with `track pid`).
    last_output is the log's mtime, or the start time before the first write.
    stall_after is seconds of silence allowed; None turns stall checks off.
    """
    if not alive:
        return "finished" if exit_code == 0 else "died"
    if stall_after is not None and now - last_output > stall_after:
        return "stalled"
    return None


def stale_lock(text, pid_field, alive=pid_alive):
    """True when the lock line names a PID that no longer runs. pid_field indexes the words; negative counts from the end."""
    fields = text.split()
    if not fields:
        return False
    try:
        pid = int(fields[pid_field])
    except (IndexError, ValueError):
        return True  # another tool wrote the lock; a line with no readable PID protects nothing
    return not alive(pid)


def machine_alerts(swap_gb, disk_gb, swap_max_gb, disk_min_gb, active):
    """Return the set of machine alerts that are on: "swap", "disk".

    An alert that is already on stays on until its value is 10% clear of the limit, so a value
    hovering at the limit does not alert every minute. swap_gb is None where swap cannot be read.
    """
    on = set()
    if swap_gb is not None and (swap_gb > swap_max_gb or ("swap" in active and swap_gb > swap_max_gb * 0.9)):
        on.add("swap")
    if disk_gb < disk_min_gb or ("disk" in active and disk_gb < disk_min_gb * 1.1):
        on.add("disk")
    return on


def time_left(start_n, start_t, n, total, now):
    """Seconds left at the rate seen since start, or None before any progress."""
    if n <= start_n or now <= start_t or n >= total:
        return None
    return (total - n) * (now - start_t) / (n - start_n)
