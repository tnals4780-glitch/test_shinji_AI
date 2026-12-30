"""사진 칸: 어느 장면에 무엇을 어떻게 찍어 넣을지 정리 자료와 고정 문구로만 만든다. 모델을 쓰지 않는다."""
import re

from .text import pairs


def _bare(words):
    """띄어쓰기와 부호를 뗀다. 숫자에 붙은 소수점과 부호는 남긴다. "3.5mm"와 "35mm"는 다른 것이다."""
    return re.sub(r"(?<!\d)[.,](?!\d)|(?<=\d)[.,](?!\d)|[^\w.,+±−-]|[-−+±](?!\d)", "", words).lower()


# 다친 몸이나 금방 사라지는 것은 찍어 달라고 하지 않는다. 장비, 도구, 자리만 부탁한다
_NOT_SHOWN = re.compile(r"^(?:눈|손|발|팔|다리|목|입|코|귀|얼굴|머리|몸|피|살|살갗|허리|등|배|김|불|땀|숨|스팀|증기|수증기|연기|불꽃|냄새|가스|공기|바람|소리|환자|사람|동료|상처|먼지|얼음|물)$"
                        r"|물집|피부|눈동자|손가락|손끝|손목|손등|손바닥|발가락|발등|발목|머리카락|화상|상처|부상|핏|출혈|다친|잘린|끼인|쓰러진|감전된|냄새|증기|연기$|불꽃$|구토|의식|호흡|달걀")


class Slots:
    def __init__(self, photos, facts):
        self.photos, self.slots = list(photos or ()), []
        self.names = {}  # 문장 -> 그 문장에서 뽑은 부품, 도구, 수치
        for f in facts:
            if f["kind"] in ("part", "tool", "number"):
                self.names.setdefault((f["source_section"], f["sentence"]), []).append(f)

    def add(self, path, where, rule, *, game=False):
        found = self.names.get((rule["source_section"], rule["sentence"]), [])
        tools = [f["text"] for f in found if f["kind"] == "tool"]
        parts = [f["text"] for f in found if f["kind"] == "part"]
        numbers = [f["text"] for f in found if f["kind"] == "number"]
        things = [t for t in dict.fromkeys(tools + parts) if not _NOT_SHOWN.search(t)]
        tools = [t for t in tools if t in things]
        if game:  # 직원에게 누르라고 하는 물건과 찍어 달라는 물건이 같아야 한다
            things = things[:1]
        if things:
            what, kind = ", ".join(things), "도구" if tools else "부품"
            how = (f"‘{numbers[0]}’ 표시나 눈금이 있으면 읽히게 가까이에서 찍어 주세요." if numbers else
                   "전체 모양과 놓인 자리가 함께 보이게 가까이에서 찍어 주세요.")
        else:
            what, kind = "이 일을 하는 자리: " + re.sub(r"^[\s\-•*·]+(?!\d)", "", rule["sentence"]), "장소"
            how = "작업하는 자리가 한눈에 보이게 몇 걸음 떨어져서 찍어 주세요."
        ask = f"사진에서 ‘{things[0]}’ 있는 곳을 찾아 눌러 보세요." if things else "사진에서 이 일을 하는 자리를 찾아 눌러 보세요."
        self.slots.append({"id": f"slot{len(self.slots) + 1}", "path": path, "where": where, "what": what, "how": how,
                           "kind": kind, "required": game and bool(things), "click": game, "ask": ask[:120] if game else "", "facts": [rule["id"]],
                           "candidates": self._candidates(rule, things)})

    def _candidates(self, rule, things):
        """이름이 문장이나 부품·도구와 맞는 사진만, 잘 맞는 순서로."""
        scored = []
        for p in self.photos:
            name = _bare(p["name"])
            if len(name) < 2:
                continue
            if p["kind"] in ("바른 예", "틀린 예"):  # 상황 사진은 문장 전체와 비교한다
                mine = pairs(p["name"])
                share = len(mine & pairs(rule["sentence"])) / max(len(mine), 1)
                score = share if share >= 0.5 else 0
            else:
                score = len(name) if name in _bare(rule["sentence"]) else max(
                    (len(_bare(t)) for t in things if len(_bare(t)) > 1 and _bare(t) in name), default=0)
            if score:
                scored.append((-score, len(scored), p["key"]))
        return [key for *_, key in sorted(scored)]
