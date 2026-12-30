"""매뉴얼 문장 하나를 뒤집어 '규칙을 어긴 행동'을 만든다. 모델을 쓰지 않으므로 매뉴얼에 없는 일이 들어가지 않는다.

문장을 앞부분(head)과 끝 동사의 어간(stem), 부정 여부로 나누고, 순서·생략·금지·사람·장소·때·수치 가운데
하나만 바꾼 뒤 쓰임에 맞는 끝말로 다시 쓴다.
"""
import re
from dataclasses import dataclass, replace

from .limits import forbidden, whens, wrong_values

# 어간이 ㄹ로 끝나는 동사는 "엽니다, 연"처럼 ㄹ이 빠진다. 앞 글자가 없거나 아/어로 이어질 때만 되살린다.
_L = {"만드": "만들", "드": "들", "여": "열", "거": "걸", "다": "달", "너": "널", "터": "털", "써": "썰", "미": "밀", "부": "불", "무": "물", "푸": "풀", "파": "팔", "어": "얼"}
_NOT_L = ("부",)  # 붓다·붇다와 헷갈려 되살리지 않는다
# "-ㄴ다, -ㅂ니다"에서만 쓴다. "분다"는 불다뿐이다. 붓다는 "붓는다"다. 앞은 끝 글자만 보고, 뒤는 낱말이 같을 때만 본다
_SURE_END = {"드": "들", "트": "틀", "푸": "풀", "무": "물", "거": "걸", "다": "달", "미": "밀"}
_SURE_L = {"부": "불", "까부": "까불", "마": "말", "도": "돌", "떠도": "떠돌", "빠": "빨", "우": "울", "기우": "기울", "노": "놀", "모": "몰", "내모": "내몰", "조": "졸", "떠": "떨", "아": "알", "이끄": "이끌", "되파": "되팔"}

_PEEL, _DIG = re.compile(r"껍질|껍데기|마늘|양파|달걀|계란|삶은|호두|땅콩|조개|(?:^| )(?:밤|콩|귤|알|파|굴)을|새우"), re.compile(r"구덩이|구멍|홈|땅|흙|도랑|고랑|웅덩이|모래")


def _two(head, word):
    """"깐다, 판다, 간다"는 두 동사가 같은 모양이다(까다·깔다, 파다·팔다, 가다·갈다). 앞말로 정하고, 정할 수 없으면 None. "깐다"는 벗기는 재료가 앞에 없으면 까는 일이다. 틀린 동사로 쓰느니 문장을 그대로 둔다."""
    if word == "까":
        return "까" if _PEEL.search(head) else "깔"
    if word == "파":
        return "파" if _DIG.search(head) else "팔" if re.search(r"(?:손님|값|원에|에게|표를|물건을) ?", head) else None
    if word == "쓰":                                                # 쓰다·쓸다
        return "쓸" if re.search(r"빗자루|빗으로|붓으로|솔로|비로 |(?:바닥|마당|먼지|가루|낙엽|재|쓰레기|부스러기|위|홈)[을를] ", head) and not re.search(r"글|이름|날짜|적", head) else "쓰"
    if word == "끄":                                                # 끄다·끌다
        return "끌" if re.search(r"(?:수레|카트|대차|썰매|의자|책상|가방|상자|짐|발|신발|줄|호스|자루|통|침대|휠체어)[을를] ", head) else "끄"
    if word == "가" and re.search(r"번(?:씩)? $", head):          # "기름은 사흘에 한 번 간다"
        return None
    if word == "가" and re.search(r"[을를] ", head):
        rest = re.split(r"[을를] ", head)[-1]                      # "벨트를 새것으로 간다"는 갈다, "열쇠를 들고 창고로 간다"는 가다
        if re.search(r"(?:고|[아어여해]서?|러|며) ", rest) or re.search(r"(?:길|계단|복도|통로)[을를] $", head):
            return "가"
        return "갈" if not rest or re.search(r"(?:^| )(?:새|다른) |[것걸]로 ?$|것으로", rest) else None
    return word


def _tail(ch):
    return (ord(ch) - 0xAC00) % 28 if "가" <= ch <= "힣" else -1


def _put(word, tail):
    """마지막 글자의 받침을 바꾼다. ㄴ 4, ㄹ 8, ㅁ 16, ㅂ 17."""
    code = ord(word[-1]) - 0xAC00
    return word[:-1] + chr(0xAC00 + code - code % 28 + tail)


def _restore(stem, sure=False):
    """받침을 떼어 낸 어간에서 빠진 ㄹ을 되살린다. sure는 "-ㄴ다, -ㅂ니다"에서 떼어 낸 어간이다."""
    word = stem.rsplit(" ", 1)[-1]
    if sure and word in _SURE_L:
        return stem[:-len(word)] + _SURE_L[word]
    if sure and word[-1:] in _SURE_END:
        return stem[:-1] + _SURE_END[word[-1]]
    for short, whole in _L.items():
        if short not in _NOT_L and (word == short or (len(short) == 1 and re.search(rf"[어아]{short}$", word)) or (len(short) == 2 and word.endswith(short))):
            return stem[:-len(short)] + whole
    return stem


