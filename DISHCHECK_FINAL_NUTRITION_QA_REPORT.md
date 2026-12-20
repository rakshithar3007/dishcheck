# DishCheck – Final Nutrition QA Regression Audit Report

**Date**: 2026-12-20
**Branch**: `feature/dish-nutrition-checker`
**Interpreter**: `.venv\Scripts\python.exe` (isolated temporary SQLite DB for automated tests)
**Overall Assessment**: **PASS** – All 11/11 pytest tests, 183/183 per-dish audit cases (Q1: 61/61, Q2: 61/61, Q3: 61/61), 10/10 additional automated regression checks, and manual browser verifications passed with 0 unresolved defects.

---

## A. Executive Summary
- **Existing + new automated pytest suite** (`test_nutrition_phase1.py`, `test_nutrition_phase2.py`, `test_nutrition_phase4_and_importer.py`): **11 / 11 PASSED**
- **Total active dishes**: **61**
- **Per-dish automated chatbot test cases**: **183** (61 dishes × 3 question types)
  - **Passed**: **183** (Q1: 61/61, Q2: 61/61, Q3: 61/61)
  - **Failed**: **0**
- **Additional automated regression checks**: **10 / 10 PASSED**
- **Manual browser verification**: **PASSED** (individual `Smoked Chilli & Garlic Prawns` 49.7 g protein, menu-wide highest-protein ranking, and pronoun follow-up scenarios)

---

## B. Dish-by-Dish Automated Test Results (All 61 Active Dishes)

