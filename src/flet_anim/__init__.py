"""FletAnim. Interactive animation controls and offscreen frame sessions."""

import sys as _sys

if getattr(_sys, "frozen", False):
    # A packaged application is its own interpreter. Without this, every renderer
    # process would open the application again.
    from multiprocessing import freeze_support as _freeze_support

    _freeze_support()

from .actions import Action, ActionCatalog, ActionRef, Motion
from .aseprite import Aseprite
from .behavior import ModelBehavior, TapAction
from .browser import ModelBrowser
from .capabilities import BackendCheck, available, check_backend
from .catalog import ModelFile, find_models
from .core import (
    AnimationEvent,
    AnimationView,
    EventName,
    Frame,
    RenderError,
    RenderSession,
    Session,
)
from .core.model import ModelSession, ModelView
from .desktop import close_desktop, run_desktop
from .diagnostics import probe
from .dragonbones import DragonBones
from .examples import example_status, fetch_examples
from .export import export_animation, export_frame_durations
from .images import AnimatedImage, Gif, ImageSequence, SpriteSheet
from .inspection import inspect_model
from .inspector import ModelInspector
from .live2d import Live2D
from .live2d.setup import setup_live2d
from .lottie import Lottie
from .model import (
    Model,
    ModelIssue,
    ModelRenderCheck,
    ModelResource,
    ModelValidation,
    list_actions,
    probe_model,
    validate_model,
)
from .pet import (
    DesktopPet,
    PetCloseError,
    PetMode,
    PetSettings,
    play_desktop,
    play_wallpaper,
    summon,
)
from .pet.controller import PetController
from .pet.manager import PetManager
from .player import Player, detect
from .rive import Rive
from .samples import examples_dir, sample
from .spine import Spine
from .structure import (
    Attachment,
    Bone,
    BonePose,
    Constraint,
    Layer,
    LayerMesh,
    LayerPose,
    LocalBone,
    LocalConstraint,
    LocalPose,
    LocalSlot,
    ModelPose,
    ModelStructure,
    Parameter,
    Part,
    Shape,
    TreeRow,
)
from .web import run_web, web_app
from .widgets import AnimationTimeline, MotionPlayer, ParameterEditor, SkinSelector

__version__ = "0.9.0"
__all__ = [
    "Action",
    "ActionCatalog",
    "ActionRef",
    "list_actions",
    "AnimatedImage",
    "AnimationEvent",
    "AnimationView",
    "Aseprite",
    "Attachment",
    "Bone",
    "BonePose",
    "BackendCheck",
    "Constraint",
    "DesktopPet",
    "DragonBones",
    "EventName",
    "Frame",
    "Gif",
    "ImageSequence",
    "Layer",
    "LayerMesh",
    "LayerPose",
    "LocalBone",
    "LocalConstraint",
    "LocalPose",
    "LocalSlot",
    "Live2D",
    "Model",
    "ModelBehavior",
    "Motion",
    "MotionPlayer",
    "SkinSelector",
    "AnimationTimeline",
    "ParameterEditor",
    "TapAction",
    "ModelIssue",
    "ModelResource",
    "ModelRenderCheck",
    "probe_model",
    "ModelValidation",
    "ModelBrowser",
    "ModelFile",
    "ModelInspector",
    "ModelPose",
    "ModelSession",
    "ModelStructure",
    "ModelView",
    "Parameter",
    "Part",
    "Lottie",
    "PetCloseError",
    "PetController",
    "PetManager",
    "PetMode",
    "PetSettings",
    "Player",
    "RenderError",
    "RenderSession",
    "Rive",
    "Session",
    "Shape",
    "Spine",
    "SpriteSheet",
    "TreeRow",
    "available",
    "check_backend",
    "close_desktop",
    "probe",
    "play_desktop",
    "play_wallpaper",
    "detect",
    "run_desktop",
    "setup_live2d",
    "run_web",
    "sample",
    "example_status",
    "examples_dir",
    "fetch_examples",
    "summon",
    "web_app",
    "validate_model",
    "export_animation",
    "export_frame_durations",
    "find_models",
    "inspect_model",
]