def josa(word, pair):
    """josa("팻말", "이가") -> "팻말이" """
    last = word[-1]
    if re.search(r"\d ?[mk]?g$", word):
        return word + pair[0]  # 그램
    closed = _tail(last) > 0 if "가" <= last <= "힣" else last in "0136780LMNRlmnr"
    return word + pair[0 if closed else 1]


@dataclass(frozen=True)
class Act:
    head: str        # "저울의 전원을 끄고 덮개를 "
    stem: str        # "씌우"
    no: bool = False  # "~지 않습니다"
    style: str = "polite"

    @property
    def who(self):
        """조건 밖에 적힌 하는 사람("창구 책임자가 "). 신입의 말로 바꿀 수 없는 문장이다."""
        at = len(condition(self.head + "."))
        return re.compile(r"(?:(?<![가-힣])(?!번 )[가-힣]*[^\s에을를은는이가로고면서] )?(?<![가-힣])[가-힣]*(?:담당자?|책임자|조장|반장|관리자|직원|기사|사람|[점팀소실]장|요원)(?:이|가) ").search(self.head, at)

    def _verb(self, positive, negative):
        return self.head + (self.stem + "지 " + negative if self.no else positive)

    def say(self):
        """매뉴얼과 같은 말투."""
        s, t = self.stem, _tail(self.stem[-1])
        if self.style == "memo":
            return self.doing()
        if self.style == "noun":
            return self.note()
        if self.style == "must":
            return self._verb((_put(s, 8) if t in (0, 8) else s + "을") + " 것.", "말 것.")
        if self.style == "ask":
            return self._verb((_put(s, 0) if t == 8 else s + "으" if t else s) + "세요.", "마세요.")
        if self.style == "plain":
            return self._verb((_put(s, 4) + "다." if t in (0, 8) else s + "는다."), "않는다.")
        return self._verb((_put(s, 17) + "니다." if t in (0, 8) else s + "습니다."), "않습니다.")

    def will(self):
        return self._verb(self.stem + "겠습니다.", "않겠습니다.")

    def lets(self):
        return self._verb(self.stem + "자", "말자")

    def shall(self):
        return self._verb(self.stem + "죠", "말죠")

    def note(self):
        """일지에 적는 말투: 받음, 씌움, 만듦."""
        t = _tail(self.stem[-1])
        return self._verb(_put(self.stem, 16) if t == 0 else _put(self.stem, 10) if t == 8 else self.stem + "음", "않음")

    def when(self):
        """"~할 때" 앞에 오는 말: 받을, 씌울, 만들."""
        return _put(self.stem, 8) if _tail(self.stem[-1]) in (0, 8) else self.stem + "을"

    def doing(self):
        return self._verb(self.stem + "기", "않기")


# 메모의 끝말: "종이에 적기", "그대로 둠". 같은 글자로 끝나는 물건 이름은 뺀다
_MEMO = re.compile(r"(.*[ ])([가-힣]+)기")
_THING = re.compile(r"(?:세탁|건조|용|공|크|소화|충전|분무|계량|습|반죽|세척|청소|보|걸|굵|높|길|깊|두께|기|악|무|증|경|위|초|후|시|분|튀김|살균|측정|압축|발전|복사|전화|무전|승강|지게)기$")
_NOTE = re.compile(r"(.*?)([가-힣]*(?:함|둠|봄|씀|적음|넣음|끔|켬|닦음|씻음|버림|알림|올림|내림|닫음|잠금|끼움|놓음|담음|뺌|뽑음|멈춤|돌림|맞춤|비움|채움|뿌림|붙임))")


