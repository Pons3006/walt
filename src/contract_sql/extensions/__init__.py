"""Extensions and the loader for extension folders.

The library registers nothing on import. A Registry loads extensions from installed
packages (entry points), from folders on disk, or from objects passed in code.
"""

import importlib
import importlib.util
import re
import sys
from pathlib import Path

from ..core.diagnostics import ExtensionConflict
from .base import Extension, Manifest

BUILT_IN = Path(__file__).parent


def load_extension(folder, module=None):
    """The Extension in `folder`. `module` is its importable name, for an extension inside a
    package; otherwise extension.py is loaded from the file, so it must use absolute imports."""
    folder = Path(folder)
    try:
        manifest = Manifest.load(folder)
    except (OSError, TypeError, KeyError, ValueError) as e:
        raise ExtensionConflict(f"extension folder '{folder}' has a bad manifest: {e}") from None
    if module is not None:
        code = importlib.import_module(f"{module}.extension")
    else:
        name = "contract_sql_local." + re.sub(r"\W", "_", str(folder.resolve()))
        spec = importlib.util.spec_from_file_location(name, folder / "extension.py")
        if spec is None or spec.loader is None:
            raise ExtensionConflict(f"extension folder '{folder}' has no extension.py")
        code = importlib.util.module_from_spec(spec)
        sys.modules[name] = code  # dataclasses in the module look themselves up here
        spec.loader.exec_module(code)
    if not hasattr(code, "EXTENSION"):
        raise ExtensionConflict(f"extension folder '{folder}': extension.py defines no EXTENSION")
    return code.EXTENSION(manifest)


def load_folder(root):
    """Every extension under `root`: the folder itself if it has a manifest, otherwise each
    subfolder that has one, in name order."""
    root = Path(root)
    if (root / "manifest.toml").is_file():
        return (load_extension(root),)
    folders = sorted(p for p in root.iterdir() if (p / "manifest.toml").is_file())
    if not folders:
        raise ExtensionConflict(f"no extension manifest found under '{root}'")
    return tuple(load_extension(f) for f in folders)
