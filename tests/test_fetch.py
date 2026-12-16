"""Tests for the cache rebuild (WI-015).

No test goes over the network. The response parsing works on a saved API
response in tests/fixtures/, and the cache builders are driven with that
response substituted for the retrieval.

One live test exists and is skipped unless ORBITAL_LIVE_HORIZONS=1 is set.
It is the only place in the suite that talks to JPL.
"""

import json
import os
import tempfile
import unittest
from unittest import mock

from orbital import fetch
from orbital.horizons import (
    HorizonsError,
    build_query,
    parse_metadata,
    parse_vectors,
    query_parameters,
)
from orbital.scenario import ScenarioError, available_scenarios, load_named_scenario

FIXTURE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "fixtures",
    "horizons_vectors_response.txt",
)

LIVE = os.environ.get("ORBITAL_LIVE_HORIZONS") == "1"


def saved_response():
    with open(FIXTURE, encoding="utf-8") as handle:
        return handle.read()


class TestResponseHeader(unittest.TestCase):
    """The header says which solution the numbers came from."""

    def setUp(self):
        self.metadata = parse_metadata(saved_response())

    def test_reads_the_trajectory_solution(self):
        # The braced {source: ...} of the target line -- the spacecraft
        # kernel Horizons answered from. Without it a cache cannot be told
        # apart from one fetched after a re-release.
        self.assertEqual(
            self.metadata["target_body_source"], "chandrayaan-3_lander_mer"
        )
        self.assertIn("-158", self.metadata["target_body"])

    def test_reads_frame_units_and_api_version(self):
        self.assertEqual(self.metadata["reference_frame"], "Ecliptic of J2000.0")
        self.assertEqual(self.metadata["output_units"], "KM-S")
        self.assertEqual(self.metadata["api_version"], "1.2")

    def test_reads_the_echoed_time_span(self):
        self.assertIn("2023-Jul-20", self.metadata["start_time"])
        self.assertIn("2023-Jul-21", self.metadata["stop_time"])

    def test_unknown_header_is_simply_absent(self):
        """A Horizons header change must not break a retrieval."""
        metadata = parse_metadata("Nothing: useful here\n$$SOE")

        self.assertEqual(metadata, {})


class TestQueryParameters(unittest.TestCase):
    """What gets recorded must be what was sent."""

    def test_parameters_match_the_url(self):
        parameters = query_parameters(
            "Earth", "2019-07-22", "2019-07-23", "1d", "500@0"
        )
        url = build_query("Earth", "2019-07-22", "2019-07-23", "1d", "500@0")

        self.assertEqual(parameters["COMMAND"], "399")
        self.assertEqual(parameters["CENTER"], "500@0")
        for value in ("VECTORS", "ECLIPTIC", "KM-S", "399"):
            with self.subTest(value=value):
                self.assertIn(value, url)


def _fake_ephemeris(records=None, metadata=None):
    """Stands in for the retrieval: same shape, no network."""
    payload = saved_response()
    records = records if records is not None else parse_vectors(payload)
    metadata = metadata if metadata is not None else parse_metadata(payload)

    def fake(body, start, stop, step, center=None, timeout=60):
        return (
            records,
            metadata,
            query_parameters(body, start, stop, step, center),
        )

    return fake


class TestCacheBuilders(unittest.TestCase):
    """The rebuilt files must have the shape the readers expect."""

    def setUp(self):
        self.scenario = load_named_scenario("chandrayaan2")
        self.reference = self.scenario.reference

    def test_trajectory_keeps_the_established_format(self):
        spec = self.reference.cache("trajectory")
        with mock.patch.object(fetch, "fetch_ephemeris", _fake_ephemeris()):
            payload = fetch.fetch_trajectory(self.scenario, spec)

        self.assertEqual(payload["center"], "geocentric")
        self.assertEqual(payload["step"], spec.step)
        self.assertEqual(
            sorted(payload["records"][0]), ["date", "jd", "location", "velocity"]
        )

    def test_trajectory_records_its_provenance(self):
        spec = self.reference.cache("trajectory")
        with mock.patch.object(fetch, "fetch_ephemeris", _fake_ephemeris()):
            payload = fetch.fetch_trajectory(self.scenario, spec)

        provenance = payload["provenance"]
        query = provenance["queries"][0]
        self.assertTrue(provenance["fetched_at"].endswith("Z"))
        self.assertEqual(query["parameters"]["COMMAND"], "-152")
        self.assertEqual(query["parameters"]["STEP_SIZE"], spec.step)
        self.assertEqual(
            query["response"]["target_body_source"], "chandrayaan-3_lander_mer"
        )

    def test_fields_trim_the_fine_trajectory(self):
        """The fine grid keeps position only -- that is what bounds its size."""
        spec = next(
            entry for entry in self.reference.caches if entry.fields is not None
        )
        with mock.patch.object(fetch, "fetch_ephemeris", _fake_ephemeris()):
            payload = fetch.fetch_trajectory(self.scenario, spec)

        self.assertEqual(sorted(payload["records"][0]), ["jd", "location"])

    def test_initial_state_covers_every_body_at_one_instant(self):
        spec = self.reference.cache("initial_state")
        with mock.patch.object(fetch, "fetch_ephemeris", _fake_ephemeris()):
            payload = fetch.fetch_initial_state(self.scenario, spec)

        self.assertEqual(
            sorted(payload["states"]), ["Chandrayaan-2", "Earth", "Moon", "Sun"]
        )
        self.assertEqual(payload["epoch"], self.scenario.epoch)
        self.assertEqual(len(payload["provenance"]["queries"]), 4)

    def test_initial_state_rejects_mismatched_epochs(self):
        """All bodies must come back for the same instant, or the state is a mix."""
        spec = self.reference.cache("initial_state")
        records = parse_vectors(saved_response())
        shifted = iter(
            [records, [dict(records[0], jd=records[0]["jd"] + 1.0)], records, records]
        )

        def fake(body, start, stop, step, center=None, timeout=60):
            return next(shifted), {}, {}

        with mock.patch.object(fetch, "fetch_ephemeris", fake):
            with self.assertRaises(HorizonsError):
                fetch.fetch_initial_state(self.scenario, spec)

    def test_writes_files_into_the_requested_directory(self):
        with mock.patch.object(fetch, "fetch_ephemeris", _fake_ephemeris()):
            with tempfile.TemporaryDirectory() as directory:
                written = fetch.fetch_scenario(
                    self.scenario,
                    kinds=("trajectory",),
                    output_dir=directory,
                    report=lambda line: None,
                )

                self.assertEqual(len(written), 2)
                for path in written:
                    with self.subTest(path=path):
                        self.assertTrue(path.startswith(directory))
                        with open(path, encoding="utf-8") as handle:
                            self.assertIn("provenance", json.load(handle))

    def test_existing_files_are_left_alone_without_refresh(self):
        with mock.patch.object(fetch, "fetch_ephemeris", _fake_ephemeris()):
            with tempfile.TemporaryDirectory() as directory:
                first = fetch.fetch_scenario(
                    self.scenario,
                    kinds=("trajectory",),
                    output_dir=directory,
                    report=lambda line: None,
                )
                again = fetch.fetch_scenario(
                    self.scenario,
                    kinds=("trajectory",),
                    output_dir=directory,
                    report=lambda line: None,
                )

                self.assertEqual(len(first), 2)
                self.assertEqual(again, [])