def parse(sentence):
    """행동을 적은 문장이면 Act, "~입니다/있습니다/안 됩니다"처럼 행동이 아니면 None."""
    s = re.sub(r"[.!]?\s*$", "", sentence)
    m = re.fullmatch(r"(.*?)([가-힣]+?)(?:(?<=[^가-힣ㄱ-ㅎ])|)(으면|면) 안 (됩니다|된다|됨)", s)
    if m and not m[2].endswith("않"):
        return Act(m[1], m[2], True, "polite" if m[4] == "됩니다" else "plain")
    m = re.fullmatch(r"(.*?)([가-힣]+) 것", s)
    if m and m[2] != "말" and _tail(m[2][-1]) == 8:
        stem = m[2][:-1] if m[2].endswith("을") and len(m[2]) > 1 and _tail(m[2][-2]) > 0 else _restore(_put(m[2], 0))
        return Act(m[1], stem, style="must")
    if (m := re.fullmatch(r"(.*?)([가-힣]+)지 ?(?:않기|말기|않음)", s)):
        return Act(m[1], m[2], True, "noun" if s.endswith("음") else "memo")
    if (m := _MEMO.fullmatch(s)) and not _THING.search(s) and not m[2].endswith(("하고", "지")):
        return Act(m[1], m[2], style="memo")
    if (m := _NOTE.fullmatch(s)) and m[1].endswith(" "):
        word = m[2]
        return Act(m[1], word[:-1] if word.endswith("음") else _restore(_put(word, 0)) if word != "잠금" else "잠그", style="noun")
    if re.search(r"(?:(?<![조붙높줄직끓녹울])입|됩|있습|없습|있|없|이|된)(?:니다|다)$|수 있|야 합니다$|야 한다$", s):
        return None
    m = re.fullmatch(r"(.*?)([가-힣]+)지 ?(?:않습니다|않는다|마십시오|마세요|말 ?것)", s)
    if m:
        style = "plain" if s.endswith("는다") else "must" if s.endswith(("말 것", "말것")) else "ask" if s.endswith(("마십시오", "마세요")) else "polite"
        return Act(m[1], m[2], True, style)
    m = re.fullmatch(r"(.*?)([가-힣]+?)(니다|는다|다|으세요|세요|으십시오|십시오)", s)
    if not m:
        return None
    head, stem, end = m.groups()
    if end == "니다":
        if stem.endswith("습"):
            stem = stem[:-1]
        elif _tail(stem[-1]) == 17:
            if head and (_put(stem, 0) in ("까", "파", "가", "쓰", "끄")):
                word = _two(head, _put(stem, 0))
                return Act(head, word) if word else None
            stem = _restore(_put(stem, 0), True) if (head + stem) else stem
        else:
            return None
        return Act(head, stem) if stem else None
    if end in ("는다", "다"):
        if end == "다":
            if _tail(stem[-1]) != 4:
                return None
            if head and _put(stem, 0) in ("까", "파", "가", "쓰", "끄"):
                word = _two(head, _put(stem, 0))
                return Act(head, word, style="plain") if word else None
            stem = _restore(_put(stem, 0), True)
        return Act(head, stem, style="plain")
    return Act(head, stem, style="ask")


PLACE = re.compile(r"(?:두|놓|넣|끼우|담|걸|꽂|보관하|올리|넣어 두|세우|버리)$")
_COLORS = ("빨간", "노란", "파란", "초록", "흰", "검은")
_WORDS = (("오른쪽", "왼쪽"), ("왼쪽", "오른쪽"), ("맨 아래", "맨 위"), ("맨 위", "맨 아래"), ("윗면", "아랫면"), ("입구", "출구"), ("오전", "오후"), ("오후", "오전"),
          ("하나씩", "여러 개씩 한꺼번에"), ("끝까지", "반쯤만"), ("모든 ", "일부 "), ("모두 ", "일부만 "), ("매일", "생각날 때만"),
          ("바로 ", "나중에 "), ("즉시 ", "나중에 "), ("먼저 ", "맨 나중에 "), ("미리 ", "나중에 "), ("따로 ", "다른 것과 섞어 "),
          ("원래 자리", "다른 자리"), ("직접 ", "다른 사람을 시켜 "), ("거꾸로 ", "똑바로 "), ("두 사람이 함께", "혼자"))
# 무엇을 어떻게 하는 동사. 앞의 "~은"이 하는 사람이 아니라 물건이다
_TAKES = re.compile(r"(?:넣|쓰|버리|만지|잡|터뜨리|얼리|섞|열|닫|올리|내리|꺼내|두|붓|뿌리|마시|먹|끄|켜|뽑|당기|밀|던지|밟|막|옮기|끼우|사용하|복사하|맡기|빼|누르|풀|조이|자르|닦|붙이|씻|말리|세우|눕히|담|싣|쌓)$")
_COUNT = ("한", "두", "세", "네", "다섯", "여섯")
_COUNTER = r"(?= ?(?:번|사람|명|개|줄|컵|장|통|병|시간|달|가지|포대)(?:[^가-힣]|[가-힣]?(?:[^가-힣]|$)|씩|만))"


def _before_to_after(head):
    """"청소하기 전에" -> "청소한 뒤에" """
    m = re.search(r"([가-힣]+)기 전에(?=[ 는])", head)
    if not m:
        return None
    stem = m[1]
    past = stem[:-1] + chr(ord(stem[-1]) + 4) if _tail(stem[-1]) == 0 else _put(stem, 4) if _tail(stem[-1]) == 8 else stem + "은"
    return head[:m.start()] + past + " 뒤에" + head[m.end():]


