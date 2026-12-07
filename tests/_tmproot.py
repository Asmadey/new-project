"""One temporary root for a whole test run, removed when the run ends.

Tests create throwaway projects, base copies and skill caches with tempfile; without this they stayed in the
system temp folder after every run (tens of GB over a few days). Imported first by the test modules."""
import atexit, os, shutil, tempfile

if not os.environ.get("NP_TEST_TMP"):
    root = tempfile.mkdtemp(prefix="np-tests-")
    os.environ["NP_TEST_TMP"] = root
    tempfile.tempdir = root
    atexit.register(shutil.rmtree, root, True)
else:
    tempfile.tempdir = os.environ["NP_TEST_TMP"]

# Plain installs fetch third-party skills from GitHub (wizard/apply.py plain-externals); tests stay offline.
# Tests that build their own environment set NEW_PROJECT_NO_EXTERNALS=1 explicitly.
os.environ.setdefault("NEW_PROJECT_NO_EXTERNALS", "1")
