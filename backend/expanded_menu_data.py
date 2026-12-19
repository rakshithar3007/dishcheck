"""Expanded 48-dish demonstration menu dataset for SAFFRON & SPICE (62 total dishes).

Distribution added on top of the 14 core dishes:
- Vegetarian savory (Starters, South Indian, North Indian, Indo-Chinese, Rice & Noodles, Breads, Main Course): 19 new + 7 existing = 26 Vegetarian dishes
- Non-Vegetarian (Chicken Starters, Chicken Mains, Mutton, Fish, Seafood, Egg): 14 new + 6 existing = 20 Non-Vegetarian dishes
- Desserts (Indian Sweets, Cakes, Ice Creams, Brownies, Pastries, Puddings): 14 new + 1 existing Phirni = 15 Desserts (+ Mango Lassi beverage = 62 total)

All prices and descriptions are clearly demonstration menu data; allergen fields list
known ingredients only without unverified safety claims.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

_EXPANDED_IMG_DIR = Path(__file__).resolve().parent.parent / "public" / "images" / "dishes" / "expanded"
EXPANDED_IMAGE_MAP: dict[str, str] = {}

EXPANDED_CATEGORIES = [
    {
        "name": "South Indian",
        "description": "Crisp fermented dosas, steamed idlis, and spiced South Indian specialties.",
        "image_url": "public/images/dishes/expanded/masala-dosa-classic.webp",
    },
    {
        "name": "Indo-Chinese",
        "description": "Wok-tossed chilli paneer, crispy manchurian, and aromatic hakka dishes.",
        "image_url": "public/images/dishes/expanded/chilli-paneer-dry.webp",
    },
    {
        "name": "Rice & Noodles",
        "description": "Fragrant jeera pulaos, wok-fried rice, and hand-tossed noodles.",
        "image_url": "public/images/dishes/expanded/burnt-garlic-veg-fried-rice.webp",
    },
    {
        "name": "Seafood & Egg",
        "description": "Coastal fish curries, pepper tawa fillets, and spiced egg masalas.",
        "image_url": "public/images/dishes/expanded/goan-fish-curry.webp",
    },
    {
        "name": "Desserts",
        "description": "Artisanal cakes, warm brownies, chilled ice creams, pastries, and classic Indian sweets.",
        "image_url": "public/images/dishes/expanded/hot-gulab-jamun.webp",
    },
]


def _dish(
    did: str,
    name: str,
    category: str,
    short_desc: str,
    price: str,
    image_url: str,
    is_veg: bool,
    spice_level: str,
    prep_method: str,
    prep_time: str,
    ingredients: list[str],
    allergens: list[str],
    is_available: bool = True,
    is_featured: bool = False,
    dietary_suitability: list[str] | None = None,
) -> dict:
    diet = dietary_suitability or (["Vegetarian"] if is_veg else ["Non-Vegetarian"])
    blob = " ".join(list(ingredients or []) + list(allergens or [])).lower()
    has_meat = any(k in blob for k in ("chicken", "mutton", "lamb", "goat", "beef", "pork", "fish", "prawn", "shrimp", "seafood", "meat", "broth", "stock"))
    has_egg = any(k in blob for k in ("egg", "eggs"))
    if has_meat:
        diet_class = "non_vegetarian"
        effective_veg = False
    elif has_egg:
        diet_class = "eggetarian"
        effective_veg = False
        if not dietary_suitability:
            diet = ["Eggetarian"]
    elif is_veg:
        diet_class = "vegan" if any("vegan" in d.lower() for d in diet) else "vegetarian"
        effective_veg = True
    else:
        diet_class = "non_vegetarian"
        effective_veg = False
    dedicated = _EXPANDED_IMG_DIR / f"{did}.webp"
    resolved_image = f"public/images/dishes/expanded/{did}.webp" if dedicated.exists() else image_url
    EXPANDED_IMAGE_MAP[did] = resolved_image
    return {
        "id": did,
        "name": name,
        "category": category,
        "short_desc": short_desc,
        "detailed_desc": f"{short_desc} Prepared fresh in the SAFFRON & SPICE kitchen ({prep_method}).",
        "price": Decimal(price),
        "image_url": resolved_image,
        "hero_clip_slug": None,
        "is_veg": effective_veg,
        "dietary_classification": diet_class,
        "is_available": is_available,
        "is_featured": is_featured,
        "spice_level": spice_level,
        "prep_time": prep_time,
        "prep_method": prep_method,
        "ingredients": ingredients,
        "allergens": allergens,
        "dietary_suitability": diet,
    }


EXPANDED_DISHES = [
    # --- VEGETARIAN (19 new + 7 existing savory = 26 Vegetarian dishes) ---
    _dish("crispy-hara-bhara-kebab", "Hara Bhara Kebab", "Starters",
          "Pan-seared spinach, green pea, and spiced potato medallions with mint chutney.",
          "240.00", "public/images/dishes/expanded/crispy-hara-bhara-kebab.webp", True, "Mild",
          "Tawa-seared medallions", "~14 min", ["Spinach", "Green peas", "Potato", "Ginger", "Coriander", "Cashew"], ["Tree nuts (cashew)", "Dairy (ghee)"]),
    _dish("tandoori-stuffed-mushroom", "Tandoori Stuffed Mushroom", "Starters",
          "Button mushrooms stuffed with spiced paneer and herbs, roasted over charcoal.",
          "290.00", "public/images/dishes/expanded/tandoori-stuffed-mushroom.webp", True, "Medium",
          "Charcoal tandoor skewer", "~16 min", ["Button mushrooms", "Paneer", "Hung yoghurt", "Yellow chilli", "Kasoori methi"], ["Dairy (paneer, yoghurt)"]),
    _dish("crispy-corn-pepper", "Crispy Corn & Pepper", "Starters",
          "Golden-fried sweet corn kernels tossed with cracked pepper, spring onion, and lime.",
          "220.00", "public/images/dishes/expanded/crispy-corn-pepper.webp", True, "Mild-Medium",
          "High-flame wok toss", "~12 min", ["Sweet corn", "Cornflour", "Spring onion", "Cracked black pepper", "Lime"], ["Gluten (trace cornflour batter)"]),
    _dish("masala-dosa-classic", "Classic Mysore Masala Dosa", "South Indian",
          "Crisp fermented rice-lentil crepe layered with spiced potato masala, coconut chutney, and sambar.",
          "190.00", "public/images/dishes/expanded/masala-dosa-classic.webp", True, "Medium",
          "Cast-iron griddle roast", "~12 min", ["Fermented rice batter", "Urad dal", "Potato", "Mustard seeds", "Curry leaves", "Ghee"], ["Dairy (ghee)", "Mustard"]),
    _dish("ghee-podi-idli", "Ghee Podi Mini Idli", "South Indian",
          "Steamed rice cakes tossed in roasted lentil-chilli gun-powder spice and clarified butter.",
          "170.00", "public/images/dishes/expanded/ghee-podi-idli.webp", True, "Medium-Hot",
          "Steamed & ghee-tossed", "~10 min", ["Steamed rice cakes", "Roasted lentil podi", "Clarified butter", "Curry leaves"], ["Dairy (ghee)"]),
    _dish("medu-vada-sambar", "Crisp Medu Vada & Sambar", "South Indian",
          "Crunchy urad-dal lentil doughnuts served with piping hot drumstick sambar and coconut chutney.",
          "160.00", "public/images/dishes/expanded/medu-vada-sambar.webp", True, "Mild",
          "Crisp lentil fry", "~12 min", ["Urad dal", "Black peppercorns", "Ginger", "Curry leaves", "Tamarind sambar"], ["Mustard (tempering)"]),
    _dish("paneer-butter-masala", "Paneer Butter Masala", "Main Course",
          "Soft cottage cheese cubes simmered in rich tomato-cashew makhani gravy with butter and kasoori methi.",
          "360.00", "public/images/dishes/expanded/paneer-butter-masala.webp", True, "Mild",
          "Slow-reduced makhani simmer", "~16 min", ["Fresh paneer", "Plum tomatoes", "Cashew paste", "Butter", "Cream", "Kasoori methi"], ["Dairy (paneer, butter, cream)", "Tree nuts (cashew)"], is_featured=True),
    _dish("palak-paneer-lahsuni", "Lahsuni Palak Paneer", "Main Course",
          "Velvety baby spinach puree tempered with golden roasted garlic and soft paneer cubes.",
          "340.00", "public/images/dishes/expanded/palak-paneer-lahsuni.webp", True, "Mild",
          "Slow simmer & garlic tadka", "~15 min", ["Baby spinach", "Fresh paneer", "Roasted garlic", "Cumin", "Cream"], ["Dairy (paneer, cream)"]),
    _dish("malai-kofta-royal", "Shahi Malai Kofta", "Main Course",
          "Melt-in-mouth paneer and potato dumplings in saffron-cardamom cashew cream gravy.",
          "370.00", "public/images/dishes/expanded/malai-kofta-royal.webp", True, "Mild",
          "Hand-rolled & gently simmered", "~18 min", ["Paneer", "Potato", "Cashew", "Almond", "Fresh cream", "Saffron"], ["Dairy (paneer, cream)", "Tree nuts (cashew, almond)"]),
    _dish("chana-masala-pindi", "Pindi Chana Masala", "Main Course",
          "Slow-braised Kabuli chickpeas finished with roasted cumin, dry mango powder, and ginger juliennes.",
          "260.00", "public/images/dishes/expanded/chana-masala-pindi.webp", True, "Medium",
          "Iron kadai slow braise", "~15 min", ["Chickpeas", "Onion", "Tomato", "Anardana", "Amchoor", "Ginger"], []),
    _dish("chilli-paneer-dry", "Wok-Tossed Chilli Paneer", "Indo-Chinese",
          "Crisp-seared paneer cubes tossed with bell peppers, garlic, soy, and green chilli sauce.",
          "310.00", "public/images/dishes/expanded/chilli-paneer-dry.webp", True, "Medium-Hot",
          "High-flame wok sear", "~14 min", ["Paneer", "Bell peppers", "Garlic", "Dark soy", "Green chillies", "Spring onion"], ["Dairy (paneer)", "Soy", "Gluten (soy/batter)"]),
    _dish("veg-manchurian-gravy", "Veg Manchurian", "Indo-Chinese",
          "Crisp mixed-vegetable dumplings simmered in savoury ginger-garlic soy glaze.",
          "270.00", "public/images/dishes/expanded/veg-manchurian-gravy.webp", True, "Medium",
          "Crisp fry & wok glaze", "~15 min", ["Cabbage", "Carrot", "French beans", "Garlic", "Soy sauce", "Coriander"], ["Soy", "Gluten (wheat flour, soy)"]),
    _dish("veg-hakka-noodles", "Street-Style Veg Hakka Noodles", "Rice & Noodles",
          "Springy wheat noodles wok-tossed with julienned cabbage, carrots, capsicum, and toasted sesame.",
          "240.00", "public/images/dishes/expanded/veg-hakka-noodles.webp", True, "Mild-Medium",
          "Smoky wok toss", "~12 min", ["Wheat noodles", "Cabbage", "Carrot", "Capsicum", "Soy sauce", "White pepper"], ["Gluten (wheat noodles)", "Soy", "Sesame"]),
    _dish("burnt-garlic-veg-fried-rice", "Burnt Garlic Veg Fried Rice", "Rice & Noodles",
          "Long-grain rice stir-fried on high heat with crisp golden garlic chips and seasonal vegetables.",
          "230.00", "public/images/dishes/expanded/burnt-garlic-veg-fried-rice.webp", True, "Mild",
          "High-flame wok toss", "~12 min", ["Long-grain rice", "Crispy garlic", "French beans", "Carrot", "Spring onion"], ["Soy"]),
    _dish("jeera-peas-pulao", "Subz Jeera Pulao", "Rice & Noodles",
          "Fragrant aged basmati rice tempered with whole cumin seeds, bay leaf, and sweet green peas.",
          "210.00", "public/images/dishes/expanded/jeera-peas-pulao.webp", True, "Mild",
          "Steamed & ghee-tempered", "~14 min", ["Aged basmati rice", "Cumin seeds", "Green peas", "Ghee", "Bay leaf"], ["Dairy (ghee)"]),
    _dish("butter-tandoori-roti", "Tandoori Butter Roti", "Breads & Naan",
          "Whole-wheat flatbread baked crisp in the clay tandoor and brushed with melted butter.",
          "55.00", "public/images/dishes/expanded/butter-tandoori-roti.webp", True, "Mild",
          "Clay tandoor wall bake", "~6 min", ["Whole wheat flour", "Water", "Salt", "Butter"], ["Gluten (wheat)", "Dairy (butter)"]),
    _dish("amritsari-aloo-kulcha", "Amritsari Stuffed Kulcha", "Breads & Naan",
          "Flaky tandoor flatbread stuffed with spiced mashed potato, coriander, and pomegranate seeds.",
          "130.00", "public/images/dishes/expanded/amritsari-aloo-kulcha.webp", True, "Mild-Medium",
          "Clay tandoor bake", "~10 min", ["Refined flour", "Spiced potato", "Coriander", "Anardana", "Butter"], ["Gluten (wheat)", "Dairy (butter)"]),
    _dish("cheese-chilli-naan", "Cheese & Green Chilli Naan", "Breads & Naan",
          "Soft fermented naan stuffed with melted cheddar-mozzarella and mild green chillies.",
          "145.00", "public/images/dishes/expanded/cheese-chilli-naan.webp", True, "Medium",
          "Clay tandoor bake", "~9 min", ["Fermented wheat dough", "Cheddar", "Mozzarella", "Green chillies", "Butter"], ["Gluten (wheat)", "Dairy (cheese, butter)"]),
    _dish("kashmiri-veg-dum-pulao", "Kashmiri Zafrani Veg Pulao", "Rice & Noodles",
          "Saffron-kissed basmati layered with roasted dry fruits, paneer, and caramelized onions.",
          "320.00", "public/images/dishes/expanded/kashmiri-veg-dum-pulao.webp", True, "Mild",
          "Slow saffron dum", "~18 min", ["Basmati rice", "Saffron", "Raisins", "Almonds", "Cashews", "Paneer"], ["Dairy (paneer, ghee)", "Tree nuts (almond, cashew)"], is_available=False),

    # --- NON-VEGETARIAN (14 new + 6 existing = 20 Non-Vegetarian dishes) ---
    _dish("chicken-65-hyderabadi", "Hyderabadi Chicken 65", "Starters",
          "Crisp spiced boneless chicken tossed with curry leaves, garlic, and tangy yoghurt glaze.",
          "340.00", "public/images/dishes/expanded/chicken-65-hyderabadi.webp", False, "Hot",
          "Crisp fry & curry-leaf tempering", "~15 min", ["Boneless chicken", "Curry leaves", "Garlic", "Yoghurt", "Red chilli"], ["Dairy (yoghurt)", "Mustard"]),
    _dish("murgh-malai-tikka", "Murgh Malai Kebab", "Starters",
          "Creamy cardamom and cheese-marinated chicken morsels grilled tender over gentle charcoal.",
          "380.00", "public/images/dishes/expanded/murgh-malai-tikka.webp", False, "Mild",
          "Charcoal skewer grill", "~16 min", ["Chicken breast", "Fresh cream", "Processed cheese", "White pepper", "Green cardamom"], ["Dairy (cream, cheese)"]),
    _dish("pepper-chicken-roast", "Guntur Pepper Chicken", "Starters",
          "Succulent pan-roasted chicken coated in freshly crushed Tellicherry black pepper and shallots.",
          "360.00", "public/images/dishes/expanded/pepper-chicken-roast.webp", False, "Hot",
          "Slow iron-skillet roast", "~16 min", ["Chicken thigh", "Tellicherry black pepper", "Shallots", "Curry leaves", "Ghee"], ["Dairy (ghee)"]),
    _dish("chicken-tikka-masala", "Charred Chicken Tikka Masala", "Main Course",
          "Smoky tandoori chicken tikka folded into spiced onion-tomato masala with cream.",
          "440.00", "public/images/dishes/expanded/chicken-tikka-masala.webp", False, "Medium",
          "Tandoor sear & kadai simmer", "~18 min", ["Chicken tikka", "Onion", "Tomato", "Ginger-garlic", "Cream", "Garam masala"], ["Dairy (yoghurt, cream)"]),
    _dish("kadai-chicken-classic", "Desi Kadai Chicken", "Main Course",
          "Bone-in chicken sautéed with crisp capsicum, crushed coriander seeds, and roasted whole spices.",
          "420.00", "public/images/dishes/expanded/kadai-chicken-classic.webp", False, "Medium-Hot",
          "Iron kadai toss", "~18 min", ["Chicken cuts", "Bell peppers", "Coriander seeds", "Dry red chillies", "Tomato"], ["Dairy (ghee)"]),
    _dish("hyderabadi-mutton-rogan-josh", "Mutton Rogan Josh", "Main Course",
          "Tender slow-braised lamb shoulder in Kashmiri red chilli, fennel, and saffron-infused jus.",
          "540.00", "public/images/dishes/expanded/hyderabadi-mutton-rogan-josh.webp", False, "Medium",
          "Slow braised copper pot", "~25 min", ["Lamb shoulder", "Kashmiri chilli", "Fennel powder", "Hung curd", "Saffron"], ["Dairy (yoghurt, ghee)"]),
    _dish("mutton-keema-matar", "Dhaba Mutton Keema Matar", "Main Course",
          "Hand-minced goat simmered with sweet green peas, whole spices, and toasted pav-bhaji masala.",
          "490.00", "public/images/dishes/expanded/mutton-keema-matar.webp", False, "Medium-Hot",
          "Slow skillet simmer", "~20 min", ["Minced mutton", "Green peas", "Onion", "Ginger", "Cloves", "Cinnamon"], ["Dairy (ghee)"]),
    _dish("tawa-mutton-pepper", "Tawa Mutton Roast", "Main Course",
          "Boneless mutton morsels seared on a hot iron tawa with caramelised onions and black pepper.",
          "530.00", "public/images/dishes/expanded/tawa-mutton-pepper.webp", False, "Hot",
          "Cast-iron tawa roast", "~22 min", ["Boneless mutton", "Shallots", "Black pepper", "Curry leaves", "Ghee"], ["Dairy (ghee)"]),
    _dish("amritsari-fish-tikka", "Ajwain Amritsari Fish Fry", "Seafood & Egg",
          "Crisp carom-spiced river sole fillets coated in light gram-flour batter with mint chutney.",
          "430.00", "public/images/dishes/expanded/amritsari-fish-tikka.webp", False, "Medium",
          "Crisp batter fry", "~14 min", ["River sole fillet", "Gram flour", "Carom seeds", "Lemon", "Ginger-garlic"], ["Fish"]),
    _dish("goan-fish-curry", "Coastal Coconut Fish Curry", "Seafood & Egg",
          "Fresh sea bass simmered in creamy roasted coconut, Kashmiri chilli, and tamarind gravy.",
          "480.00", "public/images/dishes/expanded/goan-fish-curry.webp", False, "Medium",
          "Clay-pot coastal simmer", "~18 min", ["Sea bass", "Coconut milk", "Tamarind", "Kashmiri chilli", "Curry leaves"], ["Fish", "Mustard"]),
    _dish("malabar-prawn-moilee", "Malabar Prawn Roast", "Seafood & Egg",
          "Juicy king prawns slow-cooked with shallots, coconut oil, curry leaves, and cracked pepper.",
          "520.00", "public/images/dishes/expanded/malabar-prawn-moilee.webp", False, "Medium-Hot",
          "Slow pan roast", "~16 min", ["King prawns", "Coconut oil", "Shallots", "Curry leaves", "Black pepper"], ["Crustacean shellfish (prawns)"]),
    _dish("dhaba-egg-curry", "Dhaba Masala Egg Curry", "Seafood & Egg",
          "Golden pan-seared boiled eggs simmered in rustic spiced onion-tomato gravy.",
          "240.00", "public/images/dishes/expanded/dhaba-egg-curry.webp", False, "Medium",
          "Pan-seared & gravy simmer", "~14 min", ["Farm eggs", "Onion", "Tomato", "Cumin", "Coriander", "Turmeric"], ["Eggs"]),
    _dish("hyderabadi-egg-biryani", "Hyderabadi Egg Dum Biryani", "Biryani",
          "Saffron basmati rice layered with masala-coated eggs, fried onions, and mint.",
          "310.00", "public/images/dishes/expanded/hyderabadi-egg-biryani.webp", False, "Medium",
          "Dough-sealed dum", "~18 min", ["Aged basmati rice", "Eggs", "Fried onions", "Saffron milk", "Mint"], ["Eggs", "Dairy (ghee, milk)"]),
    _dish("chicken-fried-rice", "Wok Chicken Fried Rice", "Rice & Noodles",
          "High-flame wok-tossed rice with diced roast chicken, scrambled egg, and spring onion.",
          "290.00", "public/images/dishes/expanded/chicken-fried-rice.webp", False, "Mild-Medium",
          "High-flame wok toss", "~12 min", ["Jasmine/basmati rice", "Chicken", "Egg", "Soy sauce", "Spring onion"], ["Eggs", "Soy"]),

    # --- DESSERTS (14 new + 1 existing Saffron Phirni = 15 Desserts) ---
    _dish("hot-gulab-jamun", "Warm Gulab Jamun (2 Pcs)", "Desserts",
          "Soft khoya milk-solid dumplings steeped in warm cardamom and rosewater sugar syrup.",
          "150.00", "public/images/dishes/expanded/hot-gulab-jamun.webp", True, "Mild",
          "Slow ghee fry & syrup soak", "~10 min", ["Khoya milk solids", "Green cardamom", "Rosewater", "Sugar syrup", "Pistachio"], ["Dairy (milk solids, ghee)", "Tree nuts (pistachio)"]),
    _dish("kesar-rasmalai", "Chilled Kesar Rasmalai", "Desserts",
          "Delicate cottage-cheese patties soaked in saffron-cardamom thickened milk with slivered almonds.",
          "190.00", "public/images/dishes/expanded/kesar-rasmalai.webp", True, "Mild",
          "Chilled saffron milk soak", "Chilled ahead", ["Chhena (cottage cheese)", "Reduced milk", "Saffron", "Almonds", "Pistachios"], ["Dairy (milk)", "Tree nuts (almonds, pistachios)"], is_featured=True),
    _dish("shahi-tukda-hyderabadi", "Hyderabadi Double Ka Meetha", "Desserts",
          "Ghee-toasted brioche soaked in saffron rabri and topped with roasted cashews and pistachios.",
          "210.00", "public/images/dishes/expanded/shahi-tukda-hyderabadi.webp", True, "Mild",
          "Crisp ghee toast & rabri soak", "~10 min", ["Brioche bread", "Saffron rabri", "Ghee", "Cashews", "Pistachios"], ["Dairy (milk, ghee)", "Gluten (wheat bread)", "Tree nuts (cashew, pistachio)"]),
    _dish("gajar-ka-halwa", "Warm Gajar Ka Halwa", "Desserts",
          "Winter red carrots slow-cooked in whole milk, clarified butter, and khoya with toasted nuts.",
          "185.00", "public/images/dishes/expanded/gajar-ka-halwa.webp", True, "Mild",
          "Slow copper-kadai reduction", "~12 min", ["Red carrots", "Whole milk", "Clarified butter", "Khoya", "Almonds", "Cashews"], ["Dairy (milk, ghee)", "Tree nuts (almond, cashew)"]),
    _dish("belgian-chocolate-brownie", "Warm Belgian Dark Chocolate Brownie", "Desserts",
          "Fudgy 70% dark chocolate brownie served warm with drizzled Belgian chocolate ganache.",
          "220.00", "public/images/dishes/expanded/belgian-chocolate-brownie.webp", False, "Mild",
          "Oven baked & warmed to order", "~8 min", ["70% dark chocolate", "Butter", "Cocoa", "Wheat flour", "Cane sugar", "Eggs"], ["Dairy (butter, cream)", "Gluten (wheat)", "Eggs"], dietary_suitability=["Eggetarian"]),
    _dish("sizzling-brownie-sundae", "Sizzling Walnut Brownie Sundae", "Desserts",
          "Hot chocolate walnut brownie on a cast-iron platter topped with vanilla bean ice cream.",
          "280.00", "public/images/dishes/expanded/sizzling-brownie-sundae.webp", False, "Mild",
          "Cast-iron sizzle service", "~10 min", ["Chocolate brownie", "Walnuts", "Vanilla ice cream", "Hot fudge", "Eggs"], ["Dairy (milk, butter)", "Gluten (wheat)", "Tree nuts (walnuts)", "Eggs"], dietary_suitability=["Eggetarian"]),
    _dish("opera-chocolate-truffle-cake", "Dark Chocolate Truffle Cake", "Desserts",
          "Moist multi-layer cocoa sponge layered with silky Belgian dark-chocolate truffle frosting.",
          "240.00", "public/images/dishes/expanded/opera-chocolate-truffle-cake.webp", True, "Mild",
          "Chilled pastry slice", "Ready to serve", ["Cocoa sponge", "Dark chocolate ganache", "Fresh cream", "Butter"], ["Dairy (cream, butter)", "Gluten (wheat)"]),
    _dish("biscoff-baked-cheesecake", "Classic New York Baked Cheesecake", "Desserts",
          "Velvety baked cream-cheese slice on a buttery biscuit crust with berry compote.",
          "275.00", "public/images/dishes/expanded/biscoff-baked-cheesecake.webp", True, "Mild",
          "Slow water-bath bake", "Chilled ahead", ["Cream cheese", "Heavy cream", "Vanilla bean", "Digestive biscuit", "Berry compote"], ["Dairy (cream cheese, butter)", "Gluten (biscuit crust)"]),
    _dish("madagascar-vanilla-ice-cream", "Madagascar Vanilla Bean Ice Cream", "Desserts",
          "Two generous scoops of house-churned creamy vanilla bean gelato.",
          "140.00", "public/images/dishes/expanded/madagascar-vanilla-ice-cream.webp", True, "Mild",
          "Small-batch chilled churn", "Ready to serve", ["Whole milk", "Fresh cream", "Madagascar vanilla bean", "Sugar"], ["Dairy (milk, cream)"]),
    _dish("kesar-pista-kulfi", "Matka Kesar Pista Kulfi", "Desserts",
          "Dense traditional slow-reduced saffron and roasted pistachio kulfi served in an earthen pot.",
          "175.00", "public/images/dishes/expanded/kesar-pista-kulfi.webp", True, "Mild",
          "Earthen-pot slow freeze", "Frozen", ["Reduced milk", "Saffron strands", "Roasted pistachios", "Cardamom"], ["Dairy (milk)", "Tree nuts (pistachio)"]),
    _dish("classic-tiramisu-cup", "Espresso Mascarpone Tiramisu", "Desserts",
          "Coffee-soaked savoiardi biscuits layered with whipped mascarpone cream and Dutch cocoa.",
          "260.00", "public/images/dishes/expanded/classic-tiramisu-cup.webp", True, "Mild",
          "Chilled layered pastry", "Chilled ahead", ["Mascarpone cheese", "Espresso", "Savoiardi biscuits", "Cocoa powder", "Cream"], ["Dairy (mascarpone, cream)", "Gluten (wheat)"]),
    _dish("french-butter-croissant-pastry", "Almond Chocolate Mille-Feuille Pastry", "Desserts",
          "Crisp caramelized puff-pastry layers filled with light vanilla custard and toasted almonds.",
          "230.00", "public/images/dishes/expanded/french-butter-croissant-pastry.webp", True, "Mild",
          "Laminated pastry bake", "Fresh daily", ["Puff pastry", "Vanilla pastry cream", "Toasted almonds", "Dark chocolate"], ["Dairy (butter, cream)", "Gluten (wheat)", "Tree nuts (almond)"]),
    _dish("mango-pannacotta", "Alphonso Mango Panna Cotta", "Desserts",
          "Silky chilled vanilla cream pudding topped with fresh Alphonso mango coulis.",
          "210.00", "public/images/dishes/expanded/mango-pannacotta.webp", True, "Mild",
          "Chilled cream set", "Chilled ahead", ["Fresh cream", "Alphonso mango puree", "Vanilla", "Agar"], ["Dairy (cream)"]),
    _dish("royal-paan-ice-cream", "Calcutta Meetha Paan Ice Cream", "Desserts",
          "Refreshing house-churned ice cream infused with betel leaf, gulkand rose preserve, and fennel.",
          "165.00", "public/images/dishes/expanded/royal-paan-ice-cream.webp", True, "Mild",
          "Small-batch churned", "Ready to serve", ["Milk", "Cream", "Betel leaf", "Gulkand rose preserve", "Candied fennel"], ["Dairy (milk, cream)"]),
]
