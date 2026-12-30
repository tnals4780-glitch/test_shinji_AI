"""고정된 파일 위치와 공식 배포본 정보. 모든 경로는 local_ai 아래에 있다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOWNLOADS, CACHE, TMP, LOGS = (ROOT / n for n in ("downloads", "cache", "tmp", "logs"))

BUILD = "b13368"  # llama.cpp v1.2.0의 nightly-tag.txt가 가리키는 빌드
SERVER = ROOT / "runtime" / BUILD / "llama-server.exe"
MODELS = DOWNLOADS / "model"
RUNTIME_ZIP = DOWNLOADS / "runtime" / f"{BUILD}-vulkan.zip"

_HF = "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b/"
_GH = "https://github.com/ggml-org/llama.cpp/releases/download/"
_RAW = "https://raw.githubusercontent.com/ggml-org/llama.cpp/7b923e60af99239b876f33c192b736623ab573cf/"

_HF8 = "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/7c41481f57cb95916b40956ab2f0b139b296d974/"
# (저장 위치, 공식 주소, SHA-256)
FILES = (
    (RUNTIME_ZIP, f"{_GH}{BUILD}/llama-{BUILD}-bin-win-vulkan-x64.zip",
     "77549767d85ad0fa04d8c5823394baad7b24ee032e2f444b065c65d51e125a07"),
    (DOWNLOADS / "runtime" / "LICENSE-llama.cpp", _RAW + "LICENSE", "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d"),
    (MODELS / "Qwen3-8B-Q4_K_M.gguf", _HF8 + "Qwen3-8B-Q4_K_M.gguf",
     "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"),
    (MODELS / "LICENSE-Qwen3-8B", _HF8 + "LICENSE",
     "5de36594c10839788a8c589443a8ef9d8b8d17c65a1b5807206ae037fc36c6bd"),
    # 아래 4B는 비교용이자 그래픽 메모리가 모자란 PC용이다. roles.json에서 고른다.
    (MODELS / "Qwen3-4B-Q4_K_M.gguf", _HF + "Qwen3-4B-Q4_K_M.gguf",
     "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5"),
    (DOWNLOADS / "model" / "LICENSE", _HF + "LICENSE",
     "5de36594c10839788a8c589443a8ef9d8b8d17c65a1b5807206ae037fc36c6bd"),
)
