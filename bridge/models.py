"""Resolve ICAO aircraft type codes to FlightGear model paths.

FlightGear's multiplayer position packet carries a model path such as
``AI/Aircraft/A320/A320-default.xml`` (looked up in FG_DATA) or
``A320/A320-set.xml`` (looked up in an aircraft directory). This module
indexes the configured search directories and chooses a model that actually
exists on disk, falling back to a bundled generic aircraft.
"""

import logging
from pathlib import Path

from .config import load_model_map

LOG = logging.getLogger(__name__)


class ModelResolver:
    def __init__(self, config, model_map=None):
        self.config = config
        self.model_map = model_map if model_map is not None else load_model_map()
        self._index = {}
        self._reindex()

    def _reindex(self):
        """Map lowercase relative paths to (base_dir, relative_path)."""
        self._index.clear()
        for base in self.config.get("aircraft_dirs", []):
            root = Path(base)
            if not root.is_dir():
                continue
            try:
                files = root.rglob("*.xml")
            except OSError:
                continue
            for path in files:
                if not path.is_file():
                    continue
                rel = path.relative_to(root).as_posix()
                self._index.setdefault(rel.lower(), (root, rel))
        LOG.info("Indexed %d aircraft model XML files", len(self._index))

    def _find(self, path):
        """Return the FG model path (relative to a search dir) if it exists."""
        if not path:
            return None
        normalized = str(path).replace("\\", "/").strip().lstrip("/")
        hit = self._index.get(normalized.lower())
        if hit:
            return hit[1]
        p = Path(path)
        if p.is_file():
            return str(p).replace("\\", "/")
        return None

    def resolve(self, aircraft_type):
        """Return a model path string suitable for the MP position packet."""
        code = str(aircraft_type or "").strip().upper()

        for table in ("exact", "prefixes"):
            entries = self.model_map.get(table, {})
            if table == "exact":
                candidates = [entries.get(code)] if code else []
            else:
                candidates = [path for prefix, path in entries.items() if code.startswith(prefix)]
            for candidate in candidates:
                found = self._find(candidate)
                if found:
                    return found

        for candidate in (
            self.model_map.get("fallback"),
            "AI/Aircraft/A320/A320-default.xml",
            "Models/GenericAirliner/GenericAirliner.xml",
        ):
            found = self._find(candidate)
            if found:
                return found
        return ""
