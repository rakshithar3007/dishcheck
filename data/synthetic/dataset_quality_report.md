# DishCheck AI Synthetic Dataset Quality Report

**Validation Status:** PASSED (0 errors)
**Data Origin:** `synthetic` (all records artificially generated; zero scraped/external data)

## Summary Counts
| Entity | Count | Target | Status |
|---|---:|---|---|
| Restaurants | 5 | 5 (Mysuru) | PASS |
| Menu Items | 85 | 75–100 | PASS |
| Reviews | 180 | 150–200 | PASS |
| Dish Evidence Records | 253 | Traceable claims | PASS |
| Evaluation Questions | 62 | >= 50 | PASS |
| Expected Answers | 62 | Matches questions | PASS |

## Integrity & Isolation Checks
- Unique Primary IDs & QR Identifiers: **PASS**
- Substring Evidence Traceability & Mentioned-Dish Consistency: **PASS**
- Strict Restaurant Isolation (0 Cross-Restaurant Leaks): **PASS**
- Manifest Statistics Consistency: **PASS**

## Breakdown by Restaurant
| Restaurant ID | Name | QR ID | Dishes | Reviews | Evidence | Eval Questions |
|---|---|---|---:|---:|---:|---:|
| `rest_chamundi_tiffin` | Chamundi Heritage Tiffin Room | `QR-MYS-CHAMUNDI-01` | 17 | 36 | 58 | 17 |
| `rest_kaveri_courtyard` | Kaveri Courtyard Kitchen | `QR-MYS-KAVERI-02` | 17 | 36 | 52 | 13 |
| `rest_wodeyar_dum` | Wodeyar Handi & Charcoal House | `QR-MYS-WODEYAR-03` | 17 | 36 | 48 | 12 |
| `rest_banyan_bistro` | Banyan Leaf Botanical Bistro | `QR-MYS-BANYAN-04` | 17 | 36 | 48 | 10 |
| `rest_nalpak_tandoor` | Nandi Arch Flame & Cafe | `QR-MYS-NANDI-05` | 17 | 36 | 47 | 10 |

## Distributions
- **Menu Categories:** `{"Breakfast": 20, "Starters": 15, "Main course": 16, "Rice and noodles": 14, "Desserts": 10, "Beverages": 10}`
- **Review Sentiments:** `{"positive": 119, "negative": 31, "mixed": 15, "neutral": 15}`
- **Evidence Types:** `{"texture": 46, "taste": 63, "freshness": 29, "quality": 20, "spice_level": 17, "portion_size": 14, "price_value": 13, "general_opinion": 30, "presentation": 10, "quantity": 11}`
- **Evaluation Question Types:** `{"answerable": 26, "conflicting_evidence": 10, "unanswerable": 14, "cross_restaurant": 12}`
