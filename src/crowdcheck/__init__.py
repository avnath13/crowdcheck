"""crowdcheck - Community Notes for AI agents.

Before your agent states a claim, ``crowd_check`` maps who agrees, who
disputes, how sure the signal is, and where the money sits - engagement-weighted
and cited, from the last 30 days.

    from crowdcheck import crowd_check
    cmap = crowd_check("AI agents will replace most junior dev jobs by 2027", demo=True)
    print(cmap.consensus, cmap.confidence)

Powered by the last30days engine: https://github.com/mvanhorn/last30days-skill
"""

from .native import NativeProvider
from .pipeline import crowd_check, normalize_claim
from .schema import (
    ContestationMap,
    Coverage,
    Evidence,
    MarketSignal,
    Position,
    Stance,
)
from .stance import PromptedLLMClassifier, openai_compatible_complete

__version__ = "0.1.0"
__all__ = [
    "crowd_check",
    "normalize_claim",
    "ContestationMap",
    "Evidence",
    "Position",
    "MarketSignal",
    "Coverage",
    "Stance",
    "NativeProvider",
    "PromptedLLMClassifier",
    "openai_compatible_complete",
    "__version__",
]
