# MR. BIRIYANIWALA — Google Flow Asset Prompts

Every image and film on the site, in generation order: ten stills with Nano Banana, then thirteen films with Veo 3 — eight Frames-to-Video clips that the hero scrubs through, and five loops. No text, logos or watermarks in any asset: every word on the page is HTML.

## Global style block (paste at the end of every prompt)

```text
Photorealistic premium food commercial, shot on ARRI Alexa, 100mm macro lens, warm golden key light from the left with soft rim light, shallow depth of field, rich saffron, copper, charcoal and cream tones, seamless solid near-black background (#0A0706), clean negative space, no text, no logos, no watermarks, 16:9, 4K.
```

Every asset shares the same near-black so it melts into the page. The storefront film is the one exception: it is a night street, and the lens and light still apply.

## Flow settings

- **Stills**: Nano Banana (Imagen), 16:9, 2K.
- **Hero films ⚙️**: Veo 3 Frames-to-Video, first frame = the dish still, 6–8s, 16:9, 1080p, no audio.
- **Loops**: Veo 3 Text-to-Video, 6–8s, 16:9, 1080p, no audio.

> ⚙️ = scrubbed by scroll. Locked-off camera, no cuts and constant lighting, or they jitter when scrubbed. The dish starts whole and centred and ends exploded, every piece inside the frame.
>
> A visible sparkle in a start still gets copied into the film. Export without the mark, or clean the stills before using them as first frames; `scripts/process.sh` removes the mark from the films.

## Expected `assets/` filenames for `scripts/process.sh`

Drop your raw Google Flow downloads into `assets/` using these basenames (any `.png`/`.jpg`/`.jpeg`/`.webp` for stills; `.mp4`/`.mov`/`.webm` for films):

- `assets/stills/`: `handi-dum`, `butter-chicken`, `tandoori`, `seekh`, `paneer`, `dal`, `naan`, `lassi`, `feast`, `embers`
- `assets/hero/`: `biryani-rise`, `butter-chicken`, `tandoori`, `seekh`, `paneer`, `dal`, `naan`, `lassi`
- `assets/loops/`: `spices`, `ingredients`, `gravy-pour`, `steam`, `storefront`

*(Flat placement directly in `assets/` with the same names is also supported by `scripts/process.sh`.)*

---

## A. Stills (Nano Banana)

The first eight are the hero's dishes; each is also the first frame of its film in section B.

### S01 · sealed handi → `media/img/handi-dum.webp` (first frame of F01)
A hammered copper biryani handi, its lid sealed shut with a thick rope of golden-baked atta dough domed over the top, a few wisps of steam escaping from the seal, centred, front view at eye level, floating in a dark void.

### S02 · butter chicken → `media/img/butter-chicken.webp` (first frame of F02)
Butter chicken in a hammered copper kadai with brass handles: charred chicken tikka pieces in a glossy orange tomato-makhani gravy, a swirl of fresh cream, a melting cube of white butter and chopped coriander, centred, 30° above eye level.

### S03 · tandoori chicken → `media/img/tandoori.webp` (first frame of F03)
A single tandoori chicken leg, deep red and charred at the edges, on a matte black plate over thin onion rings with a lemon wedge, glowing embers, sparks and smoke rising behind it, 3/4 angle.

### S04 · lamb seekh kebab → `media/img/seekh.webp` (first frame of F04)
Two lamb seekh kebabs on long iron skewers resting diagonally on a slate board, grill marks and a sheen of ghee, a few red onion rings and a small mound of green mint chutney beside them, steam rising.

### S05 · paneer tikka → `media/img/paneer.webp` (first frame of F05)
A wooden skewer of paneer tikka on a round matte black plate: charred orange paneer cubes alternating with red onion, green capsicum and tomato, a lemon wedge and fresh mint leaves, steam curling up.

### S06 · dal makhani → `media/img/dal.webp` (first frame of F06)
Dal makhani in a small black clay pot, glossy dark lentils with a spiral of cream, a cube of melting butter and a coriander sprig on top, gentle steam, centred, slightly above eye level.