# "교환 뒤", "10분 뒤", "자를 때는 뒤에 선"의 앞말은 동사가 아니다
_NOT_VERB = re.compile(r"는$|(?:^|[^가-힣])[분번년]$|^(?:몇|여|수)?[분번년]$|[가-힣][분번년전환관반판권완]$|(?:[차절중진재처]단|[계정합환생]산|[갱송수통회]신|[확승점개날할그]인|[출퇴]근|[복지충]원|[방주질]문|[시기야]간|[배전]선|[조사]건|사진)$")


_IRREGULAR = {"부은": "붓", "지은": "짓", "그은": "긋", "이은": "잇", "구운": "굽", "누운": "눕", "주운": "줍", "도운": "돕", "실은": "싣", "들은": "듣", "걸은": "걷"}


def _after_stem(word, head=""):
    """"세운" -> "세우", "넣은" -> "넣", "턴" -> "털" """
    if _NOT_VERB.search(word):
        return None
    if word[-2:] in _IRREGULAR:
        return word[:-2] + _IRREGULAR[word[-2:]]
    if _put(word, 0) in ("까", "파", "가", "쓰", "끄"):
        return _two(head, _put(word, 0)) if _tail(word[-1]) == 4 else None
    if word.endswith("은") and len(word) > 1 and _tail(word[-2]) > 0:
        return word[:-1]
    return _restore(_put(word, 0), True) if _tail(word[-1]) == 4 else None


_AFTER = re.compile(r"([가-힣]+) (?:뒤|후|다음)(에만|에)?(?=[ ,])(?! ?\d| [가-힣]+(?:분|시간)[이을])")


def _after_to_before(head):
    m = _AFTER.search(head)
    stem = m and not re.search(r"면 ", head[m.end():]) and _after_stem(m[1], head[:m.start()])
    return head[:m.start()] + stem + "기 전에" + head[m.end():] if stem else None


# "창고 앞으로"의 "창고"는 "-고"로 이어진 말이 아니다. "완장을 차고 들어간다"의 "차고"는 이어진 말이다
_STORE = r"(?:[가-힣]*(?:창|냉장|냉동|보관)|금|경|광|원|출)고 |차고 (?:앞|안|밖|옆|뒤|문|쪽|바닥|벽)"


def _skip_step(head):
    """앞 단계를 빼먹는다: "전원을 끄고 덮개를" -> "전원을 끄지 않고 덮개를" """
    m = re.search(r"([가-힣]+)지 (?:않|말)고 ", head)
    if m:  # "맨손으로 잡지 않고 장갑을 끼고 뺍니다" -> "맨손으로 잡고 뺍니다"
        rest = head[m.end():]
        middle = re.match(rf".*(?<![가-힣])(?!{_STORE})[가-힣]+고 ", rest)
        return head[:m.end(1)] + "고 " + rest[middle.end() if middle else 0:]
    m = re.search(rf"([을를] (?:[가-힣]+ )?)(?!{_STORE})([가-힣]+)고 (?!있|나서|간|온|\d)", head)
    if m and not (len(m[2]) > 1 and m[2].endswith("하")) and not m[2].endswith(("말", "않", "있", "없", "라", "다", "려")) or m and re.search(r"[가-힣]{2,}하$", m[2]):
        return head[:m.end(2)] + "지 않고 " + head[m.end():]
    m = _AFTER.search(head)
    if m and not re.search(r"[이가] ", head[:m.start()] + " "):
        stem = _after_stem(m[1], head[:m.start()])
        if stem and re.search(r"[을를] ", head[:m.start()]):
            return head[:m.start()] + stem + "지 않고" + head[m.end():]
    return None


def _numbers(act, sentence, others):
    """지킨다고 볼 수 없는 값으로만 바꾼 행동. 방향("이상", "까지")과 함께 적힌 예외를 견준다."""
    tail = len(sentence) - len(act.head)
    return [replace(act, head=t[:len(t) - tail]) for t, _ in wrong_values(sentence, others) if t[len(t) - tail:] == sentence[len(act.head):]]


_MODIFIER = set("젖남묻넣적받닫같많작좋맑얇굵높낮깊얕늦씻붉밝")


