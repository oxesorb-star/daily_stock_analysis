# -*- coding: utf-8 -*-
"""Tests for Scheduler background task support."""

import calendar
from datetime import datetime
import sys
import unittest
from unittest.mock import MagicMock, patch


class _FakeJob:
    def __init__(self, schedule_module):
        self._schedule_module = schedule_module
        self.next_run = datetime(2026, 1, 1, 18, 0, 0)
        self.at_time = None

    @property
    def day(self):
        return self

    def at(self, value):
        self.at_time = value
        hour, minute = [int(part) for part in value.split(":")]
        self.next_run = datetime(2026, 1, 1, hour, minute, 0)
        return self

    def do(self, fn):
        self.job_func = fn
        self._schedule_module.jobs.append(self)
        return self


class _FakeScheduleModule:
    def __init__(self):
        self.jobs = []

    def every(self):
        return _FakeJob(self)

    def get_jobs(self):
        return list(self.jobs)

    def run_pending(self):
        return None

    def cancel_job(self, job):
        self.jobs.remove(job)


class SchedulerBackgroundTaskTestCase(unittest.TestCase):
    def test_background_task_runs_when_interval_elapsed(self):
        fake_schedule = _FakeScheduleModule()
        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            scheduler = Scheduler(schedule_time="18:00")
            calls = []
            fake_thread = MagicMock()
            fake_thread.is_alive.return_value = False

            def _make_thread(target=None, **kwargs):
                fake_thread.start.side_effect = target
                return fake_thread

            with patch("src.scheduler.threading.Thread", side_effect=_make_thread):
                scheduler.add_background_task(lambda: calls.append("ran"), interval_seconds=1, run_immediately=True, name="test")

        self.assertEqual(calls, ["ran"])

    def test_background_task_waits_for_interval(self):
        fake_schedule = _FakeScheduleModule()
        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            scheduler = Scheduler(schedule_time="18:00")
            calls = []
            scheduler.add_background_task(lambda: calls.append("ran"), interval_seconds=60, run_immediately=False, name="test")

            with patch("src.scheduler.time.time", return_value=scheduler._background_tasks[0]["last_run"] + 10):
                scheduler._run_background_tasks()

        self.assertEqual(calls, [])

    def test_background_task_can_align_to_wall_clock(self):
        fake_schedule = _FakeScheduleModule()
        anchor = datetime(2026, 5, 6, 8, 23, 58)
        anchor_ts = float(calendar.timegm(anchor.timetuple()))

        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            with patch("src.scheduler.time.time", return_value=anchor_ts):
                scheduler = Scheduler(schedule_time="18:00")
                scheduler.add_background_task(
                    lambda: None,
                    interval_seconds=600,
                    run_immediately=False,
                    align_to_wall_clock=True,
                    name="intraday_watch_scan",
                )

        self.assertEqual(scheduler._background_tasks[0]["last_run"], anchor_ts - (anchor_ts % 600))

    def test_wall_clock_aligned_task_preserves_boundary_after_run(self):
        fake_schedule = _FakeScheduleModule()
        anchor = datetime(2026, 5, 6, 8, 23, 58)
        anchor_ts = float(calendar.timegm(anchor.timetuple()))
        due_ts = float(calendar.timegm(datetime(2026, 5, 6, 8, 30, 5).timetuple()))

        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            with patch("src.scheduler.time.time", return_value=anchor_ts):
                scheduler = Scheduler(schedule_time="18:00")
                calls = []
                scheduler.add_background_task(
                    lambda: calls.append("ran"),
                    interval_seconds=600,
                    run_immediately=False,
                    align_to_wall_clock=True,
                    name="intraday_watch_scan",
                )

            fake_thread = MagicMock()
            fake_thread.is_alive.return_value = False

            def _make_thread(target=None, **kwargs):
                fake_thread.start.side_effect = target
                return fake_thread

            with patch("src.scheduler.time.time", return_value=due_ts), \
                 patch("src.scheduler.threading.Thread", side_effect=_make_thread):
                scheduler._run_background_tasks()

        self.assertEqual(calls, ["ran"])
        self.assertEqual(scheduler._background_tasks[0]["last_run"], due_ts - (due_ts % 600))

    def test_wall_clock_aligned_task_runs_at_0930_then_0940(self):
        fake_schedule = _FakeScheduleModule()
        anchor_ts = float(calendar.timegm(datetime(2026, 5, 6, 9, 23, 58).timetuple()))
        first_tick = float(calendar.timegm(datetime(2026, 5, 6, 9, 30, 5).timetuple()))
        before_second_tick = float(calendar.timegm(datetime(2026, 5, 6, 9, 39, 59).timetuple()))
        second_tick = float(calendar.timegm(datetime(2026, 5, 6, 9, 40, 5).timetuple()))

        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            with patch("src.scheduler.time.time", return_value=anchor_ts):
                scheduler = Scheduler(schedule_time="18:00")
                calls = []
                scheduler.add_background_task(
                    lambda: calls.append("ran"),
                    interval_seconds=600,
                    run_immediately=False,
                    align_to_wall_clock=True,
                    name="intraday_watch_scan",
                )

            fake_thread = MagicMock()
            fake_thread.is_alive.return_value = False

            def _make_thread(target=None, **kwargs):
                fake_thread.start.side_effect = target
                return fake_thread

            with patch("src.scheduler.threading.Thread", side_effect=_make_thread):
                with patch("src.scheduler.time.time", return_value=first_tick):
                    scheduler._run_background_tasks()
                with patch("src.scheduler.time.time", return_value=before_second_tick):
                    scheduler._run_background_tasks()
                with patch("src.scheduler.time.time", return_value=second_tick):
                    scheduler._run_background_tasks()

        self.assertEqual(calls, ["ran", "ran"])
        self.assertEqual(
            scheduler._background_tasks[0]["last_run"],
            second_tick - (second_tick % 600),
        )

    def test_background_task_standby_when_condition_is_false(self):
        fake_schedule = _FakeScheduleModule()
        anchor = datetime(2026, 5, 6, 8, 23, 58)
        anchor_ts = float(calendar.timegm(anchor.timetuple()))
        due_ts = float(calendar.timegm(datetime(2026, 5, 6, 8, 30, 5).timetuple()))

        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            with patch("src.scheduler.time.time", return_value=anchor_ts):
                scheduler = Scheduler(schedule_time="18:00")
                calls = []
                scheduler.add_background_task(
                    lambda: calls.append("ran"),
                    interval_seconds=600,
                    run_immediately=False,
                    align_to_wall_clock=True,
                    should_run=lambda: False,
                    name="intraday_watch_scan",
                )

            with patch("src.scheduler.time.time", return_value=due_ts):
                scheduler._run_background_tasks()

        self.assertEqual(calls, [])
        self.assertEqual(scheduler._background_tasks[0]["last_run"], due_ts - (due_ts % 600))

    def test_run_with_schedule_registers_background_tasks_before_immediate_daily_task(self):
        fake_schedule = _FakeScheduleModule()
        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src import scheduler as scheduler_module

            order = []

            class FakeScheduler:
                def __init__(self, schedule_time="18:00", schedule_time_provider=None):
                    order.append(("init", schedule_time))
                    order.append(("provider", callable(schedule_time_provider)))

                def add_background_task(self, **kwargs):
                    order.append(("background", kwargs["name"]))

                def set_daily_task(self, task, run_immediately=True):
                    order.append(("daily", run_immediately))

                def run(self):
                    order.append(("run", None))

            with patch.object(scheduler_module, "Scheduler", FakeScheduler):
                scheduler_module.run_with_schedule(
                    task=lambda: None,
                    run_immediately=True,
                    background_tasks=[{
                        "task": lambda: None,
                        "interval_seconds": 60,
                        "run_immediately": True,
                        "name": "event_monitor",
                    }],
                )

        self.assertEqual(order[:4], [("init", "18:00"), ("provider", False), ("background", "event_monitor"), ("daily", True)])

    def test_scheduler_reloads_daily_job_when_schedule_time_changes(self):
        fake_schedule = _FakeScheduleModule()
        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            scheduler = Scheduler(
                schedule_time="18:00",
                schedule_time_provider=lambda: "09:30",
            )
            scheduler.set_daily_task(lambda: None, run_immediately=False)

            self.assertEqual(len(fake_schedule.jobs), 1)
            self.assertEqual(fake_schedule.jobs[0].at_time, "18:00")

            scheduler._refresh_daily_schedule_if_needed()

        self.assertEqual(len(fake_schedule.jobs), 1)
        self.assertEqual(fake_schedule.jobs[0].at_time, "09:30")
        self.assertEqual(scheduler.schedule_time, "09:30")

    def test_scheduler_keeps_existing_daily_job_when_schedule_time_invalid(self):
        fake_schedule = _FakeScheduleModule()
        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            scheduler = Scheduler(
                schedule_time="18:00",
                schedule_time_provider=lambda: "25:99",
            )
            scheduler.set_daily_task(lambda: None, run_immediately=False)

            scheduler._refresh_daily_schedule_if_needed()

        self.assertEqual(len(fake_schedule.jobs), 1)
        self.assertEqual(fake_schedule.jobs[0].at_time, "18:00")
        self.assertEqual(scheduler.schedule_time, "18:00")

    def test_scheduler_keeps_current_daily_job_when_schedule_time_provider_fails(self):
        fake_schedule = _FakeScheduleModule()
        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            provider_calls = {"count": 0}

            def provider():
                provider_calls["count"] += 1
                if provider_calls["count"] == 1:
                    return "09:30"
                raise RuntimeError("boom")

            scheduler = Scheduler(
                schedule_time="18:00",
                schedule_time_provider=provider,
            )
            scheduler.set_daily_task(lambda: None, run_immediately=False)

            scheduler._refresh_daily_schedule_if_needed()
            scheduler._refresh_daily_schedule_if_needed()

        self.assertEqual(len(fake_schedule.jobs), 1)
        self.assertEqual(fake_schedule.jobs[0].at_time, "09:30")
        self.assertEqual(scheduler.schedule_time, "09:30")

    def test_scheduler_rejects_invalid_initial_schedule_time(self):
        fake_schedule = _FakeScheduleModule()
        with patch.dict(sys.modules, {"schedule": fake_schedule}):
            from src.scheduler import Scheduler

            scheduler = Scheduler(schedule_time="25:99")
            calls = []

            with self.assertRaisesRegex(ValueError, "25:99"):
                scheduler.set_daily_task(lambda: calls.append("ran"), run_immediately=True)

        self.assertEqual(calls, [])
        self.assertEqual(fake_schedule.jobs, [])


if __name__ == "__main__":
    unittest.main()
