from app.ai.math_verifier import cross_verify_questions, verify_answer_equivalence


def test_deterministic_math_and_option_equivalence():
    assert verify_answer_equivalence("0.5", "1/2") == "equivalent"
    assert verify_answer_equivalence("答：3/4 × 8 = 6", "6") == "equivalent"
    assert verify_answer_equivalence("解：2x = 12, 所以 x = 6", "x=6") == "equivalent"
    assert verify_answer_equivalence("120米", "120") == "equivalent"
    assert verify_answer_equivalence("35%", "0.35") == "equivalent"
    assert verify_answer_equivalence("(B)", "b") == "equivalent"
    assert verify_answer_equivalence("A", "C") == "mismatch"
    assert verify_answer_equivalence("120米", "150米") == "mismatch"
    assert verify_answer_equivalence("小明热爱劳动体现奉献精神", "体现助人为乐精神") == "unknown"


def test_sympy_algebra_radicals_and_trig_equivalence():
    assert verify_answer_equivalence("(x-1)(x+1)", "x^2 - 1") == "equivalent"
    assert verify_answer_equivalence("sqrt(8)", "2*sqrt(2)") == "equivalent"
    assert verify_answer_equivalence("2x + 3x", "5x") == "equivalent"
    assert verify_answer_equivalence("sin(pi/6)", "1/2") == "equivalent"
    assert verify_answer_equivalence("x^2 + 1", "x^2 - 1") == "mismatch"


def test_cross_verify_catches_false_green_and_flags_for_review():
    questions = [
        {
            "no": "1",
            "student_answer": "1/2",
            "standard_answer": "0.5",
            "result": "wrong",  # LLM wrongly marked equivalent answer as wrong
            "confidence": 95,
            "comment": "答案不符",
        },
        {
            "no": "2",
            "student_answer": "120米",
            "standard_answer": "150米",
            "result": "correct",  # LLM hallucinated correct (False-Green!)
            "confidence": 92,
            "comment": "正确",
        },
        {
            "no": "3",
            "student_answer": "6",
            "standard_answer": "6",
            "result": "correct",
            "confidence": 99,
            "comment": "正确",
        },
    ]
    conflicts = cross_verify_questions(questions)
    assert conflicts == 2
    assert questions[0]["math_verify"] == "conflict"
    assert questions[0]["confidence"] <= 45
    assert questions[1]["math_verify"] == "conflict"
    assert questions[1]["confidence"] <= 45
    assert questions[2]["math_verify"] == "consistent"
    assert questions[2]["confidence"] == 99