### S07 · garlic butter naan → `media/img/naan.webp` (first frame of F07)
A teardrop-shaped garlic butter naan on a dark round plate, leopard-spotted char blisters, chopped garlic and coriander, a pool of melting butter in the middle, steam rising, 3/4 angle.

### S08 · mango lassi → `media/img/lassi.webp` (first frame of F08)
A tall clear glass of thick mango lassi, a cap of whipped cream sprinkled with crushed pistachio and saffron strands, light condensation on the glass, centred, front view.

### S09 · the feast → `media/img/feast.webp` (menu row, share image)
A hero spread on a slate board: an open hammered copper handi of saffron dum biryani with its lid leaning against it and steam pouring out, a tandoori chicken leg, three seekh kebabs on skewers, a folded garlic naan and a small glass of mango lassi, arranged left to right with empty space above.

### S10 · embers → `media/img/embers.webp` (tandoor background)
Extreme close-up of lump charcoal in a tandoor, glowing orange embers between black coals and fine white ash, full frame, top-down, no background visible.

---

## B. Hero films ⚙️ (Veo 3 · Frames-to-Video)

Add to every prompt:
> Locked-off static camera, the dish stays centred, continuous with no cuts and no camera movement, constant lighting, slow weightless motion, every piece stays inside the frame.

### F01 · `biryani-rise` ⚙️ · first frame S01
The dough seal cracks and the copper lid lifts away, then the biryani rises out of the handi in a slow column: saffron and white basmati grains, bone-in chicken pieces, crisp fried onions, mint leaves, green cardamom, cloves and star anise, all floating upward and hanging in mid-air above the open handi.

### F02 · `butter-chicken` ⚙️ · first frame S02
A crown of makhani gravy splashes up out of the kadai, then chicken tikka pieces, cherry tomatoes, dried red chillies, cashews and cubes of butter float outward in a balanced ring around the splash.

### F03 · `tandoori` ⚙️ · first frame S03
A burst of red Kashmiri chilli powder blooms around the chicken leg, then onion rings, lemon wedges, coriander leaves and green chillies lift off the plate and orbit slowly around it, embers drifting.

### F04 · `seekh` ⚙️ · first frame S04
A single drop of ghee falls onto the kebab and sizzles, then mint leaves, green chillies, garlic cloves, onion rings and a splash of green chutney lift off the slate and float around the skewers.

### F05 · `paneer` ⚙️ · first frame S05
The paneer cubes, onion, capsicum and tomato slide off the skewer and float apart above the plate, a ribbon of orange tikka marinade swirling between them, mint and lemon drifting.

### F06 · `dal` ⚙️ · first frame S06
Cream splashes up from the pot in a crown, then black lentils, red kidney beans, butter cubes, red chillies and coriander fly outward and hang in the air above the clay pot.

### F07 · `naan` ⚙️ · first frame S07
Melted butter drips over the naan, then the naan tears slowly in two in mid-air, garlic cloves, chopped garlic, sesame and coriander floating out from the tear.

### F08 · `lassi` ⚙️ · first frame S08
A splash crown of mango lassi leaps from the glass, mango cubes, ice cubes, cardamom pods, pistachio and saffron strands floating out around it, droplets frozen in the light.

---

## C. Loops (Veo 3 · Text-to-Video)

### F09 · `spices`
Whole biryani spices float slowly through the light: green and black cardamom, cloves, cinnamon bark, star anise, bay leaves, mace and saffron strands, drifting and turning with thin wisps of smoke. Locked-off camera.

### F10 · `ingredients`
Slow motion: aged basmati grains, crisp fried onions, mint and coriander leaves, slit green chillies and cashews fall gently through the frame from above, tumbling and catching the rim light.

### F11 · `gravy-pour`
Slow motion: two streams pour from above, one of golden ghee and one of thick orange makhani gravy, twist around each other and land in a splash crown with droplets flying. Locked-off camera.

### F12 · `steam`
Soft wisps of white steam rise slowly from the bottom of frame and curl through a warm light beam, minimal, seamless loop, subtle.

### F13 · `storefront`
Night, a corner restaurant on a wet city street: tall glass windows glowing warm amber, the orange flicker of a tandoor fire visible inside, a few silhouetted people chatting outside, reflections on the wet pavement, light haze. Very slow push-in. No readable signage or text.
