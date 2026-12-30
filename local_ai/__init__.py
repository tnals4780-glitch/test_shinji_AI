from . import heads
from .errors import GenerationUnavailable
from .facts import organize
from .game import make_game
from .quiz import make_quiz
from .search import about, answer, hurt, search
from .video import make_video

__all__ = ["GenerationUnavailable", "organize", "make_game", "make_quiz", "make_video", "search", "answer", "about", "hurt", "heads"]


def _version():
    """코드나 지시문이 한 글자라도 바뀌면 뒷자리가 달라진다. 품질 시험 결과에는 이 값을 함께 적는다."""
    import hashlib
    from pathlib import Path
    here = Path(__file__).parent
    names = ["check.py", "engine.py", "facts.py", "flip.py", "game.py", "heads.py", "limits.py", "links.py", "photos.py", "quiz.py", "roles.json", "runtime_config.py", "search.py", "text.py", "video.py"]
    return "1.5-" + hashlib.sha256(b"".join((here / n).read_bytes() for n in names)).hexdigest()[:8]


VERSION = _version()
