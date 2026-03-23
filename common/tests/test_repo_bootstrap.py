from __future__ import annotations

import sys
import unittest
from pathlib import Path

from repo_bootstrap import bootstrap_repo_imports, find_repository_root


class RepoBootstrapTests(unittest.TestCase):
    def test_find_repository_root_from_nested_entrypoint(self):
        input_main = Path(__file__).resolve().parents[2] / "input_layer" / "main.py"
        repo_root = find_repository_root(input_main)
        self.assertEqual(repo_root, Path(__file__).resolve().parents[2])

    def test_bootstrap_repo_imports_inserts_repo_root_for_script_mode(self):
        input_main = Path(__file__).resolve().parents[2] / "input_layer" / "main.py"
        repo_root = str(Path(__file__).resolve().parents[2])
        original_sys_path = list(sys.path)
        try:
            while repo_root in sys.path:
                sys.path.remove(repo_root)
            resolved_root = bootstrap_repo_imports(input_main, package="")
            self.assertEqual(str(resolved_root), repo_root)
            self.assertEqual(sys.path[0], repo_root)
        finally:
            sys.path[:] = original_sys_path


if __name__ == "__main__":
    unittest.main()
