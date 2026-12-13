"""Build the local portfolio and MkDocs reference into one static directory."""
from pathlib import Path
from shutil import copytree
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    target = root / "site-integrated"
    subprocess.run(
        [
            sys.executable, "-m", "mkdocs", "build", "--strict",
            "--config-file", "mkdocs.integrated.yml", "--site-dir", str(target / "docs"),
        ],
        cwd=root,
        check=True,
    )
    copytree(root / "website", target, dirs_exist_ok=True)
    print(f"Integrated website built at {target}")


if __name__ == "__main__":
    main()