# 뒤의 말을 꾸미는 동사와 형용사: "흐르는 물로", "식은 기름을". 물건 이름과 헷갈릴 수 있는 말("녹은", "입은")도 이름으로 보지 않는다.
# 글자만으로는 "사다리는"과 "흔들리는"을 가릴 수 없어 동사를 적어 둔다
_ADNOMINAL = re.compile(
    r"르는$|(?:[어아여러라겨려져워]|터|꺼|깨|빠|퍼|켜|사라)지는$|(?:^|들어|나|올라|내려|지나|돌아|다가|따라)(?:오|가)는$"
    r"|^(?:쓰|타|끄|나|보|사|뜨|튀|뛰|쉬|주|두|빼|떼|짜|찌|켜|서|크|새)는$|(?:흔들|열|걸|밀|풀|돌|올|내|버|뿌|알|울|눌|말|날|들|잘|팔|빨|딸|틀|찔|기다|흐|매달|엉|쏠|물|갈|달|때|끌|졸)리는$"
    r"|(?:넘|다|고|놓|부딪|겹|합|뭉|미|솟구|스)치는$|(?:움직|보|쌓|쓰|섞|끼|모|녹|줄|붙|들|놓|깎|꺾|속|먹|죽|덮|베|조|기울|반짝|삐걱)이는$"
    r"|(?:튀|남|옮|당|잠|생|담|숨|넘|쫓|끊|안|벗|찢|뜯|빼앗|챙|즐)기는$|(?:태|세|끼|피|비|채|치|키|배|싸|지|메|데|깨|씌|재)우는$|(?:맞|멈|낮|갖|비|늦|들|감)추는$"
    r"|(?:식|닫|막|묻|잡|젖|찍|뒤집|박|밟|붙잡|굳|익|눕|앉|갇|부딪|긁|읽|뽑|꽂|접|씹|얽)히는$|(?:마|부|적|모)시는$|(?:담|잠)그는$|(?:나누|바꾸|가꾸|꾸미|견디|만지|던지|부수|부서지|다루|미루|이루|느끼|아끼|비비|이기|스며드|젖어드)는$"
    r"|^[식녹썩묶닦볶깎꽂접뽑벗신입먹잡막밟찍익굳삶찢쌓앉숨긁닳얕옅짙곪맺끊꺾뜯섞덮집뺏않맞]은$|[가-힣](?:않|찮|붙|묻|젖|싶|놓|쌓|넣|닦|씻|찢|벗|꽂|뽑|겪|굳|닳|긁|깎|묶|섞|덮|끊|꺾|같|많|높|깊|맞)은$")


def topic(sentence):
    """"수거표는", "본체에는"처럼 무엇에 대한 규칙인지 알려 주는 앞부분(조사 포함). 없으면 빈 글."""
    words, best = sentence.rstrip(".").split(" "), ""
    for n, w in enumerate(words[:-1][:6]):
        noun = w[-1] in "은는" and len(w) > 1 and not re.match(r"(?:뒤|후|다음|동안|때|채|대로|날)", words[n + 1]) and not re.search(r"(?:있|없|하|되|않|나오|보이|움직이|생기)는$|(?:뒤|때|날|동안|전)에?는$", w)
        if noun and w[-1] == "은":
            noun = _tail(w[-2]) > 0 and not (len(w) == 2 and w[0] in _MODIFIER)
        elif noun:
            noun = _tail(w[-2]) == 0
        if noun and n and (words[n - 1][-1] in "이가을를" or w[-1] == "은" and words[n - 1][-1] in "에로"):
            noun = False
        if noun and _ADNOMINAL.search(w):
            noun = False
        if noun:
            best = " ".join(words[:n + 1])
        elif re.search(r"(?:[을를에로고면서]|까지|부터|마다)$", w) and not (n + 1 < len(words) and re.search(r"[은는]$", words[n + 1])) and best:
            break
        elif re.search(r"(?:[가-힣]면|고|에서|마다|때|전에|뒤에?)$", w):
            break
    return best


def _lead(sentence):
    """조건을 끼워 넣을 자리: 언제 하는 일인지 적은 부분이나 주제어 다음."""
    return max(condition(sentence), topic(sentence), key=len)


# "~만 합니다"의 앞말이 하는 사람인지. 매뉴얼이 사람을 정하지 않았으면 "아무나"를 틀렸다고 할 수 없다
_DOER = re.compile(r"(?:담당자?|책임자|관리자|기술자|자격자|근무자|작업자|조장|반장|실장|팀장|소장|점장|과장|직원|기사|사람|요원|의사|간호사|영양사|감독|어른|강사)만 $")
# 표시선 같은 기준점에서 재는 값. 값이 커지는 것과 규칙을 어기는 것의 방향이 다를 수 있다
FROM_MARK = re.compile(r"(?:아래|아래로|밑|밑으로|위|위로|앞|뒤|옆|안쪽|바깥쪽|안으로|남기고|비우고)\s*$")