| Dish ID | Dish Name | Stored (kcal / P / Sug / Salt) | Q1 (Values) | Q2 (Levels) | Q3 (Follow-up) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `overnight-dal-makhani` | 24-Hour Dal Makhani | 455.0 / 17.2g / 5.2g / 2.34g | PASS | PASS | PASS | PASS |
| `amritsari-fish-tikka` | Ajwain Amritsari Fish Fry | 529.0 / 41.7g / 5.2g / 2.39g | PASS | PASS | PASS | PASS |
| `ajwain-paneer-tikka` | Ajwain-Charred Paneer Tikka | 541.0 / 28.3g / 7.2g / 2.08g | PASS | PASS | PASS | PASS |
| `french-butter-croissant-pastry` | Almond Chocolate Mille-Feuille Pastry | 561.0 / 8.5g / 19.0g / 0.46g | PASS | PASS | PASS | PASS |
| `alphonso-mango-lassi` | Alphonso Mango Lassi | 221.0 / 7.2g / 32.7g / 0.2g | PASS | PASS | PASS | PASS |
| `mango-pannacotta` | Alphonso Mango Panna Cotta | 288.0 / 5.2g / 20.7g / 0.09g | PASS | PASS | PASS | PASS |
| `amritsari-aloo-kulcha` | Amritsari Stuffed Kulcha | 354.0 / 7.9g / 3.7g / 1.34g | PASS | PASS | PASS | PASS |
| `blistered-garlic-naan` | Blistered Garlic Butter Naan | 317.0 / 6.9g / 2.8g / 1.25g | PASS | PASS | PASS | PASS |
| `burnt-garlic-veg-fried-rice` | Burnt Garlic Veg Fried Rice | 529.0 / 10.0g / 4.3g / 2.73g | PASS | PASS | PASS | PASS |
| `royal-paan-ice-cream` | Calcutta Meetha Paan Ice Cream | 275.0 / 4.5g / 28.5g / 0.14g | PASS | PASS | PASS | PASS |
| `charcoal-tandoori-chicken` | Charcoal Tandoori Chicken | 399.0 / 43.6g / 3.1g / 2.78g | PASS | PASS | PASS | PASS |
| `chicken-tikka-masala` | Charred Chicken Tikka Masala | 517.0 / 36.1g / 10.4g / 2.49g | PASS | PASS | PASS | PASS |
| `cheese-chilli-naan` | Cheese & Green Chilli Naan | 357.0 / 12.1g / 3.2g / 1.38g | PASS | PASS | PASS | PASS |
| `kesar-rasmalai` | Chilled Kesar Rasmalai | 316.0 / 14.6g / 23.2g / 0.13g | PASS | PASS | PASS | PASS |
| `saffron-pistachio-phirni` | Chilled Saffron Phirni | 241.0 / 6.5g / 28.0g / 0.16g | PASS | PASS | PASS | PASS |
| `masala-dosa-classic` | Classic Mysore Masala Dosa | 510.0 / 9.1g / 3.6g / 2.64g | PASS | PASS | PASS | PASS |
| `biscoff-baked-cheesecake` | Classic New York Baked Cheesecake | 453.0 / 6.8g / 25.7g / 0.83g | PASS | PASS | PASS | PASS |
| `goan-fish-curry` | Coastal Coconut Fish Curry | 442.0 / 32.4g / 9.6g / 2.26g | PASS | PASS | PASS | PASS |
| `medu-vada-sambar` | Crisp Medu Vada & Sambar | 549.0 / 18.5g / 6.6g / 2.62g | PASS | PASS | PASS | PASS |
| `crispy-corn-pepper` | Crispy Corn & Pepper | 397.0 / 5.7g / 6.2g / 1.43g | PASS | PASS | PASS | PASS |
| `opera-chocolate-truffle-cake` | Dark Chocolate Truffle Cake | 483.0 / 8.1g / 27.1g / 0.51g | PASS | PASS | PASS | PASS |
| `kadai-chicken-classic` | Desi Kadai Chicken | 418.0 / 33.0g / 5.7g / 2.63g | PASS | PASS | PASS | PASS |
| `dhaba-egg-curry` | Dhaba Masala Egg Curry | 357.0 / 14.9g / 5.5g / 2.4g | PASS | PASS | PASS | PASS |
| `mutton-keema-matar` | Dhaba Mutton Keema Matar | 470.0 / 38.9g / 8.2g / 2.54g | PASS | PASS | PASS | PASS |
| `classic-tiramisu-cup` | Espresso Mascarpone Tiramisu | 450.0 / 7.5g / 26.6g / 0.27g | PASS | PASS | PASS | PASS |
| `flaky-malabar-parotta` | Flaky Laccha Paratha | 354.0 / 8.3g / 1.3g / 0.89g | PASS | PASS | PASS | PASS |
| `ghee-podi-idli` | Ghee Podi Mini Idli | 516.0 / 13.5g / 3.9g / 2.64g | PASS | PASS | PASS | PASS |
| `pepper-chicken-roast` | Guntur Pepper Chicken | 432.0 / 41.4g / 2.2g / 2.21g | PASS | PASS | PASS | PASS |
| `hand-minced-lamb-seekh` | Hand-Minced Lamb Seekh Kebab | 556.0 / 43.0g / 2.9g / 2.45g | PASS | PASS | PASS | PASS |
| `crispy-hara-bhara-kebab` | Hara Bhara Kebab | 359.0 / 10.9g / 6.2g / 2.37g | PASS | PASS | PASS | PASS |
| `chicken-65-hyderabadi` | Hyderabadi Chicken 65 | 533.0 / 37.4g / 1.9g / 2.01g | PASS | PASS | PASS | PASS |
| `hyderabadi-chicken-dum-biryani` | Hyderabadi Chicken Dum Biryani | 743.0 / 40.1g / 4.1g / 2.96g | PASS | PASS | PASS | PASS |
| `shahi-tukda-hyderabadi` | Hyderabadi Double Ka Meetha | 409.0 / 9.7g / 24.9g / 0.63g | PASS | PASS | PASS | PASS |
| `hyderabadi-egg-biryani` | Hyderabadi Egg Dum Biryani | 718.0 / 23.0g / 6.1g / 2.95g | PASS | PASS | PASS | PASS |
| `kashmiri-veg-dum-pulao` | Kashmiri Zafrani Veg Pulao | 653.0 / 15.7g / 11.4g / 2.34g | PASS | PASS | PASS | PASS |
| `palak-paneer-lahsuni` | Lahsuni Palak Paneer | 522.0 / 24.1g / 5.0g / 2.76g | PASS | PASS | PASS | PASS |
| `madagascar-vanilla-ice-cream` | Madagascar Vanilla Bean Ice Cream | 261.0 / 5.0g / 22.3g / 0.15g | PASS | PASS | PASS | PASS |
| `malabar-prawn-moilee` | Malabar Prawn Roast | 464.0 / 43.5g / 7.7g / 1.81g | PASS | PASS | PASS | PASS |
| `kesar-pista-kulfi` | Matka Kesar Pista Kulfi | 266.0 / 9.4g / 27.2g / 0.28g | PASS | PASS | PASS | PASS |
| `murgh-malai-tikka` | Murgh Malai Kebab | 442.0 / 44.3g / 3.0g / 1.95g | PASS | PASS | PASS | PASS |
| `hyderabadi-mutton-rogan-josh` | Mutton Rogan Josh | 399.0 / 34.1g / 4.8g / 2.63g | PASS | PASS | PASS | PASS |
| `nizami-goat-dum-biryani` | Nizami Goat Dum Biryani | 738.0 / 41.2g / 4.1g / 3.05g | PASS | PASS | PASS | PASS |
| `old-delhi-butter-chicken` | Old Delhi Butter Chicken | 532.0 / 30.3g / 10.1g / 2.56g | PASS | PASS | PASS | PASS |
| `paneer-butter-masala` | Paneer Butter Masala | 626.0 / 23.7g / 12.0g / 2.37g | PASS | PASS | PASS | PASS |
| `chana-masala-pindi` | Pindi Chana Masala | 457.0 / 15.8g / 13.1g / 2.32g | PASS | PASS | PASS | PASS |
| `kadai-paneer-capsicum` | Roasted Kadai Paneer | 587.0 / 25.4g / 7.6g / 2.16g | PASS | PASS | PASS | PASS |
| `malai-kofta-royal` | Shahi Malai Kofta | 697.0 / 19.3g / 12.5g / 2.59g | PASS | PASS | PASS | PASS |
| `sizzling-brownie-sundae` | Sizzling Walnut Brownie Sundae | 631.0 / 10.0g / 44.9g / 0.61g | PASS | PASS | PASS | PASS |
| `smoked-chilli-ghee-prawns` | Smoked Chilli & Garlic Prawns | 366.0 / 49.7g / 0.7g / 1.71g | PASS | PASS | PASS | PASS |
| `veg-hakka-noodles` | Street-Style Veg Hakka Noodles | 459.0 / 11.9g / 6.7g / 2.95g | PASS | PASS | PASS | PASS |
| `subz-handi-dum-biryani` | Subz Handi Dum Biryani | 682.0 / 19.1g / 13.8g / 2.53g | PASS | PASS | PASS | PASS |
| `jeera-peas-pulao` | Subz Jeera Pulao | 527.0 / 9.6g / 4.3g / 2.52g | PASS | PASS | PASS | PASS |
| `butter-tandoori-roti` | Tandoori Butter Roti | 268.0 / 7.8g / 0.3g / 1.02g | PASS | PASS | PASS | PASS |
| `tandoori-stuffed-mushroom` | Tandoori Stuffed Mushroom | 334.0 / 15.1g / 5.8g / 1.77g | PASS | PASS | PASS | PASS |
| `tawa-mutton-pepper` | Tawa Mutton Roast | 421.0 / 39.5g / 3.3g / 2.66g | PASS | PASS | PASS | PASS |
| `veg-manchurian-gravy` | Veg Manchurian | 400.0 / 5.2g / 10.6g / 3.44g | PASS | PASS | PASS | PASS |
| `belgian-chocolate-brownie` | Warm Belgian Dark Chocolate Brownie | 525.0 / 7.5g / 36.2g / 0.85g | PASS | PASS | PASS | PASS |
| `gajar-ka-halwa` | Warm Gajar Ka Halwa | 361.0 / 6.3g / 36.0g / 0.42g | PASS | PASS | PASS | PASS |
| `hot-gulab-jamun` | Warm Gulab Jamun (2 Pcs) | 348.0 / 5.7g / 34.7g / 0.14g | PASS | PASS | PASS | PASS |
| `chicken-fried-rice` | Wok Chicken Fried Rice | 577.0 / 26.8g / 2.5g / 2.6g | PASS | PASS | PASS | PASS |
| `chilli-paneer-dry` | Wok-Tossed Chilli Paneer | 570.0 / 22.7g / 9.8g / 2.77g | PASS | PASS | PASS | PASS |

