"""한 절 안에서 규칙과 그 예외, 먼저 받을 허락, 이어지는 조치를 묶는다. 모델을 쓰지 않는다.

규칙만 떼어 가르치거나 답하면 위험하므로, 콘텐츠와 찾기가 문장 하나를 쓸 때 함께 보일 문장을 여기서 정한다.
"""
import re

from .flip import parse, topic
from .heads import text_of
from .limits import bounds, conditions

_NEXT = re.compile(r"^\s*(?:[-•*·]\s*)?(?:다만|단,|단 |이때|이 때|이 경우|이런 경우|그 경우|그때|그래도|그러나|하지만|그보다|이보다|예외로|예외:|아니면|안 되면|이후|그렇지|꼭 [가-힣]+야 하면|부득이|어쩔 수 없)")
_AGAIN = re.compile(r"(?:[이가] )?지나도 |[가-힣](?:도|어도|아도) (?:다시 |계속 )?[^,.]{0,14}면 |(?:멈추|그치|꺼지|낫|나아지|가라앉)지 않으면 |지 않아도 |[이가] 아니면 |[가-힣]지 못하면 ")
_ONLY = re.compile(r"때만|경우에만|때에만|날에만")
_ASKS = re.compile(r"(?:허락|승인|허가|확인)(?:을|를)? ?(?:먼저 |미리 |꼭 )?(?:받|얻|맡)|허락 없이|승인 없이")
_DROP = {"합니", "하지", "않는", "않습", "니다", "으로", "에서", "까지", "이상", "이하", "때는", "경우", "있을", "있습", "수있", "먼저", "바로", "다시", "함께", "넘기", "지만", "때만", "시간", "사이", "하는", "하고", "받는", "받습"}
_BULLET = re.compile(r"^\s*(?:[-•*·○▪](?!\d)|\d+[.)](?!\d)|[가-하][.)])\s*")


def bare(sentence):
    """콘텐츠에 쓸 글. 줄 머리의 기호와 줄 안에 적힌 제목을 뗀다. 뗀 제목은 facts.placed가 글 앞에 적는다."""
    return plain(text_of(plain(sentence)))


def plain(sentence):
    """줄 머리의 기호와, 메모에 흔한 끝의 "!!", "제발.."을 뗀 문장."""
    out = re.sub(r"\s*(?:제발|꼭)?[ .!~]{2,}$", "", _BULLET.sub("", sentence))
    return out[1:-1].strip() if re.fullmatch(r"\([^()]+\)", out) else out  # 통째로 괄호에 든 메모


def _words(s):
    """조사와 끝말을 뗀 낱말의 앞부분."""
    out = set()
    for w in re.findall(r"[가-힣]{2,}|[A-Za-z]{2,}", plain(s)):
        w = re.sub(r"(?:에서는|에서|에게|으로|까지만|까지|부터|이나|보다|처럼|에는|은|는|이|가|을|를|에|의|로|와|과|도|만)$", "", w) if len(w) > 2 else w
        if len(w) > 1 and w[:2] not in _DROP:
            out.add(w[:2])
    return out


def _stem(s):
    act = parse(plain(s))
    if act:
        return act.stem[-2:] if len(act.stem) > 1 else act.stem
    m = re.search(r"([가-힣]+?)(?:을|ㄹ|할|를)? 수 (?:있|없)", s)
    return m[1][:2] if m else ""


def _head(s):
    """주제어의 마지막 낱말: "알루미늄 부품은" → "부품"."""
    t = re.sub(r"[은는]$", "", topic(plain(s)).strip())
    t = re.sub(r"(?:에서|에|에게)$", "", t)
    return t.rsplit(" ", 1)[-1] if t else ""


def _kinds(s):
    return {b.kind for b in bounds(s) if b.kind and b.kind not in ("번호", "횟수")}


def _denies(s):
    return bool(re.search(r"지 (?:않|말|마)|금지|(?:면|서는) 안 ", s))


def _allows(s):
    return bool(re.search(r"수 있|도 (?:된|됩|괜찮)", s) or _ONLY.search(s))


def follows(a, b):
    """b가 바로 앞의 a에 이어지는 말인지."""
    return bool(_NEXT.search(b) or _AGAIN.search(plain(b))) or bool(_ONLY.search(b) and not topic(plain(b)))


def pair(a, b):
    """b가 a의 예외이거나 다른 조건인지. 같은 일을 두고 값, 허용, 금지가 갈리는 두 문장이다."""
    shared = _words(a) & _words(b)
    kinds = _kinds(a) & _kinds(b)
    head = _head(a) and _head(a) == _head(b)
    same = _stem(a) and _stem(a) == _stem(b)
    # 주어와 하는 일이 둘 다 다르면 같은 단위의 수가 우연히 있는 것이다
    if kinds and (head or same or shared and (_allows(a) or _allows(b))):
        return True
    if conditions(a) and conditions(b) and {c.kind for c in conditions(a)} & {c.kind for c in conditions(b)} and shared:
        return True
    return bool(shared) and _denies(a) != _denies(b) and (_allows(a) or _allows(b)) and bool(same or head)


def tied(sentences):
    """{문장 번호: 함께 보일 문장 번호들}. 앞뒤 어느 쪽에서 골라도 같은 묶음이 나온다."""
    parent = list(range(len(sentences)))

    def root(n):
        while parent[n] != n:
            n = parent[n]
        return n

    for n, b in enumerate(sentences):
        if n and follows(sentences[n - 1], b):
            # "다만"이 바로 앞이 아니라 더 앞의 규칙에 붙는 일이 있다. 같은 값이나 낱말이 있는 가장 가까운 규칙을 찾는다
            near = [m for m in range(n - 1, -1, -1) if _NEXT.search(b) and pair(sentences[m], b)]
            parent[root(n)] = root(near[0] if near else n - 1)
        else:
            for m in range(max(0, n - 4), n):
                if pair(sentences[m], b):
                    parent[root(n)] = root(m)
    groups = {}
    for n in range(len(sentences)):
        groups.setdefault(root(n), []).append(n)
    return {n: [m for m in g if m != n] for g in groups.values() for n in g}


def asks_first(sentence):
    return bool(_ASKS.search(sentence))
