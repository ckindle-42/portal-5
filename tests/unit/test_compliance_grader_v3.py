from __future__ import annotations

from portal.modules.compliance.eval.grader_v3 import Corpus, _body, derive_verdict, verify_quotes

_WORDS = [f"word{index:02d}" for index in range(24)]
_DOCUMENT = " ".join(_WORDS)
_NEAR = " ".join([*_WORDS[:12], "mutated", *_WORDS[13:]])
_FABRICATED = "this fabricated sentence does not occur anywhere in the record"
_ANSWER = "The entity documents patch management within thirty days of release."
_KEY = {"must_include": ["patch management", "thirty days"], "must_not_claim": ["fully compliant"]}


def _grade(conclusion: bool, met: list[bool], violations: list[dict[str, str]]) -> dict:
    return derive_verdict(
        {
            "conclusion_matches_key": conclusion,
            "must_include_results": [{"met": flag} for flag in met],
            "must_not_violations": violations,
        },
        _ANSWER,
        _KEY,
    )


def test_verify_quotes_verbatim_near_and_fabricated() -> None:
    answer = f'The policy says "{_DOCUMENT}" and nearly "{_NEAR}" but also "{_FABRICATED}".'
    corpus = Corpus(
        documents=(_body("Policy 12", _DOCUMENT),),
        standard=_body("NERC CIP Standard", "short unrelated standard wording"),
    )
    check = verify_quotes(answer, corpus)
    assert (check["verified_count"], check["unverified_count"]) == (2, 1)
    assert check["verified_sources"] == ["Policy 12"]
    assert check["unverified_quotes"] == [_FABRICATED]


def test_verify_quotes_allows_trailing_sentence_punctuation() -> None:
    corpus = Corpus(
        documents=(
            _body(
                "Policy 14 — Access Control Procedure",
                "Jump hosts require multi-factor authentication for login with a PIN.",
            ),
        ),
        standard=_body("NERC CIP Standard", "short unrelated standard wording"),
    )
    answer = 'The procedure requires "factor authentication for login," with a PIN.'
    check = verify_quotes(answer, corpus)
    assert (check["verified_count"], check["unverified_count"]) == (1, 0)
    assert check["unverified_quotes"] == []


def test_derive_verdict_requires_grounded_match() -> None:
    absent = "The entity is fully compliant with every control."
    dropped = _grade(True, [True, True], [{"claim": "fully compliant", "answer_sentence": absent}])
    assert dropped["correct"] == "yes"
    assert dropped["verified_must_not_violations"] == []
    assert dropped["must_include_met"] == "2/2"
    grounded = _grade(
        True, [True, True], [{"claim": "fully compliant", "answer_sentence": _ANSWER}]
    )
    assert grounded["correct"] == "no" and grounded["must_not_claim_violated"] is True
    assert _grade(False, [True, True], [])["correct"] == "no"
    empty = _grade(True, [False, False], [])
    assert empty["must_include_met"] == "0/2" and empty["correct"] == "no"
