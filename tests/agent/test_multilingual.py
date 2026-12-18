from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.agents.autonomous_waiter import run_autonomous_waiter
from backend.agents.smart_dining_orchestrator import process_smart_dining_turn, start_smart_dining_session
from backend.app import app
from backend.database import SessionLocal, ensure_schema_extensions
from backend.models import DishTranslation, SmartDiningSession
from backend.services.i18n_service import detect_language, translate_query_to_english
from backend.services.rag_service import answer_question


def test_locale_files_and_static_serving():
    client = TestClient(app)
    for lang in ("en", "kn", "hi", "mr"):
        p = Path("frontend") / "locales" / lang / "common.json"
        assert p.is_file(), f"Missing locale file: {p}"
        data = json.loads(p.read_text(encoding="utf-8"))
        assert "nav" in data and "menu" in data and "cart" in data and "ai" in data and "voice" in data and "dish" in data
        r = client.get(f"/locales/{lang}/common.json")
        assert r.status_code == 200
    r_i18n_js = client.get("/js/services/i18n.js")
    assert r_i18n_js.status_code == 200
    r_voice_js = client.get("/js/waiter/voice-assistant.js")
    assert r_voice_js.status_code == 200


def test_language_detection_and_query_translation():
    assert detect_language("ಇಲ್ಲಿ ಯಾವ ಸಸ್ಯಾಹಾರಿ ಖಾದ್ಯಗಳು ಕಡಿಮೆ ಖಾರವಾಗಿವೆ?") == "kn"
    assert detect_language("मुझे ₹500 के अंदर शाकाहारी खाना सुझाइए।") == "hi"
    assert detect_language("या पदार्थात कोणते घटक वापरले आहेत?") == "mr"
    assert detect_language("Which dishes have the best customer reviews?") == "en"

    en_kn = translate_query_to_english("ಪನೀರ್ ಬಟರ್ ಮಸಾಲಾದಲ್ಲಿ ಯಾವ ಪದಾರ್ಥಗಳನ್ನು ಬಳಸುತ್ತಾರೆ?", "kn").lower()
    assert "paneer" in en_kn and "ingredient" in en_kn
    en_hi = translate_query_to_english("क्या इस डिश में मूंगफली है?", "hi").lower()
    assert "peanut" in en_hi
    en_mr = translate_query_to_english("या पदार्थात कोणते घटक वापरले आहेत?", "mr").lower()
    assert "ingredient" in en_mr


def test_multilingual_rag_scenarios_a_c_d_e_i():
    ensure_schema_extensions()
    db = SessionLocal()
    try:
        # A. Kannada mild vegetarian query
        res_a = answer_question(db, None, "mr-biriyaniwala", None, None, "ಇಲ್ಲಿ ಯಾವ ಸಸ್ಯಾಹಾರಿ ಖಾದ್ಯಗಳು ಕಡಿಮೆ ಖಾರವಾಗಿವೆ?", language="kn")
        assert res_a["language"] == "kn"
        assert res_a["answer"]
        assert all(d.get("diet_label") == "Vegetarian" for d in res_a["structured"]["dishes"]) if res_a["structured"]["dishes"] else True

        # C. Marathi ingredients query for selected dish
        res_c = answer_question(
            db,
            None,
            "mr-biriyaniwala",
            None,
            {"id": "paneer-butter-masala", "name": "Paneer Butter Masala"},
            "या पदार्थात कोणते घटक वापरले आहेत?",
            language="mr",
        )
        assert res_c["language"] == "mr"
        assert res_c["answer"]

        # D. English reviews query
        res_d = answer_question(db, None, "mr-biriyaniwala", None, None, "Which dishes have the best customer reviews?", language="en")
        assert res_d["language"] == "en"
        assert res_d["answer"]

        # E. Kannada peanut allergen query
        res_e = answer_question(
            db,
            None,
            "mr-biriyaniwala",
            None,
            {"id": "paneer-butter-masala", "name": "Paneer Butter Masala"},
            "ಈ ಖಾದ್ಯದಲ್ಲಿ ಕಡಲೆಕಾಯಿ ಇದೆಯೇ?",
            language="kn",
        )
        assert res_e["language"] == "kn"
        assert res_e["answer"]

        # I. Missing / foreign dish info should not fabricate
        res_i = answer_question(db, None, "mr-biriyaniwala", None, None, "ಇಲ್ಲಿ ಸುಶಿ ಪಿಜ್ಜಾ ಲಭ್ಯವಿದೆಯೇ?", language="kn")
        assert res_i["language"] == "kn"
        assert res_i["structured"]["layout"] in ("insufficient", "multi_dish", "off_topic")
    finally:
        db.close()


