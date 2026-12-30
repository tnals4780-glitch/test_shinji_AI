"""출력 형식과 글 검사 도구."""
import re

from .engine import ROLES, ask


def text(low, high, end=""):
    """한글과 기본 문장부호로 쓰는 글 칸. 숫자와 끝말은 문법으로 막으면 글에 구멍이 생기므로 쓴 뒤에 검사한다."""
    return {"type": "string", "pattern": f"^[가-힣][가-힣0-9 .,?!]{{{low - 1},{high - 1}}}$", "low": low, "high": high, "end": end}


# 이 모델이 되풀이해서 쓰는 틀린 말
_MISTAKES = re.compile(r"다니[ ,]|다시피|른까요|습은|쓰린|[럽겁]아|들이도")


def _check_text(reply, schema):
    for key, rule in schema["properties"].items():
        if "pattern" in rule:
            value = reply[key].strip()
            if key == "name" and len(value) >= rule["high"]:  # 이름은 잘린 끝 낱말만 떼면 쓸 수 있다
                value = value.rsplit(" ", 1)[0]
            reply[key] = value
            if len(value) >= rule["high"] or not value.endswith(rule["end"]):
                raise ValueError(f"{key}: 잘렸거나 끝말이 다름")
            if re.search(r"\d|  |[ㄱ-ㅎ]|정해진 값", value) or _MISTAKES.search(value):
                raise ValueError(f"{key}: 숫자나 빈틈이 있음")


def one_of(options):
    return {"type": "string", "enum": list(options)}


def obj(**props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def list_of(item, low, high):
    return {"type": "array", "items": item, "minItems": low, "maxItems": high}


def pairs(words):
    """조사와 어미가 달라도 비교되도록 단어 안의 두 글자 묶음으로 바꾼다."""
    return {w[i:i + 2] for w in re.findall(r"[가-힣A-Za-z0-9]+", words.lower()) for i in range(len(w) - 1)}


def overlap(a, b):
    """짧은 쪽의 두 글자 묶음 중 겹치는 비율."""
    x, y = pairs(a), pairs(b)
    return len(x & y) / max(min(len(x), len(y)), 1)


# 따로 떨어진 목록 번호. 1. 가. A. (1) 1) ①
_MARK = r"\(?(?:\d{1,3}|[가나다라마바사아자차카타파하]|[A-Za-z])[.)]|[①-⑳㉠-㉻ⓐ-ⓩ]"
_LABEL = r"\s*[\[<(]?\s*(?:그림|사진|표)\s*\d+(?:[-.]\d+)*\s*[\])>.:]*"
# 이름으로 끝나는 말. 여기에 들지 않으면 할 일을 적은 줄일 수 있어 남긴다("그림 2. 전원 차단", "표 3 초과 시 정지")
_NAME = re.compile(r"(?:(?<!스)위치|자리|모습|모양|구조|구조도|구성|구성품|구성도|배치|배치도|명칭|이름|[앞뒤옆윗밑겉안]면|아랫면|단면|단면도|정면|측면|내부|외부|전경|전체|부분|부위|예|예시|보기|목록|종류|일람|일람표|현황|흐름도|순서도|"
                   r"약도|도면|설계도|사진|그림|표|기준|기준표|규격|치수|명단|연락처|비교|비교표|안내도|평면도|회로도|개요)$")


def caption(line):
    """"그림 1. 필터의 앞면"처럼 그림이나 표의 이름만 적힌 줄인지. 가릴 수 없는 줄은 이름이 아니라고 보고 남긴다."""
    m = re.match(_LABEL, line)
    if not m or re.match(r"[가-힣]", line[m.end():]) and line[m.end() - 1].isdigit():  # "그림 1의", "표 2개를"
        return False
    rest = re.sub(r"\([^)]*\)\s*$|[^가-힣A-Za-z0-9)]+$", "", line[m.end():]).strip()
    return not rest or bool(_NAME.search(rest)) and not re.search(r"[.!?。]\s|초과|이상|이하|미만|(?<![가-힣])시(?![가-힣])|[을를] |[가-힣](?:면|때|고) ", rest)


def sentences(body):
    """근거로 쓸 문장. 앱의 facts.sentences와 같은 결과여야 한다. 그림과 표의 이름, 따로 떨어진 목록 번호는 뺀다."""
    return [s.strip() for line in body.split("\n") if not caption(line)
            for s in re.split(r"(?<=[.!?。])\s+", line) if not re.fullmatch(rf"\s*(\d+\.|{_MARK})?\s*|{_LABEL}\s*", s)]


def fill(role, shots, request, schema, check=lambda d: None, seed=0):
    """빈칸 하나를 채운다. shots는 [(요청, 답 JSON 글자)] 예시다. 검사를 끝내 못 넘으면 None."""
    messages = [m for q, a in shots for m in ({"role": "user", "content": q}, {"role": "assistant", "content": a})]
    messages.append({"role": "user", "content": request})
    for attempt in range(ROLES[role]["attempts"]):
        try:
            reply = ask(role, messages, schema, seed + attempt, 400, 0.15 * attempt)  # 다시 쓸 때는 조금 더 다르게
            _check_text(reply, schema)
            check(reply)
            return reply
        except ValueError:  # 잘린 응답, 깨진 JSON, 검사 실패
            continue
    return None
