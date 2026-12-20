from __future__ import annotations

import argparse
from decimal import Decimal
import getpass
import os
import re

from sqlalchemy.orm import Session

from backend.auth import ROLE_PERMISSIONS, hash_password
from backend.config import settings
from backend.database import Base, SessionLocal, engine, ensure_schema_extensions
from backend.models import (
    AdminUser,
    Category,
    Dish,
    DishReview,
    InventoryItem,
    ReservationSettings,
    Restaurant,
    RestaurantTable,
)
import secrets
from backend.expanded_menu_data import EXPANDED_CATEGORIES, EXPANDED_DISHES


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "category"


RESTAURANT_SEEDS = [
    {
        "id": "mr-biriyaniwala",
        "slug": "mr-biriyaniwala",
        "name": "SAFFRON & SPICE",
        "name_prefix": "SAFFRON &",
        "name_emphasis": "SPICE",
        "tagline": "Every Flavour Has a Story",
        "cuisine_type": "Hyderabadi Dum & North Indian Charcoal Tandoor",
        "atmosphere": "Warm copper vessels, open-fire charcoal aromas, and tableside dough-sealed biryani service in an intimate, dimly lit dining room.",
        "story": "Born from slow Hyderabadi kacchi dum craft and a 480-degree ironbark charcoal tandoor, SAFFRON & SPICE finishes every handi under a baked wheat-dough seal and cracks it open only when it reaches your table.",
        "currency_symbol": "₹",
        "ordering_enabled": True,
        "tax_rate": Decimal("0.0500"),
        "packaging_fee": Decimal("0.00"),
        "supports_cod": True,
        "google_review_url": None,
        "city": "Hyderabad",
        "neighborhood": "Jubilee Hills",
        "timezone_name": "Asia/Kolkata",
        "address": "148 Road No. 36, Jubilee Hills, Hyderabad, Telangana 500033",
        "phone": "+91 40 4812 5590",
        "phone_href": "tel:+914048125590",
        "email": "hello@mrbiriyaniwala.example",
        "instagram": "@mrbiriyaniwala",
        "instagram_url": "https://instagram.com/mrbiriyaniwala",
        "map_url": "https://www.google.com/maps/search/?api=1&query=Jubilee+Hills+Road+No+36+Hyderabad",
        "hours_summary": "Tue–Sun · 12:00–23:00",
        "hours_detail": "Tue–Thu 12:00–22:30 · Fri–Sun 12:00–23:30 · Closed Mondays",
        "schedule": {
            "0": [[1200, 2330]],
            "1": [],
            "2": [[1200, 2230]],
            "3": [[1200, 2230]],
            "4": [[1200, 2230]],
            "5": [[1200, 2330]],
            "6": [[1200, 2330]],
        },
        "theme": {
            "primaryColor": "#f0a032",
            "brightAccent": "#ffc35a",
            "secondaryColor": "#c06a3a",
            "chilliAccent": "#c2361f",
            "bgInk": "#0a0706",
            "surfaceInk": "#120d0a",
            "cardInk": "#1b1410",
            "fontDisplay": '"Fraunces", Georgia, serif',
            "fontBody": '"Instrument Sans", -apple-system, BlinkMacSystemFont, sans-serif',
            "fontMono": '"DM Mono", ui-monospace, SFMono-Regular, monospace',
        },
        "media_config": {
            "heroFeast": "public/images/hero/royal-feast-hero.webp",
            "spicesStill": "public/images/restaurant/whole-spices.webp",
            "embersStill": "public/images/restaurant/charcoal-embers.webp",
            "feastStill": "public/images/hero/royal-feast-hero.webp",
            "storefrontStill": "public/images/restaurant/charcoal-embers.webp",
            "fallbackStill": "public/images/ui/dish-fallback.webp",
        },
        "hero_config": {
            "eyebrow": "SIGNATURE KITCHEN · TABLE QR MENU",
            "introTagline": "Every Flavour Has a Story.",
            "introWelcome": "Tradition, flavour and craftsmanship served on every plate.",
            "headlineLine1": "Fire, Copper",
            "headlineLine2": "& Living Flavour.",
            "welcome": "Explore charcoal-kissed starters, slow-simmered curries, South Indian classics, wok-tossed plates, artisanal desserts, and signature dum biryanis—crafted fresh across every course.",
            "ctaLabel": "Explore Menu",
            "signatureClips": [
                {"dishId": "ajwain-paneer-tikka", "slug": "paneer", "still": "public/images/dishes/kebabs/ajwain-paneer-tikka.webp", "word": "Tandoor", "category": "01 · CHARCOAL STARTER", "titleLine1": "Ajwain-Charred", "titleLine2": "Paneer Tikka", "desc": "Fresh cottage cheese cubes marinated in smoked mustard oil, carom seed and Kashmiri chilli with sweet peppers.", "accent": "#f08832", "cursorLabel": "Taste"},
                {"dishId": "old-delhi-butter-chicken", "slug": "butter-chicken", "still": "public/images/dishes/makhani/butter-chicken.webp", "word": "Makhani", "category": "02 · KADAI CLASSIC", "titleLine1": "Charred", "titleLine2": "Butter Chicken", "desc": "Tandoor-roasted chicken tikka simmered in velvety tomato-cashew makhani gravy with cold-churned butter.", "accent": "#e36d2d", "cursorLabel": "Taste"},
                {"dishId": "charcoal-tandoori-chicken", "slug": "tandoori", "still": "public/images/dishes/tandoori/charcoal-tandoori-chicken.webp", "word": "Tandoori", "category": "03 · 480°C CHARCOAL", "titleLine1": "Smoke-Kissed", "titleLine2": "Tandoori Leg", "desc": "Overnight hung-curd and Kashmiri chilli marinade blistered over glowing lump charcoal.", "accent": "#c2361f", "cursorLabel": "Fire"},
                {"dishId": "hyderabadi-chicken-dum-biryani", "slug": "biryani-rise", "still": "public/images/dishes/biryani/chicken-dum-biryani.webp", "word": "Dum", "category": "04 · SIGNATURE DUM", "titleLine1": "Hyderabadi", "titleLine2": "Dum Biryani", "desc": "Two-year aged basmati, saffron milk and marinated chicken sealed under baked wheat dough until service.", "accent": "#f0a032", "cursorLabel": "Dum"},
                {"dishId": "hand-minced-lamb-seekh", "slug": "seekh", "still": "public/images/dishes/kebabs/lamb-seekh-kebab.webp", "word": "Seekh", "category": "05 · IRON SKEWER", "titleLine1": "Hand-Minced", "titleLine2": "Lamb Seekh", "desc": "Shoulder lamb minced with ginger, green chilli and toasted cumin, basted with clarified butter on hot iron skewers.", "accent": "#c06a3a", "cursorLabel": "Fire"},
                {"dishId": "overnight-dal-makhani", "slug": "dal", "still": "public/images/dishes/dal/dal-makhani.webp", "word": "Dal", "category": "06 · OVERNIGHT EMBER", "titleLine1": "24-Hour", "titleLine2": "Dal Makhani", "desc": "Whole black urad lentils simmered overnight on dying tandoor embers with ginger, cream and slow-melted butter.", "accent": "#d48844", "cursorLabel": "Dum"},
                {"dishId": "blistered-garlic-naan", "slug": "naan", "still": "public/images/dishes/breads/garlic-naan.webp", "word": "Naan", "category": "07 · CLAY WALL", "titleLine1": "Blistered", "titleLine2": "Garlic Naan", "desc": "Hand-stretched fermented dough baked on the hot clay tandoor wall and brushed with roasted garlic butter.", "accent": "#ffc35a", "cursorLabel": "Look"},
                {"dishId": "alphonso-mango-lassi", "slug": "lassi", "still": "public/images/dishes/beverages/mango-lassi.webp", "word": "Lassi", "category": "08 · COOL FINISH", "titleLine1": "Alphonso", "titleLine2": "Mango Lassi", "desc": "House-set yoghurt churned thick with ripe Alphonso mango pulp, green cardamom, pistachio and saffron.", "accent": "#f5b841", "cursorLabel": "Taste"},
            ],
        },
        "categories": [
            {"name": "Biryani", "description": "Dough-sealed copper handi biryanis layered with aged basmati and saffron.", "image_url": "public/images/categories/biryani.webp"},
            {"name": "Starters", "description": "480°C charcoal tandoor legs, hand-minced seekh, paneer tikka and prawns.", "image_url": "public/images/categories/starters.webp"},
            {"name": "Main Course", "description": "Slow-simmered makhani gravies, 24-hour black lentils and iron kadai masalas.", "image_url": "public/images/categories/main-course.webp"},
            {"name": "Breads & Naan", "description": "Hand-stretched flatbreads blistered on hot clay tandoor walls.", "image_url": "public/images/categories/breads.webp"},
            {"name": "Desserts & Beverages", "description": "Chilled house yoghurt lassis and clay-set saffron phirni.", "image_url": "public/images/categories/beverages.webp"},
        ] + EXPANDED_CATEGORIES,
        "dishes": [
            {
                "id": "hyderabadi-chicken-dum-biryani",
                "name": "Hyderabadi Chicken Dum Biryani",
                "category": "Biryani",
                "short_desc": "Aged basmati, saffron milk and bone-in chicken slow-cooked under a dough-sealed copper lid.",
                "detailed_desc": "Our flagship kacchi-style dum biryani. Bone-in chicken is marinated overnight in spiced hung yoghurt and layered beneath two-year aged basmati parboiled with whole spices, crisp fried onions, fresh mint and saffron steeped in warm milk. Sealed with wheat dough and cooked slowly until lifted tableside.",
                "price": Decimal("490.00"),
                "image_url": "public/images/dishes/biryani/chicken-dum-biryani.webp",
                "hero_clip_slug": "biryani-rise",
                "is_veg": False,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Medium-Hot",
                "prep_time": "Batch-cooked · ~90 min dum cycle",
                "prep_method": "Dough-sealed hammered copper handi over slow embers",
                "ingredients": ["Aged basmati rice", "Bone-in chicken cuts", "Hung yoghurt", "Crisp fried shallots", "Fresh mint & coriander", "Kashmiri saffron & warm milk", "Clarified butter (ghee)", "Whole green cardamom, cloves, star anise & cinnamon", "Wheat flour dough seal"],
                "allergens": ["Dairy (yoghurt, milk, clarified butter)", "Gluten (wheat dough seal rim; trace contact possible)"],
                "dietary_suitability": ["Non-Vegetarian", "Sample recipe — confirm severe allergy precautions with server"],
                "reviews": [
                    {"customer_name": "Ananya R.", "overall_rating": 5, "comment": "The saffron aroma when they crack the dough seal at the table is memorable, and the rice grains stay long and separate."},
                    {"customer_name": "Vikram S.", "overall_rating": 4, "comment": "Deep flavour in the chicken and plenty for two moderate eaters, though the spice kick builds quickly if you skip the raita."},
                ],
            },
            {
                "id": "nizami-goat-dum-biryani",
                "name": "Nizami Goat Dum Biryani",
                "category": "Biryani",
                "short_desc": "Slow-braised bone-in goat shoulder layered with royal cumin, rosewater and saffron basmati.",
                "detailed_desc": "Tender bone-in goat shoulder marinated with raw papaya, ginger-garlic paste and warm spices, then steamed gently beneath saffron-tinted basmati in a sealed copper pot.",
                "price": Decimal("590.00"),
                "image_url": "public/images/dishes/biryani/nizami-goat-dum-biryani.webp",
                "is_veg": False,
                "is_available": True,
                "is_featured": False,
                "spice_level": "Medium-Hot",
                "prep_time": "Batch-cooked · ~90 min dum cycle",
                "prep_method": "Slow-steamed copper handi with charcoal top-heat",
                "ingredients": ["Bone-in goat shoulder", "Aged basmati rice", "Hung yoghurt", "Shahi jeera (royal caraway)", "Rosewater & saffron", "Fried onions & mint", "Clarified butter"],
                "allergens": ["Dairy (yoghurt, milk, clarified butter)", "Gluten (wheat dough rim contact possible)"],
                "dietary_suitability": ["Non-Vegetarian"],
                "reviews": [{"customer_name": "Rohan K.", "overall_rating": 5, "comment": "Meat fell cleanly off the bone without drying out the rice underneath."}],
            },
            {
                "id": "subz-handi-dum-biryani",
                "name": "Subz Handi Dum Biryani",
                "category": "Biryani",
                "short_desc": "Charred cauliflower, tender jackfruit, cottage cheese and whole potli spices under dum.",
                "detailed_desc": "A vibrant vegetarian dum biryani layering tandoor-roasted cauliflower florets, baby jackfruit, paneer cubes and spiced potatoes with fragrant saffron basmati and fresh herbs.",
                "price": Decimal("410.00"),
                "image_url": "public/images/dishes/biryani/subz-handi-dum-biryani.webp",
                "is_veg": True,
                "is_available": True,
                "is_featured": False,
                "spice_level": "Medium",
                "prep_time": "Batch-cooked · ~75 min dum cycle",
                "prep_method": "Copper handi sealed with wheat dough",
                "ingredients": ["Aged basmati rice", "Cauliflower florets", "Tender jackfruit", "Paneer (cottage cheese)", "Hung yoghurt & cashew paste", "Saffron milk & mint", "Whole toasted spices"],
                "allergens": ["Dairy (paneer, yoghurt, milk, ghee)", "Tree nuts (cashew paste in base gravy)", "Gluten (dough seal rim contact possible)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [
                    {"customer_name": "Meera P.", "overall_rating": 5, "comment": "Feels like a true dum biryani rather than spiced pulao. The charred cauliflower adds great texture."},
                    {"customer_name": "Devika N.", "overall_rating": 3, "comment": "Flavour was lovely, though we wished there were a few more paneer pieces compared to potato."},
                ],
            },
            {
                "id": "charcoal-tandoori-chicken",
                "name": "Charcoal Tandoori Chicken",
                "category": "Starters",
                "short_desc": "Overnight hung-curd and Kashmiri chilli leg quarter blistered at 480°C over lump charcoal.",
                "detailed_desc": "Whole chicken leg quarters scored deeply and marinated for 12 hours in strained yoghurt, Kashmiri red chilli, roasted cumin, ginger and mustard oil, then roasted vertically over glowing charcoal.",
                "price": Decimal("420.00"),
                "image_url": "public/images/dishes/tandoori/charcoal-tandoori-chicken.webp",
                "hero_clip_slug": "tandoori",
                "is_veg": False,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Medium",
                "prep_time": "~18 min to order (12h marinade)",
                "prep_method": "480°C clay tandoor over lump hardwood charcoal",
                "ingredients": ["Chicken leg quarters", "Hung yoghurt", "Kashmiri chilli powder", "Mustard oil", "Ginger & garlic", "Lemon juice & chaat spice", "Red onion rings & mint chutney"],
                "allergens": ["Dairy (hung yoghurt marinade)", "Mustard (mustard oil)"],
                "dietary_suitability": ["Non-Vegetarian"],
                "reviews": [{"customer_name": "Kabir M.", "overall_rating": 5, "comment": "Proper smoke on the charred edges while staying juicy at the bone."}],
            },
            {
                "id": "hand-minced-lamb-seekh",
                "name": "Hand-Minced Lamb Seekh Kebab",
                "category": "Starters",
                "short_desc": "Iron-skewered lamb shoulder minced with ginger, green chilli and toasted coriander seeds.",
                "detailed_desc": "Coarsely minced lamb shoulder kneaded with crushed coriander, green chillies, fresh mint and ginger, pressed onto flat iron skewers and basted with clarified butter over live coals.",
                "price": Decimal("450.00"),
                "image_url": "public/images/dishes/kebabs/lamb-seekh-kebab.webp",
                "hero_clip_slug": "seekh",
                "is_veg": False,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Medium-Hot",
                "prep_time": "~15 min to order",
                "prep_method": "Flat iron skewers over charcoal tandoor",
                "ingredients": ["Minced lamb shoulder", "Fresh ginger & green chillies", "Coriander leaves & seeds", "Toasted cumin", "Clarified butter", "Mint-coriander chutney"],
                "allergens": ["Dairy (clarified butter baste)"],
                "dietary_suitability": ["Non-Vegetarian"],
                "reviews": [{"customer_name": "Siddharth V.", "overall_rating": 5, "comment": "Juicy texture with crisp edges, and the green chutney balances the richness."}],
            },
            {
                "id": "ajwain-paneer-tikka",
                "name": "Ajwain-Charred Paneer Tikka",
                "category": "Starters",
                "short_desc": "House-pressed cottage cheese cubes roasted with carom seed, red onion and sweet capsicum.",
                "detailed_desc": "Thick cubes of fresh paneer marinated in hung yoghurt, carom seeds (ajwain), smoked mustard oil and Kashmiri chilli, skewered alongside crisp red onions and bell peppers.",
                "price": Decimal("380.00"),
                "image_url": "public/images/dishes/kebabs/ajwain-paneer-tikka.webp",
                "hero_clip_slug": "paneer",
                "is_veg": True,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Mild-Medium",
                "prep_time": "~14 min to order",
                "prep_method": "Charcoal tandoor skewer roast",
                "ingredients": ["Fresh cottage cheese (paneer)", "Hung yoghurt", "Carom seeds (ajwain)", "Kashmiri chilli & turmeric", "Mustard oil", "Bell peppers, tomato & red onion"],
                "allergens": ["Dairy (paneer, yoghurt)", "Mustard (mustard oil)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [{"customer_name": "Priya T.", "overall_rating": 5, "comment": "Soft paneer inside with a subtle ajwain aroma—not rubbery at all."}],
            },
            {
                "id": "smoked-chilli-ghee-prawns",
                "name": "Smoked Chilli & Garlic Prawns",
                "category": "Starters",
                "short_desc": "King prawns seared in roasted garlic, crushed Tellicherry pepper and curry-leaf butter.",
                "detailed_desc": "Jumbo prawns marinated briefly in crushed garlic, turmeric and lime, flash-seared over charcoal and finished with toasted curry leaves.",
                "price": Decimal("540.00"),
                "image_url": "public/images/dishes/tandoori/smoked-chilli-prawns.webp",
                "is_veg": False,
                "is_available": False,
                "is_featured": False,
                "spice_level": "Hot",
                "prep_time": "Sold out for tonight's service",
                "prep_method": "High-heat tandoor flash sear",
                "ingredients": ["King prawns", "Roasted garlic", "Tellicherry black pepper", "Curry leaves & lime", "Clarified butter"],
                "allergens": ["Crustacean shellfish (prawns)", "Dairy (clarified butter)"],
                "dietary_suitability": ["Non-Vegetarian", "Contains Shellfish"],
                "reviews": [{"customer_name": "Arjun D.", "overall_rating": 4, "comment": "Great char and peppery heat, though five pieces felt small for sharing."}],
            },
            {
                "id": "old-delhi-butter-chicken",
                "name": "Old Delhi Butter Chicken",
                "category": "Main Course",
                "short_desc": "Charred chicken tikka folded into silky tomato-cashew makhani gravy and dried fenugreek.",
                "detailed_desc": "Tandoor-roasted boneless chicken tikka simmered in slow-reduced Roma tomato puree, cashew cream, white butter and hand-crushed dried fenugreek leaves.",
                "price": Decimal("460.00"),
                "image_url": "public/images/dishes/makhani/butter-chicken.webp",
                "hero_clip_slug": "butter-chicken",
                "is_veg": False,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Mild",
                "prep_time": "~16 min to order",
                "prep_method": "Tandoor-charred tikka finished in copper kadai",
                "ingredients": ["Boneless chicken thigh tikka", "Slow-simmered tomatoes", "White butter & fresh cream", "Cashew paste", "Dried fenugreek leaves (kasuri methi)", "Ginger juliennes & Kashmiri chilli"],
                "allergens": ["Dairy (butter, cream, yoghurt marinade)", "Tree nuts (cashew paste)"],
                "dietary_suitability": ["Non-Vegetarian"],
                "reviews": [{"customer_name": "Neha G.", "overall_rating": 5, "comment": "Balanced tang from the tomatoes—rich without tasting overly sweet."}],
            },
            {
                "id": "overnight-dal-makhani",
                "name": "24-Hour Dal Makhani",
                "category": "Main Course",
                "short_desc": "Whole black urad lentils simmered overnight on dying embers with cream and butter.",
                "detailed_desc": "Whole black lentils cooked slowly for 24 hours over residual tandoor heat with vine-ripened tomato puree, ginger, garlic, butter and a swirl of fresh cream.",
                "price": Decimal("360.00"),
                "image_url": "public/images/dishes/dal/dal-makhani.webp",
                "hero_clip_slug": "dal",
                "is_veg": True,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Mild",
                "prep_time": "Simmered 24 hours before service",
                "prep_method": "Overnight clay-pot simmer on cooling charcoal",
                "ingredients": ["Whole black urad lentils", "Red kidney beans (trace)", "Vine-ripened tomatoes", "White butter & cream", "Ginger & Kashmiri chilli"],
                "allergens": ["Dairy (butter, fresh cream)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [{"customer_name": "Ritu B.", "overall_rating": 5, "comment": "Creamy, smoky and deeply comforting with garlic naan."}],
            },
            {
                "id": "kadai-paneer-capsicum",
                "name": "Roasted Kadai Paneer",
                "category": "Main Course",
                "short_desc": "Paneer cubes tossed in coarsely pounded coriander, dried red chilli and smoky tomato masala.",
                "detailed_desc": "Soft paneer and crisp capsicum tossed over high flame in an iron kadai with freshly crushed coriander seeds, whole red chillies and spiced onion-tomato gravy.",
                "price": Decimal("380.00"),
                "image_url": "public/images/dishes/curries/kadai-paneer.webp",
                "is_veg": True,
                "is_available": True,
                "is_featured": False,
                "spice_level": "Medium",
                "prep_time": "~14 min to order",
                "prep_method": "High-flame iron kadai toss",
                "ingredients": ["Fresh paneer", "Green & red bell peppers", "Onions & tomatoes", "Crushed coriander seeds", "Whole dried red chillies", "Clarified butter"],
                "allergens": ["Dairy (paneer, clarified butter)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [{"customer_name": "Samarth J.", "overall_rating": 4, "comment": "Bright toasted coriander crunch and well-balanced heat."}],
            },
            {
                "id": "blistered-garlic-naan",
                "name": "Blistered Garlic Butter Naan",
                "category": "Breads & Naan",
                "short_desc": "Fermented dough slapped onto the white-hot clay wall and brushed with roasted garlic ghee.",
                "detailed_desc": "Hand-stretched leavened flatbread baked in 90 seconds on the 480°C clay tandoor wall, topped with minced roasted garlic, coriander and warm melted butter.",
                "price": Decimal("120.00"),
                "image_url": "public/images/dishes/breads/garlic-naan.webp",
                "hero_clip_slug": "naan",
                "is_veg": True,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Mild",
                "prep_time": "~5 min to order",
                "prep_method": "480°C clay tandoor wall",
                "ingredients": ["Refined wheat flour", "Yoghurt & milk starter", "Minced roasted garlic", "Fresh coriander", "Clarified butter"],
                "allergens": ["Gluten (wheat flour)", "Dairy (yoghurt, milk, butter)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [{"customer_name": "Tara L.", "overall_rating": 5, "comment": "Crisp leopard blisters underneath and pillowy inside."}],
            },
            {
                "id": "flaky-malabar-parotta",
                "name": "Flaky Laccha Paratha",
                "category": "Breads & Naan",
                "short_desc": "Multi-layered whole-wheat spiral flatbread crisped in the tandoor with clarified butter.",
                "detailed_desc": "Whole-wheat dough coiled into concentric flaky layers, baked on the clay oven until golden and crushed gently to separate each crisp rib.",
                "price": Decimal("110.00"),
                "image_url": "public/images/dishes/breads/laccha-paratha.webp",
                "is_veg": True,
                "is_available": True,
                "is_featured": False,
                "spice_level": "Mild",
                "prep_time": "~6 min to order",
                "prep_method": "Clay tandoor bake",
                "ingredients": ["Whole-wheat flour", "Clarified butter", "Sea salt"],
                "allergens": ["Gluten (wheat flour)", "Dairy (clarified butter)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [],
            },
            {
                "id": "alphonso-mango-lassi",
                "name": "Alphonso Mango Lassi",
                "category": "Desserts & Beverages",
                "short_desc": "Thick house-set yoghurt churned with Alphonso mango pulp, green cardamom and pistachio.",
                "detailed_desc": "Chilled house-cultured yoghurt blended velvety smooth with sweet Alphonso mango puree, freshly ground green cardamom, crushed pistachios and Kashmiri saffron strands.",
                "price": Decimal("180.00"),
                "image_url": "public/images/dishes/beverages/mango-lassi.webp",
                "hero_clip_slug": "lassi",
                "is_veg": True,
                "is_available": True,
                "is_featured": True,
                "spice_level": "Mild",
                "prep_time": "~4 min chilled to order",
                "prep_method": "Hand-churned cold blend",
                "ingredients": ["House-set yoghurt", "Alphonso mango puree", "Green cardamom", "Crushed pistachios", "Saffron strands", "Cane sugar"],
                "allergens": ["Dairy (yoghurt, cream cap)", "Tree nuts (pistachio garnish)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [{"customer_name": "Kiran C.", "overall_rating": 5, "comment": "Thick, cooling, and genuinely tastes of mango rather than syrup."}],
            },
            {
                "id": "saffron-pistachio-phirni",
                "name": "Chilled Saffron Phirni",
                "category": "Desserts & Beverages",
                "short_desc": "Slow-simmered ground basmati custard infused with saffron and cardamom, set in earthenware.",
                "detailed_desc": "Coarsely ground basmati rice simmered in reduced whole milk with saffron strands and green cardamom, chilled in unglazed clay bowls and topped with slivered almonds and pistachios.",
                "price": Decimal("210.00"),
                "image_url": "public/images/dishes/beverages/saffron-phirni.webp",
                "is_veg": True,
                "is_available": True,
                "is_featured": False,
                "spice_level": "Mild",
                "prep_time": "Chilled ahead of service",
                "prep_method": "Slow milk reduction set in clay bowls",
                "ingredients": ["Ground basmati rice", "Whole milk", "Saffron & green cardamom", "Cane sugar", "Slivered almonds & pistachios"],
                "allergens": ["Dairy (whole milk)", "Tree nuts (almonds, pistachios)"],
                "dietary_suitability": ["Vegetarian"],
                "reviews": [{"customer_name": "Pooja S.", "overall_rating": 4, "comment": "Delicate texture and not cloyingly sweet—ideal finish after biryani."}],
            },
        ] + EXPANDED_DISHES,
        "inventory": [
            {"ingredient_name": "Two-Year Aged Basmati Rice", "quantity": Decimal("42.00"), "unit": "kg", "low_stock_threshold": Decimal("10.00"), "linked_dish_id": "hyderabadi-chicken-dum-biryani"},
            {"ingredient_name": "Kashmiri Saffron Strands", "quantity": Decimal("0.35"), "unit": "kg", "low_stock_threshold": Decimal("0.20"), "linked_dish_id": "hyderabadi-chicken-dum-biryani"},
            {"ingredient_name": "Fresh Cottage Cheese (Paneer)", "quantity": Decimal("4.50"), "unit": "kg", "low_stock_threshold": Decimal("5.00"), "linked_dish_id": "ajwain-paneer-tikka"},
            {"ingredient_name": "King Prawns (Wild Catch)", "quantity": Decimal("0.00"), "unit": "kg", "low_stock_threshold": Decimal("3.00"), "linked_dish_id": "smoked-chilli-ghee-prawns"},
            {"ingredient_name": "Alphonso Mango Puree", "quantity": Decimal("14.00"), "unit": "L", "low_stock_threshold": Decimal("4.00"), "linked_dish_id": "alphonso-mango-lassi"},
        ],
    }
]


def seed_database(db: Session) -> None:
    """Idempotently seed restaurant catalog data without fabricating orders or fake payments."""
    for r_data in RESTAURANT_SEEDS:
        restaurant = db.query(Restaurant).filter(Restaurant.id == r_data["id"]).first()
        if not restaurant:
            restaurant = Restaurant(
                id=r_data["id"],
                slug=r_data["slug"],
                name=r_data["name"],
                name_prefix=r_data["name_prefix"],
                name_emphasis=r_data["name_emphasis"],
                tagline=r_data["tagline"],
                cuisine_type=r_data["cuisine_type"],
                atmosphere=r_data["atmosphere"],
                story=r_data["story"],
                currency_symbol=r_data["currency_symbol"],
                ordering_enabled=r_data["ordering_enabled"],
                tax_rate=r_data["tax_rate"],
                packaging_fee=r_data["packaging_fee"],
                supports_cod=r_data["supports_cod"],
                google_review_url=r_data["google_review_url"],
                city=r_data["city"],
                neighborhood=r_data["neighborhood"],
                timezone_name=r_data["timezone_name"],
                address=r_data["address"],
                phone=r_data["phone"],
                phone_href=r_data["phone_href"],
                email=r_data["email"],
                instagram=r_data["instagram"],
                instagram_url=r_data["instagram_url"],
                map_url=r_data["map_url"],
                hours_summary=r_data["hours_summary"],
                hours_detail=r_data["hours_detail"],
                schedule=r_data["schedule"],
                theme=r_data["theme"],
                hero_config=r_data["hero_config"],
                media_config=r_data["media_config"],
                featured_categories=[c["name"] for c in r_data["categories"]],
            )
            db.add(restaurant)
            db.flush()
        else:
            # Sync branding & media paths on existing catalog rows
            restaurant.name = r_data["name"]
            restaurant.name_prefix = r_data["name_prefix"]
            restaurant.name_emphasis = r_data["name_emphasis"]
            restaurant.tagline = r_data["tagline"]
            restaurant.story = r_data["story"]
            restaurant.media_config = r_data["media_config"]
            merged_hero = dict(restaurant.hero_config or {})
            merged_hero["introTagline"] = r_data["hero_config"]["introTagline"]
            merged_hero["welcome"] = r_data["hero_config"]["welcome"]
            merged_hero["signatureClips"] = r_data["hero_config"]["signatureClips"]
            restaurant.hero_config = merged_hero

        cat_map: dict[str, Category] = {}
        existing_cats = db.query(Category).filter(Category.restaurant_id == restaurant.id).all()
        for ec in existing_cats:
            cat_map[ec.name] = ec

        for idx, c_data in enumerate(r_data["categories"]):
            if c_data["name"] not in cat_map:
                cat = Category(
                    restaurant_id=restaurant.id,
                    name=c_data["name"],
                    slug=slugify(c_data["name"]),
                    description=c_data["description"],
                    image_url=c_data["image_url"],
                    sort_order=idx,
                    is_active=True,
                )
                db.add(cat)
                db.flush()
                cat_map[c_data["name"]] = cat
            else:
                ec = cat_map[c_data["name"]]
                if not ec.image_url or ec.image_url.startswith("media/img/"):
                    ec.image_url = c_data["image_url"]

        for idx, d_data in enumerate(r_data["dishes"]):
            dish = db.query(Dish).filter(Dish.id == d_data["id"]).first()
            if not dish:
                cat_obj = cat_map[d_data["category"]]
                dish = Dish(
                    id=d_data["id"],
                    restaurant_id=restaurant.id,
                    category_id=cat_obj.id,
                    name=d_data["name"],
                    short_desc=d_data["short_desc"],
                    detailed_desc=d_data["detailed_desc"],
                    price=d_data["price"],
                    image_url=d_data["image_url"],
                    hero_clip_slug=d_data.get("hero_clip_slug"),
                    is_veg=d_data["is_veg"],
                    dietary_classification=d_data.get("dietary_classification") or ("vegetarian" if d_data["is_veg"] else "non_vegetarian"),
                    is_available=d_data["is_available"],
                    is_featured=d_data["is_featured"],
                    spice_level=d_data["spice_level"],
                    prep_time=d_data["prep_time"],
                    prep_method=d_data["prep_method"],
                    ingredients=d_data["ingredients"],
                    allergens=d_data["allergens"],
                    dietary_suitability=d_data["dietary_suitability"],
                    sort_order=idx,
                )
                db.add(dish)
                db.flush()

                for rev in d_data.get("reviews", []):
                    db.add(
                        DishReview(
                            restaurant_id=restaurant.id,
                            dish_id=dish.id,
                            customer_name=rev["customer_name"],
                            overall_rating=rev["overall_rating"],
                            taste_rating=rev["overall_rating"],
                            presentation_rating=rev["overall_rating"],
                            portion_rating=rev["overall_rating"],
                            value_rating=rev["overall_rating"],
                            recommended=rev["overall_rating"] >= 4,
                            comment=rev["comment"],
                            moderation_status="approved",
                            moderation_history=[{"status": "approved", "by": "seed", "note": "Initial catalog sample review"}],
                        )
                    )
            else:
                # Sync seeded image path & dietary classifications on existing catalog rows while preserving admin /uploads/ images
                cur_img = dish.image_url or ""
                if not cur_img.startswith("/uploads/") and cur_img != d_data["image_url"]:
                    dish.image_url = d_data["image_url"]
                expected_class = d_data.get("dietary_classification") or ("vegetarian" if d_data["is_veg"] else "non_vegetarian")
                if dish.dietary_classification != expected_class or dish.is_veg != d_data["is_veg"]:
                    dish.is_veg = d_data["is_veg"]
                    dish.dietary_classification = expected_class
                    dish.dietary_suitability = d_data["dietary_suitability"]

        if not db.query(InventoryItem).filter(InventoryItem.restaurant_id == restaurant.id).first():
            for inv in r_data.get("inventory", []):
                db.add(InventoryItem(restaurant_id=restaurant.id, **inv))

    # Optional environment-based initial Super Admin bootstrap (no hardcoded defaults)
    env_email = os.getenv("DISHCHECK_BOOTSTRAP_ADMIN_EMAIL", "").strip()
    env_pw = os.getenv("DISHCHECK_BOOTSTRAP_ADMIN_PASSWORD", "").strip()
    if env_email and env_pw and not db.query(AdminUser).filter(AdminUser.role == "super_admin").first():
        username = env_email.split("@")[0].lower()
        db.add(
            AdminUser(
                restaurant_id="mr-biriyaniwala",
                username=username,
                email=env_email.lower(),
                full_name="Super Admin",
                password_hash=hash_password(env_pw),
                role="super_admin",
                permissions=sorted(ROLE_PERMISSIONS["super_admin"]),
                is_active=True,
            )
        )

    if not db.query(ReservationSettings).filter(ReservationSettings.restaurant_id == "mr-biriyaniwala").first():
        db.add(
            ReservationSettings(
                restaurant_id="mr-biriyaniwala",
                timezone="Asia/Kolkata",
                slot_interval_minutes=30,
                default_duration_minutes=90,
                min_notice_minutes=30,
                max_advance_days=30,
                buffer_minutes=15,
                open_hour=12,
                close_hour=23,
                holidays_json=[],
            )
        )

    if db.query(RestaurantTable).filter(RestaurantTable.restaurant_id == "mr-biriyaniwala").count() == 0:
        default_tables = [
            ("T1", 2, "Window table for 2"),
            ("T2", 2, "Cozy corner for 2"),
            ("T3", 4, "Main dining table for 4"),
            ("T4", 4, "Main dining table for 4"),
            ("T5", 4, "Booth table for 4"),
            ("T6", 6, "Family table for 6"),
            ("T7", 6, "Patio table for 6"),
            ("T8", 8, "Private group table for 8"),
        ]
        for t_num, cap, notes in default_tables:
            db.add(
                RestaurantTable(
                    restaurant_id="mr-biriyaniwala",
                    table_number=t_num,
                    capacity=cap,
                    operational_status="available",
                    is_active=True,
                    qr_token=secrets.token_urlsafe(24),
                    notes=notes,
                )
            )

    db.commit()
    try:
        from backend.services.nutrition_service import seed_starter_dish_recipes
        seed_starter_dish_recipes(db)
    except Exception:
        pass
    try:
        from backend.services.knowledge_builder import enrich_and_sync_knowledge
        enrich_and_sync_knowledge(db)
    except Exception:
        pass


def create_admin_cli(username: str, email: str, full_name: str, password: str, role: str) -> None:
    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    db = SessionLocal()
    try:
        seed_database(db)
        existing = db.query(AdminUser).filter((AdminUser.email == email.lower()) | (AdminUser.username == username.lower())).first()
        if existing:
            print(f"Admin '{existing.username}' already exists.")
            return
        user = AdminUser(
            restaurant_id="mr-biriyaniwala",
            username=username.lower(),
            email=email.lower(),
            full_name=full_name,
            password_hash=hash_password(password),
            role=role,
            permissions=sorted(ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS["staff"])),
            is_active=True,
        )
        db.add(user)
        db.commit()
        print(f"Created {role} account: {user.username} ({user.email})")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed DishCheck PostgreSQL database and optionally create an admin user.")
    parser.add_argument("--create-admin", action="store_true", help="Create an administrator account interactively or via flags.")
    parser.add_argument("--username", default="")
    parser.add_argument("--email", default="")
    parser.add_argument("--name", default="Restaurant Administrator")
    parser.add_argument("--password", default="")
    parser.add_argument("--role", default="super_admin", choices=["super_admin", "restaurant_manager", "staff"])
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    session = SessionLocal()
    try:
        seed_database(session)
        print("Restaurant catalog seeded successfully.")
    finally:
        session.close()

    if args.create_admin:
        email = args.email or input("Admin email: ").strip()
        username = args.username or email.split("@")[0].strip().lower()
        pw = args.password or getpass.getpass("Admin password (min 8 chars): ")
        if len(pw) < 8:
            raise SystemExit("Password must be at least 8 characters.")
        create_admin_cli(username=username, email=email, full_name=args.name, password=pw, role=args.role)
