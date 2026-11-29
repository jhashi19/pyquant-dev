import hashlib
import json
import subprocess
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class VersionedBuild(build_py):
    def run(self):
        super().run()
        root = Path(__file__).parent

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

        metadata = {
            "git_sha": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--untracked-files=all")),
        }
        metadata["lock_sha256"] = hashlib.sha256(
            (root / "requirements.lock").read_bytes()
        ).hexdigest()
        (Path(self.build_lib) / "pyquant/_build.json").write_text(json.dumps(metadata))


setup(cmdclass={"build_py": VersionedBuild})
