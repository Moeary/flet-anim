"""FletAnim. Interactive animation controls and offscreen frame sessions."""

from .aseprite import Aseprite
from .capabilities import available
from .core import AnimationEvent, AnimationView, Frame, RenderError, RenderSession
from .dragonbones import DragonBones
from .export import export_animation
from .images import AnimatedImage, Gif, ImageSequence, SpriteSheet
from .live2d import Live2D
from .lottie import Lottie
from .player import Player, detect
from .rive import Rive
from .samples import sample
from .spine import Spine

__version__ = "0.3.0"
__all__ = [
    "AnimatedImage",
    "AnimationEvent",
    "AnimationView",
    "Aseprite",
    "DragonBones",
    "Frame",
    "Gif",
    "ImageSequence",
    "Live2D",
    "Lottie",
    "Player",
    "RenderError",
    "RenderSession",
    "Rive",
    "Spine",
    "SpriteSheet",
    "available",
    "detect",
    "sample",
    "export_animation",
]