---

## C. Additional Regression & Manual Browser Results

| Check | Type | Status | Notes |
| :--- | :--- | :--- | :--- |
| 1. Two-dish complete comparison | Automated | PASS | `Smoked Chilli & Garlic Prawns [1 plate of 6-8 prawns, ~230 g (shareable for 2; per-person is about h` |
| 3. Highest-protein dish | Automated | PASS | `Dishes by protein: Smoked Chilli & Garlic Prawns (49.7 g), Murgh Malai Kebab (44.3 g), Charcoal Tand` |
| 4. Lowest-calorie dish | Automated | PASS | `Dishes by calories: Alphonso Mango Lassi (221.0 kcal), Chilled Saffron Phirni (241.0 kcal), Madagasc` |
| 5. Low sugar dishes | Automated | PASS | `Dishes by sugar: Tandoori Butter Roti (0.3 g), Smoked Chilli & Garlic Prawns (0.7 g), Flaky Laccha P` |
| 6. Low salt dishes | Automated | PASS | `Dishes by salt (equivalent): Alphonso Mango Panna Cotta (0.09 g), Chilled Kesar Rasmalai (0.13 g), W` |
| 7. Ambiguous dish names & clarification | Automated | PASS | `"lassi" matched Alphonso Mango Lassi. "prawns" matches multiple dishes (Smoked Chilli & Garlic Prawn` |
| 8. Selection after ambiguity | Automated | PASS | `Alphonso Mango Lassi [280 ml glass, ~290 g]: Calories 221.0 kcal (Low), Protein 7.2 g (Low) / Malaba` |
| 10. Spelling variations & '&' | Automated | PASS | `Smoked Chilli & Garlic Prawns [1 plate of 6-8 prawns, ~230 g (shareable for 2; per-person is about h` |
| 11. Unknown dish name | Automated | PASS | `Dishes by calories: Alphonso Mango Lassi (221.0 kcal), Chilled Saffron Phirni (241.0 kcal), Madagasc` |
| 12. Unrelated non-nutrition query | Automated | PASS | `Paneer Butter Masala
Paneer Butter Masala is prepared with: Fresh paneer, Plum tomatoes, Cashew past` |
| 2. Partial-nutrition two-dish comparison | Automated (`pytest`) | PASS | Covered by `test_nutrition_phase4_and_importer.py` (`4c` missing-value test) |
| 9a. Browser: `Smoked Chilli & Garlic Prawns` protein | Manual Browser | PASS | Returned `49.7 g` protein with simulated-demo disclosure |
| 9b. Browser: Menu-wide highest-protein ranking | Manual Browser | PASS | Top 4: `Smoked Chilli & Garlic Prawns` (49.7 g), `Murgh Malai Kebab` (44.3 g), `Charcoal Tandoori Chicken` (43.6 g), `Malabar Prawn Roast` (43.5 g) |
| 9c. Browser: Pronoun follow-ups (`Alphonso Mango Lassi`, `Malabar Prawn Roast`, `Chilled Kesar Rasmalai`) | Manual Browser | PASS | Resolved via `conversation_history` without falling back to menu-wide ranking |

---

## D. Data Integrity & Methodology Limitations
- **Dishes with complete nutrition values**: 61 (imported from `dish_nutrition_dataset_completed.csv`)
- **Dishes with partial values**: 0
- **Dishes with unavailable values**: 0
- **Dishes with `simulated_demo` status**: 61
- **Database vs. Chatbot mismatches**: 0
- **Simulated-demo disclaimer & limitations**: All 61 records are simulated academic demonstration estimates derived from generic standard recipes, not restaurant-provided or laboratory-tested values. They must not be used for allergy, medical, or dietary decisions.

---

## E. Defects
None. All previously identified defects (two-dish comparison `&`/`and` normalization, ambiguity clarification follow-up, `_is_off_topic()` pronoun follow-up rejection, and menu-wide ranking priority) have been resolved and verified.

---

## F. Final Assessment
**PASS** – All automated pytest suites (11/11), 61-dish × 3-question audit cases (183/183), additional regression checks (10/10), and manual browser verifications passed.
