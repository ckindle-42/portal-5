from __future__ import annotations

import json
from typing import Any

from portal.platform.inference.router.cad_conversion import _recover_cad_conversion


def test_recover_explicit_conversion_of_prior_unambiguous_download() -> None:
    answer = {
        "role": "assistant",
        "content": "[Bracket](/api/v1/files/12345678/content/bracket_123.stl)",
    }
    body: dict[str, Any] = {
        "messages": [
            answer,
            {
                "role": "user",
                "content": (
                    "Call convert_cad on the STL filename delivered above "
                    "with to_format='obj' (do not re-run cad_measure)."
                ),
            },
        ]
    }
    call = _recover_cad_conversion(body, {"convert_cad", "cad_measure"})
    assert call is not None
    assert json.loads(call["function"]["arguments"]) == {
        "input_path": "bracket_123.stl",
        "to_format": "obj",
    }

    answer["content"] += "\n[Another](/api/v1/files/abcdef12/content/another.stl)"
    assert _recover_cad_conversion(body, {"convert_cad", "cad_measure"}) is None
