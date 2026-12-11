# Rover body: print guide

Everything here is in real millimetres and already rotated for the bed, so **do not scale
or rotate anything**. Use `plates/` to load a whole plate, or `parts/` for one part.
Ignore `../stl/`: those are the model's working files, in centimetres.

Needs a bed of at least 210 × 210 mm. The plates are laid out for 220 mm; for another size,
run `python prepare_print.py --bed 250` from `cad/rover-body/`.

## Order

Weights are the most each plate can use in PLA, before supports. Your slicer gives the real
figures and the print time. Allow around 700 g of the body colour with supports.

| # | Plate | Filament | Parts | Up to |
|---|---|---|---|---|
| 1 | `plate_fit_test.3mf` | Body colour | Corner of the tub and lid | 17 g |
| 2 | `plate_tub.3mf` | Body colour | Tub | 392 g |
| 3 | `plate_lid.3mf` | Body colour | Lid and pole | 129 g |
| 4 | `plate_charcoal.3mf` | Charcoal | Tray, 4 vents, 2 tail housings, LED window, 4 fender arms | 65 g |
| 5 | `plate_copper.3mf` | Copper | 2 tabs, 2 badges, 4 corner plates, 2 pivot blocks | 31 g |
| 6 | `plate_cream.3mf` | Body colour | 4 pivot caps | 1 g |
| 7 | `plate_red.3mf` | Red | 2 tail lenses | 1 g |

**Print plate 1 first and check it before starting the tub.**

## Fit test

1. Press an M3 insert into the boss on the tub piece. It should sit flush and straight.
2. Put the lid piece on the tub piece. It should drop over the lip with light pressure and
   not rock.
3. Fit an M3 × 12 screw through the lid piece. It should thread into the insert, with the
   head below the surface.

If the lip is too tight or too loose, change `FIT_LIP` in `detail_body.py`, or adjust your
slicer's XY compensation. If the insert is loose or won't go in, check the hole against your
inserts: it is 4.0 mm wide and 6 mm deep. Tell Claude what you measured and the model can be
updated.

## Slicer settings

Assumes a 0.4 mm nozzle. PETG is the better choice for the tub and lid because the
electronics and battery get warm inside, and PLA softens at around 60 °C. PLA is fine for a
first build.

| Setting | Tub | Lid | Small parts |
|---|---|---|---|
| Layer height | 0.2 mm | 0.2 mm | 0.12–0.16 mm |
| Walls | 6 | 6 | 3 |
| Infill | 15–20% | 15–20% | 100% |
| Supports | Tree, build plate only | Tree, everywhere | None |
| Brim | 8 mm | 5 mm | Only if corners lift |

- **Walls:** six makes the 2.5 mm shell solid. Infill then only fills the feet, bosses and pole.
- **Tub:** it stands on its two feet, so the supports under the floor are essential. The
  brim matters too, because it is a tall part on a small footprint.
- **Lid:** it prints rim down. Supports go under the deck and hump, and under the overhang
  at the top of the pole, so it needs supports on the model and not just from the bed.
  Check the preview and keep supports out of the pole's centre hole, which needs none.
- **Small parts:** the visible face is on top. The tail lenses are two loose bars in one file.

## Assembly

1. Melt the 8 inserts into the tub bosses with a soldering iron until they sit flush.
2. Trial-fit the lid before gluing anything.
3. Glue the inserts into their pockets with a little CA glue: vents and tabs on the lid;
   badges, corner plates, tail housings, lenses and LED window on the tub. Each sits 0.2 mm
   below the surface, with 0.15 mm of clearance per side.
4. Screw the tray to its four posts, with the electronics on it and the bucks on the floor
   underneath.
5. Thread the battery strap through the floor slots before the body goes on the car.
6. Feed the camera and servo wires in through the 8 × 5 mm entry at the back of the pole,
   under the overhang, and down the 10 mm square centre hole into the body. A JR servo plug
   passes if it goes through the entry lying flat. These wires lift with the lid, so leave
   slack inside or add a connector you can unplug.
7. Fit the lid: M3 × 25 in the four hump holes, M3 × 12 in the four deck holes.

## Bought parts

| Qty | Part | Where |
|---|---|---|
| 8 | M3 brass heat-set insert, 5 mm long, for a 4 mm hole | Tub bosses |
| 4 | M3 × 12 cap screw | Lid, deck |
| 4 | M3 × 25 cap screw | Lid, hump |
| 4 | M3 × 8 self-tapping screw | Tray |
| 1 | Battery strap, up to 20 mm wide | Floor slots |

## Not in these files yet

- **Mounting holes in the feet.** The feet are solid, so holes can be drilled after printing
  once their positions are known, or added to the model before printing the tub.
- **Fender arm fixings.** The arms and pivot blocks have no screws, so glue them or leave
  them off.
- **The coloured rear LEDs.** The window prints plain. The colours in the renders are
  preview only.
- **Paint.** The copper feet and collars and the dark seams are one colour in print.

Your slicer may report 2 non-manifold edges on the lid. They are two 0.7 mm spots on a seam
groove, and accepting an automatic repair is safe.