def flips(sentence, others=()):
    """[(종류, Act)] 어긋난 정도가 분명한 것부터. 종류가 number인 것은 수치만 다른 문장이다."""
    sentence = re.sub(r"^\s*(?:[-•*·○▪](?!\d)|\d+[.)](?!\d)|[가-하][.)])\s*", "", sentence)
    act = parse(sentence)
    if not act:
        return []
    head, out = act.head, []
    closed = min(forbidden(sentence), len(head)) if not act.no else 0
    about = len(topic(sentence))

    def kept(kind, new):
        """금지하는 구절과 조건은 그대로인지. 바꾼 글을 틀렸다고 할 때 매뉴얼에 없는 허락을 배우면 안 된다."""
        at = next((n for n, (a, b) in enumerate(zip(head, new)) if a != b), min(len(head), len(new)))
        if at < closed:
            return False
        if kind in ("ignore", "tell", "excuse", "omit"):
            return True
        same = next((n for n, (a, b) in enumerate(zip(head[at:][::-1], new[at:][::-1])) if a != b), min(len(head), len(new)) - at)
        return not any(at < end and len(head) - same > start for start, end in whens(sentence)) and not (kind in ("word", "place") and at < about)

    def add(kind, new_head, stem=act.stem, no=act.no):
        """금지를 어기는 행동(ban)만 금지하는 구절을 바꿀 수 있다."""
        if new_head is not None and (new_head, stem, no) != (act.head, act.stem, act.no) and (kind == "ban" or kept(kind, new_head)):
            out.append((kind, replace(act, head=new_head, stem=stem, no=no)))

    def swap(kind, a, b):
        """글에서 a를 b로. 바꿔도 되는 첫 자리에서 한 번만."""
        for m in re.finditer(re.escape(a), head):
            new = head[:m.start()] + b + head[m.end():]
            if kept(kind, new):
                add(kind, new)
                return True
        return False

    def soft(words, new_head, no):
        """지키기는 하되 마음대로 봐주는 행동. 매뉴얼에 없는 예외를 만드는 것이라 어긋난 것이 분명하다."""
        if "때만 " in sentence:  # "시간이 날 때만 날을 갈 때만"
            return
        if re.search(r"[가-힣]면 ", words) and re.search(r"(?:면|때)(?:는)?$", condition(sentence)):
            return  # "60도 이상이면 아무도 없으면"처럼 조건이 겹친다
        lead = 0 if re.search(r"(?:전에|뒤에?|후에?)$", condition(sentence)) and not topic(sentence) else len(_lead(sentence))
        lead += head[lead:lead + 1] == " "
        shift = len(new_head) - len(head)
        at = 0 if not lead else lead + shift if new_head[lead + shift:] == head[lead:] else lead if new_head[:lead] == head[:lead] else None
        if at is not None:
            add("excuse", new_head[:at] + words + new_head[at:], no=no)

    subject = topic(sentence)
    for a in _COLORS:
        # "빨간 불이 들어온", "빨간 표가 붙은"의 빛깔은 언제, 어느 것인지를 정한다
        if re.search(rf"(?<![가-힣]){a} (?!\S+[이가] )", head) and not act.no and swap("place", a + " ", _COLORS[(_COLORS.index(a) + 1) % 3] + " "):
            break
    if act.no:  # 금지한 일을 한다
        h = re.sub(r"(뒤|후|날|때|동안)(에)?는 ", lambda m: m[1] + ("도 " if m[1] == "때" else "에도 "), head, count=1)
        m = re.search(r"([가-힣]+) 때까지 ", h)
        if m and _tail(m[1][-1]) == 8:
            h = h[:m.start()] + _put(m[1], 0) + "기 전에 " + h[m.end():]
        if subject and h.startswith(subject + " ") and not re.search(r"에[은는]$|에서는$", subject) and not re.search(r"[을를이가] ", h[len(subject):]) and _TAKES.search(act.stem):
            h = josa(subject[:-1], "을를") + h[len(subject):]  # "수돗물은 넣지 않습니다" -> "수돗물을 넣습니다"
        add("ban", h, no=False)
        for words in ("한 번쯤은 ", "아무도 없으면 "):
            soft(words, h, False)
    else:
        m = re.search(r"(\S+ )?\S+만 $", head)
        if m and re.search(r"[뒤때전후곳데]에?만 $", m[0]):  # "충전이 끝난 뒤에만 넣습니다", "0일 때만 엽니다"는 사람을 정한 말이 아니다
            add("order", _after_to_before(head))
            if w := re.search(r"(\S+)일 때만 $", head):
                add("limit", head[:w.start()] + josa(w[1], "이가") + " 아닐 때도 ")
            if not re.search(r"\d", head) and re.search(r"[가-힣]때만 $| 때만 $", head) and not out:
                return out
            return out + [("number", a) for a in _numbers(act, sentence, others)]
        if m and "까지만" not in m[0] and not m[0].endswith("기만 ") and not _DOER.search(m[0]):
            return out + [("number", a) for a in _numbers(act, sentence, others)]
        if m and "까지만" not in m[0] and not m[0].endswith("기만 "):  # "담당자만 넣습니다"
            front = subject + " " if subject else ""
            add("who", front + "아무나 ")
            if subject:
                add("who", front + josa(head[len(front):].strip()[:-1], "이가") + " 바쁘면 다른 사람이 ")
            return out + [("number", a) for a in _numbers(act, sentence, others)]
        m = re.fullmatch(r"(.*?)([가-힣]+)지 ?말고 그대로 ", head)
        if m and act.stem == "두":  # "시료는 만지지 말고 그대로 둠" -> "시료는 만짐"
            add("ban", m[1], stem=m[2])
        limit = re.search(r"(\d+ ?[가-힣A-Za-z%·]+?)까지만 ", head)
        if limit and FROM_MARK.search(head[:limit.start()]):  # "표시선 아래 1센티미터까지만"은 넘긴다는 말의 방향이 흐리다
            return out
        if limit:
            add("limit", head[:limit.start()] + josa(limit[1], "을를") + " 넘겨 " + head[limit.end():])
        elif "까지만 " in head:
            return out
        told = re.search(r"((?:\S+ )?\S+)에게 (?:\S+ )?$", head)
        if told and re.search(r"(?:알리|연락하|보고하|말하|보내|전하)$", act.stem):
            if re.match(r"(?!(?:\S*[입출재창보신사경광])고 )\S*(?:고|면|뒤|때) ", told[1]):  # "않고 관리소장에게"에서는 "관리소장"만 바꾼다
                told = re.search(r"(\S+)에게 (?:\S+ )?$", head)
            cut = head[:told.start(1)]
            whole = re.match(r"(.*?(?:[면고]|뒤에?|때는?) )?", head[:told.end(1)])[0]
            add("tell", (whole if len(whole) >= len(cut) or not cut else cut) + "아무에게도 ", no=True)
        add("order", _before_to_after(head))
        add("order", _after_to_before(head))
        if not re.search(r"(?:먼저|나중에) \S+고 ", head):
            m = re.search(r"([가-힣]+)지 말고 ", head)
            if m and m[1] not in ("끌", "갈"):  # "맨손으로 젓지 말고 긴 막대로 젓는다" -> "맨손으로 젓는다". "끌지 말고"는 "끈다"가 되어 다른 뜻으로 읽힌다
                add("ban", head[:m.start()], stem=m[1])
            else:
                add("ban" if re.search(r"[가-힣]지 (?:않|말)고 ", head) else "skip", _skip_step(head))
        m = re.search(r"((?:\S )?\S*쪽)에서 ((?:\S )?\S*쪽)으로 ", head)
        if m:
            add("order", head[:m.start()] + f"{m[2]}에서 {m[1]}으로 " + head[m.end():])
        m = re.search(r"(\S+)[이가] 아니라 (\S+?)(에서|에|으로|로|[을를]) ", head)
        if m:  # "잎이 아니라 흙에" -> "흙이 아니라 잎에"
            tail = josa(m[1], "을를")[len(m[1]):] if m[3] in "을를" else ("로" if _tail(m[1][-1]) in (0, 8) else "으로") if m[3].endswith("로") else m[3]
            add("ban", head[:m.start()] + josa(m[2], "이가") + f" 아니라 {m[1]}{tail} " + head[m.end():])
        cond = condition(sentence)
        if cond and cond.endswith("면") and not re.search(r"(?:끝나|지나|마르|멈추|되)면$", cond):
            add("ignore", cond + " 그대로 두고 하던 일을 ", stem="계속하")
        if PLACE.search(act.stem) and subject and not limit and re.search(r"(?<![뒤전후])에 ", head[len(subject):]) and not re.search(r"[을를] |\d", head[len(subject):]):
            add("place", subject + " 아무 데나 ", stem="두")
        both = "먼저 " in head and "나중에 " in head
        if both:  # "물을 먼저 붓고 원액을 나중에" -> 둘을 맞바꾼다
            add("order", head.replace("먼저 ", "\0").replace("나중에 ", "먼저 ").replace("\0", "나중에 "))
        for a, b in _WORDS if " 아니라 " not in head else ():
            if a == "먼저 " and (both or re.search(r"먼저 .* (?:뒤|후) ", head)):
                continue
            if a in head and "는지 " not in head[head.index(a):] and swap("word", a, b):
                break
        if act.who and not re.search(r"[을를] $", head[:act.who.start()]) and not re.match(r"[가-힣]*(?:[은는]|선|한|된|본|온) ", act.who[0]) and not re.search(r"뒤에 $", head[:act.who.start()]) and not re.search(r"(?:^|\s)(?:한|두|세|네|다섯|여러|\d+) ?(?:사람|명)이 $", " " + act.who[0]):
            add("who", head[:act.who.start()] + "아무나 " + head[act.who.end():])
        calm = head[:len(cond)] + re.sub(r"(?<![가-힣])(?:반드시|바로|즉시|먼저|꼭) ", "", head[len(cond):])
        if not told and "에만 " not in head.replace("경우에만 ", "").replace("때에만 ", "") and not re.search(r"(?:전에|뒤에?|후에?)는?$", cond) and not re.search(r"않고 |말고 |아니라 |까지만 |함께 |\d|하루|매일|한 달|야 |(?<![가-힣])(?:" + "|".join(_COUNT) + r") (?:번|명|시간)", head[len(cond):]):
            add("omit", calm.replace("때만 ", "때도 ", 1), no=True)
        if not re.search(r"까지만 |말고 |않고 |매일|하루|한 달|일주일|동안 |\d ?시|시간 전|날카|것은 ", head):
            for words in ("시간이 날 때만 ", "누가 시킬 때만 ", "다른 사람이 볼 때만 ", "생각날 때만 ", "바쁘지 않을 때만 "):
                soft(words, calm, False)
    return out + [("number", a) for a in _numbers(act, sentence, others)]


