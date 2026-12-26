"""Cut the big OpenStreetMap extract down to the few objects a script needs.

Asking the big file for positions would keep all 40 million points of Slovakia in memory, too much for a small laptop. So the
objects we want are first copied, with the points they are made of, into a small file, and positions are read from that one.
"""
import contextlib
import tempfile
from pathlib import Path

import osmium


@contextlib.contextmanager
def cut(source, keys, wanted):
    """A temporary small file with every object that has one of the keys and that wanted(object) picks."""
    with tempfile.TemporaryDirectory() as folder:
        small = Path(folder) / "small.osm.pbf"
        with osmium.BackReferenceWriter(str(small), ref_src=str(source)) as writer:  # closing it adds the points
            for o in osmium.FileProcessor(str(source)).with_filter(osmium.filter.KeyFilter(*keys)):
                if wanted(o):
                    writer.add(o)
        yield small