def test_multilingual_smart_dining_agent_and_language_switching_b_f_g_h_j():
    ensure_schema_extensions()
    db = SessionLocal()
    try:
        # H. Start in Kannada, set veg preference, then switch to Hindi and preserve preferences
        sd_kn = start_smart_dining_session(db, "mr-biriyaniwala", language="kn")
        assert sd_kn["language"] == "kn"
        sid = sd_kn["session_id"]

        turn_kn = process_smart_dining_turn(db, "mr-biriyaniwala", "ಸಸ್ಯಾಹಾರಿ", session_id=sid, language="kn")
        assert turn_kn["language"] == "kn"
        assert turn_kn["preferences"].get("is_veg") is True

        # Switch to Hindi — preferences MUST remain intact
        turn_hi = process_smart_dining_turn(db, "mr-biriyaniwala", "मुझे ₹500 के अंदर शाकाहारी खाना सुझाइए।", session_id=sid, language="hi")
        assert turn_hi["language"] == "hi"
        assert turn_hi["preferences"].get("is_veg") is True
        dishes_hi = turn_hi.get("structured", {}).get("dishes", [])
        assert all(d.get("dietary_label", "").lower() != "non-veg" for d in dishes_hi)

        # F & G. Hindi autonomous meal request + Marathi follow-up
        w_hi = run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug="mr-biriyaniwala",
            message="दो लोगों के लिए ₹900 के अंदर पूरा खाना तैयार करें।",
            language="hi",
        )
        assert w_hi["language"] == "hi"
        assert w_hi["cart"]["items"] == []  # Never auto-added before confirmation

        w_mr = run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug="mr-biriyaniwala",
            message="मुख्य पदार्थ कमी तिखट करा आणि बजेट तेच ठेवा.",
            session_id=w_hi["session_id"],
            language="mr",
        )
        assert w_mr["language"] == "mr"
        sess_row = db.query(SmartDiningSession).filter(SmartDiningSession.id == w_hi["session_id"]).first()
        assert sess_row is not None and sess_row.language_code == "mr"

        # J. Strict vegetarian filtering in all 4 languages
        for lang, q in (
            ("en", "Show me only vegetarian dishes"),
            ("kn", "ಸಸ್ಯಾಹಾರಿ ಖಾದ್ಯಗಳನ್ನು ತೋರಿಸಿ"),
            ("hi", "केवल शाकाहारी व्यंजन दिखाइए"),
            ("mr", "फक्त शाकाहारी पदार्थ दाखवा"),
        ):
            r_veg = process_smart_dining_turn(db, "mr-biriyaniwala", q, language=lang)
            assert r_veg["language"] == lang
            assert r_veg["preferences"].get("is_veg") is True

        # Voice channel Smart Dining in Kannada
        v_kn = process_smart_dining_turn(
            db,
            "mr-biriyaniwala",
            "ನನಗೆ ಕಡಿಮೆ ಖಾರವಿರುವ ಸಸ್ಯಾಹಾರಿ ಆಹಾರ ಬೇಕು.",
            channel="voice",
            language="kn",
        )
        assert v_kn["language"] == "kn"
        assert v_kn["preferences"].get("is_veg") is True
        assert v_kn["preferences"].get("spice_max") == "mild"
    finally:
        db.close()
