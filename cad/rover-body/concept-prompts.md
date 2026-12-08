# Rover body module — concept image prompts

Image-generation prompts for the **3D-printed Mars-rover body module** that fits on top of a
**ZLL SG202 MAX** 1/20 RC truck in place of its stock shell. The images are the visual reference
for the Blender model, so get a picture you like **before** any geometry gets modelled.

Written for Google's Nano Banana (Gemini image) model. It follows descriptive sentences better
than keyword lists, so the prompts are written as prose. Generate prompt 1 first, then use
prompts 2–4 as **follow-up edits in the same chat** so the design stays the same vehicle.

## The host car (what the module must fit)

From retailer listings (Banggood), not a manufacturer drawing. **Measure the real car before
modelling**, especially the body-post positions, which no listing gives.

| | SG202 MAX |
|---|---|
| Overall size (L × W × H) | 240 × 154 × 100 mm |
| Wheelbase | 145.5 mm |
| Tyre diameter | 61 mm |
| Steering | 9 g servo, 45° lock |
| Drive | 2433 3800 kV brushless, 35 A ESC, 4WD |
| Battery | 7.4 V 2S, 600 or 850 mAh |

The listed "ground clearance 10.6 cm" can't be right for a 10 cm tall car. Ignore it until
it has been measured.

## What the module carries

- **A flat equipment deck** that replaces the stock body and clips onto the car's body posts.
  Its underside is hollow so the controller board, motor drivers and wiring go inside it.
- **A camera mast** rising from the front-left of the deck, ending in a **pan/tilt camera head**:
  a small box with two servos inside, pan at the base and tilt at the head.
- **The mast camera is the only camera.** There is no front bumper camera.
- **No robotic arm** (removed in Revision 2), **no RFID antenna** (replaced at step 2.0) and
  **no power-generator cylinder** at the back.
- The car's own four wheels and suspension stay. Any rocker-bogie look is **decorative
  fenders only**.

---

## Prompt 1 — hero concept (generate this first)

> A studio product photograph of a small hobby robot: a 1/20 scale off-road RC truck whose
> stock body has been replaced by a 3D-printed body module styled after NASA's Curiosity and
> Perseverance Mars rovers. The truck keeps its four chunky knobbly off-road tyres and visible
> independent suspension. On top sits a flat, boxy equipment deck, about 22 cm long and 15 cm
> wide, printed in matte off-white PLA, with crisp chamfered edges, shallow panel lines, a grid
> of hex-head screws and a few ribbed vent panels. Its proportions look like a real rover's
> "warm electronics box". The rear of the deck is clean and flat, with nothing mounted on it.
> Small rocker-bogie-style fender arms in dark grey run over each wheel arch. Rising
> from the front-left corner of the deck is a slender camera mast, roughly as tall as the truck
> is long, built from a square printed tube with a visible cable channel. On top of the mast is a
> compact pan/tilt camera head: a rectangular box with one dark round lens on its face, sitting
> on a visible rotating pan joint, with the tilt hinge on the side of the box. This is the only
> camera on the vehicle; the front bumper is plain. Accents
> are in muted copper-gold and charcoal. There are no logos and no text anywhere. Three-quarter
> front view from slightly above, on a dusty rust-red surface, soft studio lighting with a
> warm rim light, shallow depth of field, photorealistic, sharp detail. It should clearly read
> as a hand-built, 3D-printed engineering prototype: faint layer lines are visible on the
> printed parts.

## Prompt 2 — orthographic reference sheet (follow-up edit)

Blender loads this as background images for modelling, so the views must be flat and
aligned.

> Show this exact same vehicle as a technical orthographic reference sheet on a plain white
> background: a side view (left), a front view, a rear view, and a top view, arranged in a
> grid, all at the same scale with no perspective distortion. Use flat even lighting and no
> shadows. Keep every design detail identical to the previous image. No text, no dimension
> lines, no labels.

If the four views come out inconsistent, ask for one view per image instead: *"Show this exact
same vehicle from directly side-on, true orthographic, plain white background, flat lighting, no
shadows, no text."* Then repeat for front and top.

## Prompt 3 — the camera head, close up (follow-up edit)

> Close-up of only the pan/tilt camera head at the top of the mast, from the same vehicle.
> Show it as a 3D-printable enclosure: a small rectangular box split into a front shell and a
> rear lid held by four screws, a round lens window on the front, a pan servo housed in the
> base collar where it joins the mast, and a tilt servo in a side pod driving the hinge. Matte
> off-white print with a charcoal lens bezel, white background, studio lighting, no text.

## Prompt 4 — exploded print parts (follow-up edit, optional)

> Show this same body module, without the RC truck under it, as an exploded view of its separate
> 3D-printed parts floating apart along their assembly axes: the deck shell, the deck lid, the
> four fender arms, the mast tube in two sections, the pan base, and the camera head shell and
> lid. Each part is shaped so it prints flat
> on a print bed without supports. Matte off-white and charcoal PLA, white background, soft
> lighting, no text, no labels.

## Optional: start from a photo of the real car

Nano Banana edits images well. Attaching a side-on photo of your SG202 MAX with its stock body
removed keeps the wheels and suspension accurate. Then use this in place of prompt 1:

> Using the attached photo of this RC truck chassis, add a 3D-printed body module styled after
> NASA's Curiosity and Perseverance Mars rovers, keeping the truck's wheels, tyres, suspension
> and proportions exactly as they are in the photo. [continue with prompt 1 from "On top sits a
> flat, boxy equipment deck…"]

## Things to reject in a generated image

- **Six wheels or a real rocker-bogie.** The car has four wheels, and that does not change.
- **A robotic arm.** It left the design in Revision 2, and an image that shows one will be
  read as the plan.
- **A second camera on the front bumper, or a finned generator cylinder at the back.** The model
  tends to add both because real rovers have them.
- **A mast taller than about 1.5× the car's length.** A 3D-printed mast that tall will wobble
  the camera, and the top weight will tip the car on turns.
- **NASA or JPL logos or text.** It is a homage, not a replica, and the proposal must not look
  like it claims an affiliation.
