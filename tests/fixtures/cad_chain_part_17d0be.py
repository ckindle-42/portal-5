from build123d import *

# Parameters
base_w = 120
base_h = 80
base_t = 6
fin_count = 36
fin_t = 1.6
fin_h = 40

# Create base plate
base_plate = Pos(0, 0, 0) * Box(base_w, base_h, base_t, align=(Align.MIN, Align.MIN, Align.MIN))

# Create fin array
fin_list = []
for i in range(fin_count):
    fin_x = (i + 1) * (base_w / (fin_count + 1)) - fin_t/2
    fin = Pos(fin_x, 0, base_t) * Box(fin_t, base_h, fin_h, align=(Align.MIN, Align.MIN, Align.MIN))
    fin_list.append(fin)

# Combine fin with base plate
heatsink = base_plate + fin_list[0]
for i in range(1, len(fin_list)):
    heatsink = heatsink + fin_list[i]

# Mounting holes
mounting_hole_d = 4.2
mounting_hole_r = mounting_hole_d / 2
hole_positions = [
    Pos(mounting_hole_r, mounting_hole_r, 0),
    Pos(base_w - mounting_hole_r, mounting_hole_r, 0),
    Pos(mounting_hole_r, base_h - mounting_hole_r, 0),
    Pos(base_w - mounting_hole_r, base_h - mounting_hole_r, 0)
]

# Add mounting holes to the base plate
for pos in hole_positions:
    hole = Pos(0, 0, -base_t) * Cylinder(mounting_hole_r, base_t + fin_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    heatsink = heatsink - hole

show(heatsink)