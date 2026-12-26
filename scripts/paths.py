"""Folders the scripts share.

The OpenStreetMap extract (about 350 MB) and the organic certificates (1,300 PDFs) live outside the project: the project
folder may be synced to a cloud drive, which moves files off the disk and makes reading them very slow. All of them can be
downloaded again. Set ALECO_CACHE to keep them somewhere else.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get("ALECO_CACHE", Path.home() / ".cache/aleco"))
PBF = CACHE / "slovakia-latest.osm.pbf"