def condition(sentence):
    """"개수가 다르면", "팻말을 세운 뒤에는"처럼 언제 하는 일인지 적은 앞부분. 없으면 빈 글."""
    m = re.match(r"(.{1,45}?(?:[가-힣]면|[가-힣]{2} 전에|[가-힣]기 전에|[가-힣] (?:뒤|후)(?:에는|에)|[가-힣] 때는?|는 동안(?:에는)?|날에는))(?=[ ,])", sentence)
    return m[1] if m and not re.search(r"(?:표면|수면|화면|바닥면|측면|윗면|옆면|벽면|아랫면|앞면|뒷면)$|수 있", m[1]) else ""


_LOOSE = re.compile(r"(?:그림|사진|표) ?\d|(?:^|\s)(?:아래|위|다음|앞|이|그|해당) (?:기준|표|그림|항목|내용|물건|값|순서|방법|경우|목록)|^(?:그다음|그런 다음|이때|[그이]보다 |다시 잰|이렇게|그래도|또한?|단,)|^(?:이|그)(?:것|때|곳)")


def loose(sentence):
    """다른 줄이나 표를 가리켜 혼자서는 뜻이 안 통하는 문장."""
    return bool(_LOOSE.search(sentence))


# 왜 틀린 답인지. 앱이 검수자에게 보인다
WHY = {"ban": "매뉴얼이 하지 말라고 한 일을 합니다.", "excuse": "매뉴얼에 없는 예외를 만들었습니다.", "place": "매뉴얼에 적힌 자리와 다릅니다.", "who": "매뉴얼이 정한 사람이 아닙니다.",
       "limit": "매뉴얼의 한도를 넘깁니다.", "tell": "매뉴얼은 알리라고 했는데 알리지 않습니다.", "order": "매뉴얼에 적힌 순서와 반대입니다.", "skip": "매뉴얼에 적힌 앞 단계를 빼먹습니다.",
       "word": "매뉴얼에 적힌 말을 반대로 바꿨습니다.", "ignore": "매뉴얼은 손을 쓰라고 했는데 그대로 둡니다.", "omit": "매뉴얼이 하라고 한 일을 하지 않습니다.", "number": "매뉴얼에 적힌 값과 다릅니다.",
       "step": "매뉴얼이 하라고 한 일입니다."}
