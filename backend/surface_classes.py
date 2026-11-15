"""The land/water partition published by hydrology.

Climate and hydrology share the connected-ocean test. Once hydrology has
labelled lakes, it stores one ``surface_class_code`` per cell and every later
consumer reads that instead of re-deriving land from elevation and ``lake_id``.
"""

SURFACE_CLASS_NAMES = ("ocean", "lake", "land")
SURFACE_OCEAN, SURFACE_LAKE, SURFACE_LAND = range(len(SURFACE_CLASS_NAMES))
