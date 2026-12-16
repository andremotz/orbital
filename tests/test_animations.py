"""Tests for the mission animations.

Nothing is rendered here -- a run takes minutes and would write files. What
is checked is the logic before that: the time grid, the view tracking, and
that the mission entries match the scenarios.
"""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import make_animations
from data.horizons import load_cache
from data.scenario import load_named_scenario


class TestTiming(unittest.TestCase):
    """Both animations should run for exactly the same length."""

    def test_frame_count_matches_the_requested_duration(self):
        expected = int(
            make_animations.DURATION_SECONDS * make_animations.FRAMES_PER_SECOND
        )
        self.assertEqual(make_animations.FRAME_COUNT, expected)
        self.assertEqual(
            make_animations.FRAME_COUNT / make_animations.FRAMES_PER_SECOND,
            make_animations.DURATION_SECONDS,
        )

    def test_trajectory_is_sampled_finer_than_the_frame_rate(self):
        """Otherwise the orbit trail would degenerate into a polygon.

        Chandrayaan's early orbit takes about 13.8 hours. At 500 frames over
        46 days it would get only six sample points -- the ellipse would look
        like a hexagon.
        """
        self.assertGreater(make_animations.SAMPLES_PER_FRAME, 1)

        duration = make_animations.MISSIONS["chandrayaan2"]["duration"]
        samples = make_animations.FRAME_COUNT * make_animations.SAMPLES_PER_FRAME
        step = duration / samples

        early_orbit_period = 13.8 * 3600.0
        self.assertGreater(
            early_orbit_period / step,
            20.0,
            "Too few sample points per revolution for a smooth orbit",
        )


class TestViewLimits(unittest.TestCase):
    """The view follows the trajectory without judder or jumping back."""

    def growing_track(self, count=600):
        """Trajectory whose extent grows over time."""
        angle = np.linspace(0.0, 40.0, count)
        radius = np.linspace(1.0e7, 4.0e8, count)
        return np.column_stack([radius * np.cos(angle), radius * np.sin(angle)])

    def test_never_zooms_back_in(self):
        """A shrinking picture looks like a bug, not like intent."""
        track = self.growing_track()
        times = np.linspace(0.0, 4.0e6, len(track))

        limits = make_animations.view_limits(track, track, times, None, None)

        self.assertTrue(
            np.all(np.diff(limits) >= -1e-9), "The view narrows along the way"
        )

    def test_shrinking_track_keeps_the_wide_view(self):
        """Even when the probe comes back, the view stays wide."""
        track = self.growing_track()[::-1]
        times = np.linspace(0.0, 4.0e6, len(track))

        limits = make_animations.view_limits(track, track, times, None, None)

        self.assertTrue(np.all(np.diff(limits) >= -1e-9))

    def test_track_stays_inside_the_view(self):
        """Whatever is drawn must also lie inside the picture."""
        track = self.growing_track()
        times = np.linspace(0.0, 4.0e6, len(track))

        limits = make_animations.view_limits(track, track, times, None, None)

        # The zoom follows with smoothing; over the whole run the trajectory
        # must still be covered
        self.assertGreaterEqual(limits[-1], np.max(np.abs(track)) * 0.99)

    def test_changes_are_gradual(self):
        """Abrupt view changes would show up as a twitch in the picture."""
        track = self.growing_track()
        times = np.linspace(0.0, 4.0e6, len(track))

        limits = make_animations.view_limits(track, track, times, None, None)
        relative_jumps = np.diff(limits) / limits[:-1]

        self.assertLess(float(np.max(relative_jumps)), 0.08)

    def test_reference_track_is_included(self):
        """The real trajectory has its own time grid and must still fit."""
        track = self.growing_track() * 0.5
        times = np.linspace(0.0, 4.0e6, len(track))

        reference_seconds = np.linspace(0.0, 4.0e6, 40)
        reference = self.growing_track(40)

        without = make_animations.view_limits(track, track, times, None, None)
        with_reference = make_animations.view_limits(
            track, track, times, reference_seconds, reference
        )

        self.assertGreater(
            with_reference[-1],
            without[-1],
            "The farther-reaching real trajectory would run out of the picture",
        )

    def test_minimum_extent_keeps_the_first_frames_readable(self):
        """Without a lower bound the opening would zoom in on a point."""
        tiny = np.full((10, 2), 1.0e5)
        times = np.linspace(0.0, 1000.0, 10)

        limits = make_animations.view_limits(tiny, tiny, times, None, None)

        self.assertGreaterEqual(float(limits[0]), 1.5e7)


class TestMissionRegistry(unittest.TestCase):
    """The entries in MISSIONS must match the scenarios and caches."""

    def test_every_mission_has_a_scenario(self):
        for key, mission in make_animations.MISSIONS.items():
            with self.subTest(mission=key):
                scenario = load_named_scenario(key)
                self.assertIsNotNone(scenario.body(mission["body"]))

    def test_every_mission_has_a_fine_reference_track(self):
        """The coarse truth caches are not enough for animating."""
        for key, mission in make_animations.MISSIONS.items():
            with self.subTest(mission=key):
                records = load_cache(mission["truth"])["records"]
                coarse = load_cache(key + "_truth")["records"]
                self.assertGreater(len(records), len(coarse) * 5)

    def test_duration_stays_within_the_reference_data(self):
        """Otherwise the animation would run past the end of the reference."""
        for key, mission in make_animations.MISSIONS.items():
            with self.subTest(mission=key):
                records = load_cache(mission["truth"])["records"]
                span = (records[-1]["jd"] - records[0]["jd"]) * 86400.0
                self.assertLessEqual(mission["duration"], span * 1.02)

    def test_reference_track_is_trimmed_to_the_animation(self):
        seconds, positions = make_animations.reference_track("artemis2", 100_000.0)

        self.assertIsNotNone(seconds)
        self.assertLessEqual(float(seconds.max()), 100_000.0)
        self.assertEqual(len(seconds), len(positions))


if __name__ == "__main__":
    unittest.main()
