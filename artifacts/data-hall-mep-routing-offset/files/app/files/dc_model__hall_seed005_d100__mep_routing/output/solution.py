import ifcopenshell
import numpy as np

# Hall dimensions and grid
hall_length = 27000  # mm
hall_width = 24000  # mm
structural_grid = 7200  # mm offset from floor-tile grid
floor_tile_offset = 150  # mm

# Structural columns (example positions, adjust based on drawings)
column_positions = [
    (0, 0), (structural_grid, 0), (2*structural_grid, 0), ...,
    (0, structural_grid), (structural_grid, structural_grid), ...
]

# Cabinets (example positions from A-101 and A-601)
cabinet_rows = [
    # Each row has (x, y, length, width, facing)
    (x1, y1, len1, wid1, facing1),
    ...
]

# Sprinkler heads (from F-101)
sprinkler_heads = [
    (x, y, deflector_height),
    ...
]

# Service entry points (from M-101/E-101)
chilled_water_entry = (x_ch, y_ch, z_ch)
busway_entry = (x_bw, y_bw, z_bw)
telecom_entry = (x_t, y_t, z_t)

# Create IFC model
ifc_file = ifcopenshell.file(schema='IFC4')

# Define project units
ifc_file.units = ifcopenshell.units.UnitList(
    ifcopenshell.units.Unit('mm', 'Length'),
    ifcopenshell.units.Unit('mm', 'Area'),
    ifcopenshell.units.Unit('mm', 'Volume'),
)

# Create structural columns
for x, y in column_positions:
    column = ifc_file.createIfcWall('StructuralColumn', ...)
    # Set properties and position

# Create cabinets
for x, y, length, width, facing in cabinet_rows:
    cabinet = ifc_file.createIfcFurniture(...)
    # Set properties and position

# Create sprinklers
for x, y, deflector_height in sprinkler_heads:
    sprinkler = ifc_file.createIfcSanitaryFitting(...)
    # Set properties and position

# Route services
# Chilled water
chilled_water_path = [
    # List of segments (start, end, elevation)
    ((x1, y1, z1), (x2, y2, z2)),
    ...
]

# Busway
busway_path = [
    # Segments
    ...
]

# Telecom tray
telecom_path = [
    # Segments
    ...
]

# Create service elements
for path in chilled_water_path:
    pipe = ifc_file.createIfcDistributionPipeline(...)
    # Set properties and path

# Add all elements to the model

# Export IFC
ifc_file.write(sys.argv[1])