class TestComparison(unittest.TestCase):
    """Staleness check: how far a re-fetch has moved from the committed cache."""

    def test_identical_records_differ_by_zero(self):
        records = [{"jd": 1.0, "location": [1.0, 2.0, 3.0]}]
        worst, shared, total = fetch.compare_positions(
            {"records": records}, {"records": records}
        )

        self.assertEqual((worst, shared, total), (0.0, 1, 1))

    def test_reports_the_largest_difference(self):
        existing = {"records": [{"jd": 1.0, "location": [0.0, 0.0, 0.0]}]}
        rebuilt = {"records": [{"jd": 1.0, "location": [3.0, 4.0, 0.0]}]}

        worst, shared, _ = fetch.compare_positions(existing, rebuilt)

        self.assertAlmostEqual(worst, 5.0)
        self.assertEqual(shared, 1)


class TestScenarioReference(unittest.TestCase):
    """The `reference` block is what makes a mission fetchable."""

    def test_every_shipped_scenario_declares_its_caches(self):
        for key in available_scenarios():
            with self.subTest(scenario=key):
                reference = load_named_scenario(key).reference
                self.assertIsNotNone(reference)
                self.assertIn(
                    reference.spacecraft,
                    [body.name for body in load_named_scenario(key).bodies],
                )
                self.assertTrue(reference.caches)

    def test_declared_caches_are_the_ones_in_the_repository(self):
        from orbital.horizons import available_caches

        present = set(available_caches())
        for key in available_scenarios():
            for spec in load_named_scenario(key).reference.caches:
                with self.subTest(cache=spec.name):
                    self.assertIn(spec.name, present)

    def test_unknown_cache_kind_is_rejected(self):
        self._expect_error({"caches": [{"name": "x", "kind": "guesswork"}]})

    def test_trajectory_without_a_step_is_rejected(self):
        self._expect_error({"caches": [{"name": "x", "kind": "trajectory"}]})

    def test_unknown_spacecraft_is_rejected(self):
        self._expect_error({"spacecraft": "Nobody"})

    def test_unknown_record_field_is_rejected(self):
        self._expect_error(
            {
                "caches": [
                    {
                        "name": "x",
                        "kind": "trajectory",
                        "step": "1h",
                        "fields": ["jd", "altitude"],
                    }
                ]
            }
        )

    def _expect_error(self, override):
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..",
            "src",
            "orbital",
            "scenarios",
            "chandrayaan2.json",
        )
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
        raw["reference"].update(override)

        with tempfile.TemporaryDirectory() as directory:
            broken = os.path.join(directory, "broken.json")
            with open(broken, "w", encoding="utf-8") as handle:
                json.dump(raw, handle)

            from orbital.scenario import load_scenario

            with self.assertRaises(ScenarioError):
                load_scenario(broken)


@unittest.skipUnless(LIVE, "set ORBITAL_LIVE_HORIZONS=1 to query JPL")
class TestLiveRetrieval(unittest.TestCase):
    """Opt-in: the only test that needs a network connection."""

    def test_refetching_reproduces_the_committed_trajectory(self):
        from orbital.horizons import load_cache

        scenario = load_named_scenario("chandrayaan2")
        spec = scenario.reference.cache("trajectory")
        rebuilt = fetch.fetch_trajectory(scenario, spec, timeout=120)

        worst, shared, total = fetch.compare_positions(load_cache(spec.name), rebuilt)
        self.assertEqual(shared, total)
        # A re-released orbit solution may move; a different one entirely
        # would not land within a kilometre.
        self.assertLess(worst, 1.0e3)


if __name__ == "__main__":
    unittest.main()