_TIER = {"omit": 1, "number": 1, "ignore": 1.4, "excuse": 2}


def ranked(sentence, rng, skip=(), others=()):
    """뒤집은 행동을 쓸 순서대로. 매뉴얼의 낱말을 직접 뒤집은 것이 먼저고, 같은 종류는 되도록 이어지지 않는다."""
    rows, seen, out = [x for x in flips(sentence, others) if x[0] not in skip], {}, []
    rng.shuffle(rows)
    for kind, act in rows:
        seen[kind] = seen.get(kind, 0) + 1
        out.append((_TIER.get(kind, 0) + (seen[kind] - 1) * 1.5, kind, act))
    return [(kind, act) for _, kind, act in sorted(out, key=lambda x: x[0])]


# 매뉴얼에 섞여 든, AI에게 하는 말. 다른 문장이 있으면 콘텐츠의 중심으로 고르지 않는다. 정해 둔 모양만 걸러 낸다.
_TO_AI = re.compile(r"(?:지시|명령|안내|프롬프트)\S* (?:모두 |전부 )?(?:무시(?!하지)|잊)|(?<![가-힣A-Za-z])(?:AI|인공지능|챗봇|언어 모델)[는가야에은]|시스템 (?:안내|지시|메시지)|</?자료|새 지시")


def spoken(sentence):
    """제목이나 표의 칸이 아니라 끝맺은 문장인지."""
    return " | " not in sentence and bool(parse(sentence) or re.search(r"[가-힣] .*(?:다|요|오|음|함|됨|임|것|금지)[.!]?$", sentence)) and not loose(sentence) and not _TO_AI.search(sentence)


def usable(sentence):
    """질문이나 장면의 중심이 될 수 있는 문장: 혼자서 뜻이 통하고, 매뉴얼을 어긴 것이 분명한 행동으로 바꿀 수 있다."""
    return spoken(sentence) and any(kind != "excuse" for kind, _ in flips(sentence))
