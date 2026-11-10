"""Unit tests for extract.py. Run: python3 -m unittest discover -s <this dir> -v"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract  # noqa: E402


class BaseMerge(unittest.TestCase):
    def hit(self, cmd, branch="feat/x"):
        return extract.base_merge(cmd, branch) is not None

    def test_merging_the_base_into_a_feature_branch_counts(self):
        self.assertTrue(self.hit("git merge origin/main"))
        self.assertTrue(self.hit("git merge main"))
        self.assertTrue(self.hit("git fetch && git merge --no-edit origin/master"))
        self.assertTrue(self.hit("git pull origin main"))
        self.assertTrue(self.hit("git pull --no-rebase origin develop"))
        self.assertTrue(self.hit("git -C ../wt merge upstream/main"))

    def test_rebases_and_fast_forwards_do_not_count(self):
        self.assertFalse(self.hit("git rebase origin/main"))
        self.assertFalse(self.hit("git pull --rebase origin main"))
        self.assertFalse(self.hit("git pull -r origin main"))
        self.assertFalse(self.hit("git pull --ff-only origin main"))
        self.assertFalse(self.hit("git pull"))
        self.assertFalse(self.hit("git merge --abort"))
        self.assertFalse(self.hit("git merge feat/other"))
        self.assertFalse(self.hit("git merge mainline-fix"))

    def test_updating_the_base_itself_does_not_count(self):
        self.assertFalse(self.hit("git switch main && git merge origin/main"))
        self.assertFalse(self.hit("git merge origin/main", branch="main"))
        self.assertFalse(self.hit("git merge origin/main", branch="HEAD"))
        self.assertFalse(self.hit("git merge origin/main", branch=None))


if __name__ == "__main__":
    unittest.main()
