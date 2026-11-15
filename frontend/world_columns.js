"use strict";

// Restore the disk-only sparse raster format before existing viewer code runs.
(function(root) {
  function expand(world) {
    const sparse = world.sparse_cell_columns;
    if (!sparse) return world; // Exports made before the compact format.
    const surface = world.cell_columns.surface_class_code;
    const nonOcean = [];
    for (let i = 0; i < surface.length; i++) if (surface[i] !== 0) nonOcean.push(i);
    for (const [name, column] of Object.entries(sparse)) {
      if (column.values.length !== nonOcean.length || name in world.cell_columns)
        throw Error(`Invalid sparse cell column: ${name}`);
      const values = Array(surface.length).fill(column.ocean_value);
      for (let i = 0; i < nonOcean.length; i++) values[nonOcean[i]] = column.values[i];
      world.cell_columns[name] = values;
    }
    delete world.sparse_cell_columns;
    return world;
  }
  root.WorldColumns = {expand};
  if (typeof module !== "undefined") module.exports = {expand};
})(typeof window !== "undefined" ? window : globalThis);
