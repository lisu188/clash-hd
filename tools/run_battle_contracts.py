"""Run the selected synthetic battle contract without loading any game files."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from itertools import product
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SUITES = {
    "field-v3": ("field_v3", 9, "routing_fixture.lifetime.prior_fixture"),
    "lifecycle-v2": ("lifecycle_v2", 16, "prior_fixture"),
    "routing-v2": ("routing_v2", 9, "lifetime.prior_fixture"),
    "lease-v2": ("stack_lease_v2", 17, "field_fixture.routing_fixture.lifetime.prior_fixture"),
}


def methods(key):
    suffix, expected, parent = SUITES[key]
    module = import_module("test_battle_profile_" + suffix)
    fixture = module
    for part in parent.split("."):
        fixture = getattr(fixture, part)
    fixture.machine_tools()
    ids = [test.id() for cls in (module.SourceTests, module.CPUTests)
           for test in unittest.TestLoader().loadTestsFromTestCase(cls)]
    if len(ids) != expected or len(set(ids)) != expected:
        raise RuntimeError(f"Expected {expected} distinct {key} checks, got {ids}")
    return ids


def schedule(module, ids):
    """Split only the two parameter sweeps. Leave other methods intact."""
    profiles, sizes = module.context.PROFILES, module.context.RESOLUTIONS
    if len(set(profiles)) != len(profiles) or len(set(sizes)) != len(sizes) or len(profiles) * len(sizes) != 36:
        raise ValueError("Expected 36 distinct layouts")
    sweeps = {i for i in ids if ".test_all36_" in i}
    if len(sweeps) != 2 or sum(".CPUTests." in i for i in sweeps) != 1:
        raise ValueError("Expected one CPU and one source layout sweep")
    # Start lengthy CPU methods first. Each gets the same nine resolutions.
    return ([(name, profile) for name in sorted(sweeps) for profile in profiles]
            + [(name, None) for name in ids if name not in sweeps])


class Result(unittest.TextTestResult):
    """Count the actual layout, relocation and mode subtests in each sweep."""
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        p = subtest.params
        if "profile" in p and "resolution" in p:
            self.cases[p["profile"], p["resolution"], p.get("delta"), p.get("mode")] += 1

    def startTestRun(self):
        self.cases = Counter()


def execute(ids, expected=None):
    suite = unittest.TestLoader().loadTestsFromNames(ids)
    result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
    if expected is not None and result.cases != expected:
        print(f"Coverage differs for {ids}: missing {expected - result.cases}, extra {result.cases - expected}")
        return False
    return result.wasSuccessful() and result.testsRun == len(ids) and not result.skipped


def run_job(job):
    name, profile = job
    if profile is None:
        return execute([name])
    fixture = import_module(name.split(".")[0])
    sizes = fixture.context.RESOLUTIONS
    lease = fixture.__name__.endswith("stack_lease_v2")
    cpu = ".CPUTests." in name
    offset = 0x100000 if lease or fixture.__name__.endswith("field_v3") else 0x2000000
    expected = Counter(product([profile], sizes, [0, offset] if cpu else [None],
                               [0, 1] if lease and cpu else [None]))
    # Only the test module's loop inputs are local to this job. Never alter
    # the implementation's profiles, its validators or the pinned fixtures.
    scope = SimpleNamespace(PROFILES=(profile,), RESOLUTIONS=sizes)
    with patch.object(fixture, "context", scope):
        return execute([name], expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    if not __debug__:
        parser.error("The CPU contracts require Python assertions.")
    ids = methods(args.suite)
    workers = min(args.workers, os.cpu_count() or 1)
    if workers == 1:
        passed = execute(ids)
    else:
        module = import_module("test_battle_profile_" + SUITES[args.suite][0])
        jobs = schedule(module, ids)
        with ProcessPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(run_job, jobs))
        passed = len(outcomes) == len(jobs) and all(outcomes)
    print(f"{args.suite} methods={len(ids)} workers={workers} passed={passed}")
    print("uninstalled=True native_callbacks=modeled provider_capacity_verified=False runtime_executed=False")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
