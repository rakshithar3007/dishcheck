# DishCheck - Simulated Nutrition Methodology

**Status of every number in `dish_nutrition_dataset_completed.csv`: simulated estimate.**
Nothing here is restaurant-verified, laboratory-tested, clinically validated or medically accurate.
Labels used on every row: `source` = *AI-assisted standard recipe simulation*, `verification_status` = *simulated_estimate*, `calculation_status` = *simulated*.

## 1. Scope and menu source of truth
- 61 dishes = 14 core dishes in `seed.py` + 47 in `expanded_menu_data.py`. IDs are the slug IDs (e.g. `hyderabadi-chicken-dum-biryani`); they match the existing `dish_nutrition_dataset.csv` and `ingredients.csv` exactly. Names and IDs were not changed.
- `dishes.json` holds only 14 dishes with a different ID scheme (`DISH001`...) and slightly different names (e.g. "Hand-minced", "24-Hours Dal Makhani"). It was treated as reference only, not as the ID source.
- The `expanded_menu_data.py` docstring says "48 new / 62 total"; the actual list has 47 new / 61 total.
- No source code, database or application import was touched. All work was done on copies.

## 2. Method (per dish)
1. A standard Indian recipe was assumed for the dish (not the restaurant's real recipe, which is unknown).
2. Ingredients were assigned **as-added weights** for **one served portion** (not a batch).
3. A **cooking yield** (served weight / as-added weight) was applied per ingredient: e.g. raw chicken 0.72, goat 0.65, raw spinach 0.45, onion fried into gravy 0.55, tomato 0.5, raw urad dal 2.6 (absorbs water), hung curd 0.85. Cooked rice, boiled potato/peas/chickpeas/noodles and boiled eggs are entered **already in their cooked state** so raw and cooked weights are never mixed. Nutrients are conserved through cooking (no vitamin/fat-loss modelling).
4. Oil, ghee and butter amounts are what is **retained in the portion**, not the total pan or fryer oil.
5. Bone (bone-in chicken/goat) is listed as zero-nutrient weight so the serving size matches what is on the plate.
6. **Weight reconciliation:** served weights of all ingredients are summed; any shortfall to the stated serving size is filled with an explicit, labelled *balancing water* row (0 nutrients). Limits: dry dishes <= 8%, breads <= 12%, rice dishes <= 12%, desserts/beverage <= 20%, gravies <= 55% of serving. If ingredients *exceeded* the serving, the recipe was reduced (no hidden scaling). Max balancing water actually used: 28% (Old Delhi Butter Chicken gravy).
7. Final `serving_size_g` is the reconciled sum of served weights (so it can differ by a few grams from the nominal menu-note size).

## 3. Calculations
- Per ingredient: nutrient = as-added g x value per 100 g / 100 (calories, protein, total sugars, sodium).
- **Salt equivalent (g) = total sodium (mg) x 2.5 / 1000**, summed over *all* ingredients. Added table salt is entered as NaCl with **393.4 mg sodium per g**. Other sodium comes from soy sauce, ketchup, salted butter, cheese, baking powder, chaat masala, sauces, meats, milk, etc. Added salt supplies roughly 40-85% of sodium in savoury dishes; the remainder is intrinsic. This is why salt values are higher than the earlier estimates (which counted only added salt).
- **Sugar** = *total sugars*, never total carbohydrate. Added sugar/syrup is counted fully. Where the source type does not list total sugars (pulses, composite foods), a value marked `simulation assumption` is used (see `sugar_basis` column in the detail CSV).
- Rounding: calories to whole kcal, protein/sugar to 0.1 g, salt to 0.01 g, computed from unrounded sums.

## 4. Food composition sources - important honesty note
- Reference tables used as the *basis*: **USDA FoodData Central (SR Legacy)** for most ingredients (547 ingredient rows) and **IFCT 2017 (NIN)** for a few Indian items such as ghee, paneer, khoa, black gram, curry leaf (40 rows). 165 rows are explicit simulation assumptions and 3 rows are composites derived from this dataset's own recipes (brownie, vanilla ice cream).
- **The values were entered from the assistant's recollection of published USDA/IFCT figures, rounded. The tables were not queried record by record in this session, and no record ID (FDC ID / IFCT code) was looked up.** Therefore `reference_record_id` is always "not recorded (no ID claimed)" and no source ID is invented. A reviewer should spot-check the highest-impact ingredients (ghee, butter, cream, paneer, cashew, rice, chicken, goat, soy sauce, sugar) against the actual tables before relying on the data for anything beyond a demo.
- `match_type` in the detail CSV: **direct** = same food description (538 rows); **proxy** = nearest reasonable food (70 rows); **assumption** = simulation value, no table equivalent (147 rows).
- Examples of proxies/assumptions: indian "mutton" = goat meat; paneer (full-fat, restaurant-style) 280 kcal/100 g; hung curd; fried onions (birista); mascarpone; sponge fingers; gulkand; chaat masala (assumed ~22% salt); sambar, coconut/mint chutney and idli podi composites (including their salt); Indo-Chinese chilli sauce; khoa sugar (assumed lactose); ice-cream and brownie composites.

## 5. Dish-specific assumptions needing attention
- **Per-plate, not per-person:** starters described as "6-8 pieces, shareable for 2" are modelled per full plate. Per person is roughly half.
- **Serving sizes that deviate from the generic note** in the old CSV: Tandoori Roti 90 g (not 110), Aloo Kulcha 160 g, Cheese Naan 130 g, Brownie Sundae 190 g, Phirni ~200 g (the 280 ml note is shared with the lassi), Prawn Roast 280 g. The old note is preserved in `original_serving_size_note`.
- **Name/ID mismatches in the menu data:** `biscoff-baked-cheesecake` is named "Classic New York Baked Cheesecake" (modelled per the name, plain biscuit base); `french-butter-croissant-pastry` is named "Almond Chocolate Mille-Feuille Pastry" (modelled per the name); `malabar-prawn-moilee` is named "Malabar Prawn Roast" (modelled as a dry roast, not a coconut moilee). Please confirm the intended dishes.
- **"Mutton"** = goat (Indian usage). Lamb is used only for the Lamb Seekh (hand-minced trimmed shoulder, ~8% fat assumed; fat render-out is not separately modelled).
- Butter is assumed **salted** (643 mg sodium/100 g); cream = ~25% fat cooking cream; ghee used where the menu text mentions it.
- Wheat-dough seal on biryani handis is not eaten and is excluded. Saffron, vanilla, rose water, cardamom pods in trace amounts are omitted or folded into the spice blend.
- Sugar for South Indian dishes, biryanis (fried onion, hung curd), brownie sundae and paan ice cream is mostly (>60% of the sugar value) driven by assumption-basis ingredients, so their sugar values are the least certain.

## 6. Limitations
- Real restaurant recipes, oil quantities, portion weights and salt levels will differ, often substantially (+/-30% is realistic for calories; salt can vary more).
- Not suitable for medical, allergy, diabetic, renal or low-sodium decision-making.
- Cooking losses beyond water (fat render-out from meat, oil left in the pan, nutrient degradation) are not modelled.
- Only calories, protein, sugar and salt are provided. No fat, carbohydrate, fibre or micronutrients.
- Ingredient quantities are assumptions, and the values in the dataset are not independent of those assumptions.

## 7. Files
- `dish_nutrition_dataset_completed.csv` - 61 dishes, per portion. Kept from the old CSV: `dish_id`, `dish_name`, `category`, `ingredients` (menu text), old serving note as `original_serving_size_note`. Added: `serving_size_g`, `sodium_mg`, `ingredient_assumptions`, `calculation_notes`. Dropped: old `missing_information` (superseded by notes).
- `nutrition_calculation_details.csv` - 755 ingredient rows with quantities, yields, reference, per-100 g values and contributions.
- `validation_summary.md` - validation results.
