import os
import subprocess
import unittest

from mort.machine import parse_swap
from mort.rules import job_event, machine_alerts, parse_etime, pid_alive, reused_pid, stale_lock, time_left

ALIVE = lambda pid: True
DEAD = lambda pid: False


class JobEvent(unittest.TestCase):
    def test_finished(self):
        self.assertEqual(job_event(False, 0, 0, 100, 20), "finished")

    def test_died_nonzero(self):
        self.assertEqual(job_event(False, 1, 0, 100, 20), "died")

    def test_died_without_exit_code(self):
        self.assertEqual(job_event(False, None, 0, 100, 20), "died")

    def test_stall_boundary(self):
        self.assertIsNone(job_event(True, None, 0, 20, 20))
        self.assertEqual(job_event(True, None, 0, 21, 20), "stalled")

    def test_stall_off(self):
        self.assertIsNone(job_event(True, None, 0, 10**9, None))


class StaleLock(unittest.TestCase):
    LINE = "repo job 4242 2026-11-25T10:00"

    def test_live_pid(self):
        self.assertFalse(stale_lock(self.LINE, 2, ALIVE))

    def test_dead_pid(self):
        self.assertTrue(stale_lock(self.LINE, 2, DEAD))

    def test_empty_lock(self):
        self.assertFalse(stale_lock("  \n", 2, DEAD))

    def test_pid_counted_from_end_with_spaces_in_name(self):
        line = "repo teacher seeds 4242 2026-11-25_10:00"
        self.assertTrue(stale_lock(line, -2, DEAD))
        self.assertFalse(stale_lock(line, -2, ALIVE))

    def test_unreadable_pid(self):
        self.assertTrue(stale_lock("repo job", 2, ALIVE))
        self.assertTrue(stale_lock("repo job abc", 2, ALIVE))


class Machine(unittest.TestCase):
    def test_limits_and_margin(self):
        self.assertEqual(machine_alerts(8.0, 4.0, 8, 4, set()), set())  # exactly at the limit is fine
        self.assertEqual(machine_alerts(8.1, 3.9, 8, 4, set()), {"swap", "disk"})
        self.assertEqual(machine_alerts(7.3, 4.3, 8, 4, {"swap", "disk"}), {"swap", "disk"})
        self.assertEqual(machine_alerts(7.1, 4.5, 8, 4, {"swap", "disk"}), set())
        self.assertEqual(machine_alerts(None, 50, 8, 4, set()), set())

    def test_parse_swap(self):
        self.assertAlmostEqual(parse_swap("total = 2048.00M  used = 512.00M  free = 1536.00M  (encrypted)"), 0.5)
        self.assertAlmostEqual(parse_swap("total = 8.00G  used = 6.50G  free = 1.50G"), 6.5)
        self.assertIsNone(parse_swap(""))


class TimeLeft(unittest.TestCase):
    def test_rate_and_edges(self):
        self.assertEqual(time_left(10, 0, 20, 50, 100), 300)  # 10 steps per 100 s, 30 to go
        self.assertIsNone(time_left(10, 0, 10, 50, 100))     # no progress yet
        self.assertIsNone(time_left(10, 0, 50, 50, 100))     # done


class PidAlive(unittest.TestCase):
    def test_self_and_reaped_child(self):
        self.assertTrue(pid_alive(os.getpid()))
        p = subprocess.Popen(["true"])
        p.wait()
        self.assertFalse(pid_alive(p.pid))



class PidReuseTest(unittest.TestCase):
    def test_parse_etime(self):
        self.assertEqual(parse_etime("01:30"), 90)
        self.assertEqual(parse_etime(" 2:03:04\n"), 7384)
        self.assertEqual(parse_etime("3-00:00:05"), 3 * 86400 + 5)

    def test_reused_pid(self):
        # job started at t=0; the process now holding its pid is 90 s old at t=1,098,000 (305 h later)
        self.assertTrue(reused_pid(0, 90, 1_098_000))
        # the job's own process: started with the job, still running
        self.assertFalse(reused_pid(0, 1_098_000, 1_098_000))
        # an adopted process that started before mort tracked it
        self.assertFalse(reused_pid(1000, 5000, 2000))

    def test_pid_alive_spots_a_newer_process(self):
        import time
        me = os.getpid()
        self.assertTrue(pid_alive(me, time.time()))
        self.assertFalse(pid_alive(me, time.time() - 30 * 86400))  # a job "started" a month ago cannot own this young process


if __name__ == "__main__":
    unittest.main()


class Linux(unittest.TestCase):
    def test_meminfo(self):
        from mort.machine import parse_meminfo
        swap, ram = parse_meminfo("MemTotal:       16384000 kB\nSwapTotal:       4194304 kB\nSwapFree:        3145728 kB\n")
        self.assertAlmostEqual(swap, 1.0)
        self.assertAlmostEqual(ram, 16384000 / 1024 ** 2)

    def test_systemd_units(self):
        from pathlib import Path
        from mort.daemon import service_text, timer_text
        svc = service_text(Path("/home/u/.mort/daemon.log"))
        self.assertIn("ExecStart=", svc)
        self.assertIn("-m mort check", svc)
        self.assertIn("StandardOutput=append:/home/u/.mort/daemon.log", svc)
        self.assertIn('Environment="PYTHONPATH=', svc)
        self.assertIn("OnUnitActiveSec=60", timer_text(60))
