"""에피소드 형식 검증. validate_episode()가 빈 목록을 돌려주면 게임에서 그대로 실행된다."""
import json
from pathlib import Path

import jsonschema

HERE = Path(__file__).parent
SCHEMA = json.loads((HERE / "episode.schema.json").read_text("utf-8"))
CATALOG = json.loads((HERE / "art_catalog.json").read_text("utf-8"))
_VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


def _say(e):
    n, size = e.validator_value, len(e.instance) if isinstance(e.instance, (str, list)) else 0
    if e.validator in ("minLength", "maxLength"):
        return f"{n}자{' 이상 써 주세요' if e.validator == 'minLength' else '까지 쓸 수 있습니다'}. 지금 {size}자입니다."
    if e.validator in ("minItems", "maxItems"):
        return f"{n}개{' 이상 넣어 주세요' if e.validator == 'minItems' else '까지 넣을 수 있습니다'}. 지금 {size}개입니다."
    if e.validator == "enum":
        return "목록에 있는 것 가운데 골라 주세요."
    if e.validator == "required":
        return "빠진 칸이 있습니다."
    return "내용의 형식이 맞지 않습니다."


def validate_episode(episode, section_keys=None, photos=None):
    """문제 설명(한국어) 목록. section_keys를 주면 근거 절이, photos를 주면 사진 칸의 사진이 있는지 본다."""
    errors = [f"{'/'.join(map(str, e.absolute_path)) or '에피소드'}: {_say(e)}"
              for e in _VALIDATOR.iter_errors(episode)]
    if errors:
        return errors
    images, scenes = CATALOG["images"], CATALOG["scenes"]

    def image(where, key):
        if key not in images:
            errors.append(f"{where}: 그림 목록에 없는 그림 '{key}'")

    def section(where, key):
        if section_keys is not None and key not in section_keys:
            errors.append(f"{where}: 매뉴얼에 없는 근거 절 '{key}'")

    def photo(where, piece):
        if photos is not None and piece.get("photo") and piece["photo"]["key"] not in photos:
            errors.append(f"{where}: 올린 사진에 없는 '{piece['photo']['key']}'")

    image("cover", episode["cover"])
    for n, cut in enumerate(episode["intro"], 1):
        image(f"도입 {n}컷", cut["image"])
    for n, r in enumerate(episode["rounds"], 1):
        at = f"{n}번째 현장"
        scene = scenes.get(r["scene"])
        if scene is None:
            errors.append(f"{at}: 그림 목록에 없는 현장 '{r['scene']}'")
            continue
        items = r.get("items", [])
        spots = [x["spot"] for x in r.get("clues", []) + r.get("actions", []) + items if x.get("spot")]
        for s in spots:
            if s not in scene["spots"]:
                errors.append(f"{at}: '{r['scene']}'에 없는 자리 '{s}'")
        if len(set(spots)) != len(spots):
            errors.append(f"{at}: 같은 자리를 두 번 썼습니다")
        for key in r.get("labels", {}):
            if key not in scene["labels"]:
                errors.append(f"{at}: '{r['scene']}'에 없는 표지판 '{key}'")
        if items:
            if len({x["id"] for x in items}) != len(items):
                errors.append(f"{at}: 항목 id가 겹칩니다")
            if r["play"] == "find" and len({x["wrong"] for x in items}) != 2:
                errors.append(f"{at}: 매뉴얼에 어긋나는 것과 맞는 것이 하나 이상씩 있어야 합니다")
            for n2, x in enumerate(items, 1):
                section(f"{at} 항목 {n2}", x["source_section"])
                photo(f"{at} 항목 {n2}", x)
            image(f"{at} 옳게 했을 때", r["good"]["image"])
            continue
        clues = [c["id"] for c in r["clues"]]
        if len(set(clues)) != len(clues):
            errors.append(f"{at}: 단서 id가 겹칩니다")
        for p in r["pushes"]:
            for a in p["answers"]:
                if a["clue"] not in clues:
                    errors.append(f"{at}: 재촉의 답이 없는 단서 '{a['clue']}'를 가리킵니다")
        choices = [c["id"] for c in r["choices"]]
        if len(set(choices)) != len(choices):
            errors.append(f"{at}: 선택지 id가 겹칩니다")
        if sum(c["correct"] for c in r["choices"]) != 1:
            errors.append(f"{at}: 옳은 선택은 정확히 하나여야 합니다")
        for a in r.get("actions", []):
            if a["choice"] not in choices:
                errors.append(f"{at}: 행동이 없는 선택지 '{a['choice']}'로 이어집니다")
            elif next(c for c in r["choices"] if c["id"] == a["choice"])["correct"]:
                errors.append(f"{at}: 단서를 건너뛰는 행동이 옳은 선택으로 이어집니다")
        for c in r["clues"]:
            section(f"{at} 단서 {c['name']}", c["source_section"])
            photo(f"{at} 단서 {c['name']}", c)
        for c in r["choices"]:
            section(f"{at} 선택지", c["source_section"])
            photo(f"{at} 선택지", c)
            image(f"{at} 결과", c["result"]["image"])
    for rule in episode["lesson"]["rules"]:
        section("배운 규칙", rule["source_section"])
    return errors
