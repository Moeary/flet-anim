"""Optional interactions driven by a model's visible playback clock."""

from __future__ import annotations

import logging
import math
import random
import weakref
from dataclasses import asdict, dataclass
from typing import Any, Self

from .actions import Action, ActionRef, Motion
from .core._names import unknown
from .core.view import AnimationView

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TapAction:
    """One region binding. Higher priorities win, then the most specific hit."""

    target: str
    motion: Motion | None
    expression: str | None
    duration: float | None
    cooldown: float
    priority: int


def _seconds(value: Any, *, zero: bool = False) -> float:
    if (
        type(value) not in (float, int)
        or not math.isfinite(value)
        or value < 0
        or (not zero and value == 0)
    ):
        raise ValueError("Expected a finite positive time" if not zero else "Invalid cooldown")
    return float(value)


class ModelBehavior:
    """Configure a Spine or Live2D player via player.behavior. No timers or global hooks."""

    def __init__(self, player: AnimationView):
        from .live2d import Live2D
        from .spine import Spine

        if not isinstance(player, (Spine, Live2D)):
            raise TypeError("Behavior requires a Live2D or Spine player")
        self._player = weakref.ref(player)
        self._live = isinstance(player, Live2D)
        self._idle: Motion | None = None
        self._rules: dict[str, TapAction] = {}
        self._clock = 0.0
        self._cooldowns: dict[str, float] = {}
        self._interval: tuple[float, float] | None = None
        self._choices: tuple[Motion, ...] = ()
        self._rng = random.Random()
        self._due = 0.0
        self._seed: int | None = None

    @property
    def _actor(self) -> Any:
        actor = self._player()
        if actor is None:
            raise RuntimeError("The model player has been released")
        return actor

    @property
    def taps(self) -> tuple[TapAction, ...]:
        return tuple(self._rules.values())

    @property
    def idle_motion(self) -> Motion | None:
        return self._idle

    @property
    def interval(self) -> tuple[float, float] | None:
        return self._interval

    def _motion(self, value: ActionRef) -> Motion:
        if isinstance(value, (Action, int)):
            return self._actor.actions.resolve(value).motion
        if self._live:
            if isinstance(value, str):
                if (
                    value.endswith("]")
                    and "[" in value
                    and value[:-1].rsplit("[", 1)[1].isdecimal()
                ):
                    try:
                        return self._actor.actions[value].motion
                    except KeyError:
                        pass  # A literal motion group may end in brackets.
                value = (value, 0)
            if not (
                isinstance(value, (tuple, list))
                and len(value) == 2
                and isinstance(value[0], str)
                and type(value[1]) is int
                and value[1] >= 0
            ):
                raise ValueError("Use a Live2D group or (group, index)")
            value = (value[0], value[1])
        elif not isinstance(value, str) or not value:
            raise ValueError("Use a non-empty Spine animation name")
        if self._actor._info and value not in self._motions():
            names = dict.fromkeys(m[0] if isinstance(m, tuple) else m for m in self._motions())
            if isinstance(value, tuple) and value[0] in names:
                raise ValueError(f"Unknown motion: {value!r}. The group has fewer motions")
            raise unknown("motion", value[0] if isinstance(value, tuple) else value, names)
        return value

    def _motions(self) -> tuple[Motion, ...]:
        return self._actor.motions if self._live else self._actor.animations

    def _play_idle(self) -> None:
        if self._idle is None:
            return
        if isinstance(self._idle, tuple):
            self._actor.play_motion(*self._idle, loop=True)
        else:
            self._actor.set_animation(self._idle, loop=True)

    def idle(self, motion: ActionRef | None) -> Self:
        """Set the repeating motion and the return track for tap and random reactions."""
        self._idle = self._motion(motion) if motion is not None else None
        if self._actor.mounted:
            self._play_idle()
        return self

    def on_tap(
        self,
        target: str,
        *,
        motion: ActionRef | None = None,
        expression: str | None = None,
        duration: float | None = None,
        cooldown: float = 0.25,
        priority: int = 0,
    ) -> Self:
        """Bind a slot, bone, hit area, drawable, part or '*' fallback; replace by name."""
        self._bind_rule(target, motion, expression, duration, cooldown, priority)
        self._check_targets(target)
        self._actor._pointers(taps=True)
        return self

    def _bind_rule(self, target, motion, expression, duration, cooldown, priority):
        if not isinstance(target, str) or not target:
            raise ValueError("Expected a target name or '*'")
        if motion is None and expression is None:
            raise ValueError("Supply a motion or expression")
        if expression is not None:
            if not self._live or not isinstance(expression, str) or not expression:
                raise ValueError("Expressions require a Live2D expression name")
            if self._actor._info and expression not in self._actor.expressions:
                raise unknown("expression", expression, self._actor.expressions)
        if duration is not None:
            if expression is None or _seconds(duration) > 3600:
                raise ValueError("Temporary expressions need a duration in (0, 3600]")
        if type(priority) is not int:
            raise ValueError("Priority must be an integer")
        action = TapAction(
            target,
            self._motion(motion) if motion is not None else None,
            expression,
            duration,
            _seconds(cooldown, zero=True),
            priority,
        )
        self._rules[target] = action
        self._cooldowns.pop(target, None)

    def _check_targets(self, *targets: str) -> None:
        """A misspelled target never reacts, which is hard to notice. Say so in the log."""
        info = self._actor._info
        keys = ("hit_areas", "parts", "drawables") if self._live else ("slots", "bones")
        known = dict.fromkeys(name for key in keys for name in info.get(key, ()))
        # Bounding boxes are attachments, and only these can be hit by name.
        items = (info.get("structure") or {}).get("attachments", ())
        known.update(dict.fromkeys(a["name"] for a in items if "box" in a["kind"]))
        for target in targets or self._rules:
            if known and target != "*" and target not in known:
                log.warning("This tap never reacts. %s", unknown("tap target", target, known))

    def remove_tap(self, target: str) -> Self:
        self._rules.pop(target, None)
        self._cooldowns.pop(target, None)
        self._actor._pointers(taps=bool(self._rules))
        return self

    def random_motion(
        self, *motions: ActionRef, interval: tuple[float, float] = (15, 60), seed: int | None = None
    ) -> Self:
        """Choose among eligible reactions after a visible, playing interval in seconds."""
        if not isinstance(interval, (tuple, list)) or len(interval) != 2:
            raise ValueError("Supply an interval (minimum, maximum)")
        lo, hi = map(_seconds, interval)
        if hi < lo:
            raise ValueError("Maximum interval must be at least the minimum")
        if seed is not None and type(seed) is not int:
            raise ValueError("Expected an integer seed")
        self._choices = tuple(dict.fromkeys(self._motion(m) for m in motions))
        self._interval = lo, hi
        self._seed = seed
        self._rng.seed(seed)
        self._schedule()
        return self

    def stop_random(self) -> Self:
        self._choices = ()
        self._interval = None
        self._seed = None
        return self

    def clear(self) -> Self:
        """Remove rules without interrupting the current animation or user's callbacks."""
        self._idle = None
        self._rules.clear()
        self._cooldowns.clear()
        self._actor._pointers(taps=False)
        return self.stop_random()

    def _schedule(self) -> None:
        if self._interval:
            self._due = self._clock + self._rng.uniform(*self._interval)

    def _start(self) -> None:
        self._clock = 0
        self._cooldowns.clear()
        if self._interval:
            self._rng.seed(self._seed)
            self._schedule()
        self._play_idle()

    def _once(self, motion: Motion) -> None:
        idle = self._idle
        if idle is not None and self._actor._info and idle not in self._motions():
            idle = None
        if isinstance(motion, tuple):
            self._actor.play_once(*motion, then=idle)
        else:
            self._actor.play_once(motion, then=idle)

    def _advance(self, delta: float, *, busy: bool) -> None:
        if delta <= 0:
            return
        self._clock += delta
        if not self._interval or self._clock < self._due or busy:
            return
        actor = self._actor
        state = actor._state
        if state.get("queue") or state.get("return_to"):
            return
        if self._live:
            current = tuple(state["motion"]) if state.get("motion") else None
            if current and not actor.loop and not state.get("motion_finished"):
                return
        else:
            current = state.get("animation")
            if current and not actor.loop:
                return
        available = self._motions()
        choices = [
            m
            for m in self._choices or available
            if m in available and m != current and m != self._idle
        ]
        self._schedule()
        if choices:
            self._once(self._rng.choice(choices))

    def react(self, hit: dict[str, Any]) -> TapAction | None:
        """Apply one hit-test result. Empty space never matches the wildcard."""
        targets = [hit.get("slot"), hit.get("bone")]
        for key in ("boxes", "areas", "drawables", "parts"):
            names = hit.get(key)
            if isinstance(names, (list, tuple)):
                targets.extend(names)
        matching = [key for key in targets if isinstance(key, str) and key]
        if not matching:
            return None
        matches = [self._rules[k] for k in (*matching, "*") if k in self._rules]
        if not matches:
            return None
        rule = max(matches, key=lambda item: item.priority)
        if self._clock < self._cooldowns.get(rule.target, 0):
            return None
        actor = self._actor
        if actor._info and (
            (rule.motion is not None and rule.motion not in self._motions())
            or (rule.expression and rule.expression not in actor.expressions)
        ):
            raise ValueError(f"Unknown motion or expression for target {rule.target!r}")
        if rule.motion is not None:
            self._once(rule.motion)
        if rule.expression is not None:
            actor.set_expression(rule.expression, duration=rule.duration)
            actor.resume()
        self._cooldowns[rule.target] = self._clock + rule.cooldown
        self._schedule()
        return rule

    def to_dict(self) -> dict[str, Any]:
        """Serialize user choices only, with no timers, live handles, or callables."""
        return {
            "idle": self._idle,
            "taps": [asdict(t) for t in self.taps],
            "interval": self._interval,
            "choices": list(self._choices),
            "seed": self._seed,
        }

    def configure(self, data: dict[str, Any]) -> Self:
        """Replace all rules from to_dict() after validating the complete input."""
        if not isinstance(data, dict) or set(data) != {
            "idle",
            "taps",
            "interval",
            "choices",
            "seed",
        }:
            raise ValueError("Invalid behavior options")
        if not isinstance(data["taps"], list) or not isinstance(data["choices"], list):
            raise ValueError("Expected a list of tap rules and motion choices")
        check = ModelBehavior(self._actor)
        if data["idle"] is not None:
            check._idle = check._motion(data["idle"])
        if data["interval"] is not None:
            check.random_motion(*data["choices"], interval=data["interval"], seed=data["seed"])
        elif data["choices"] or data["seed"] is not None:
            raise ValueError("Set a random interval before choosing motions")
        for rule in data["taps"]:
            if not isinstance(rule, dict) or set(rule) != {
                "target",
                "motion",
                "expression",
                "duration",
                "cooldown",
                "priority",
            }:
                raise ValueError("Invalid tap rule")
            check._bind_rule(**rule)
        self._idle = check._idle
        self._rules = check._rules
        self._interval = check._interval
        self._choices = check._choices
        self._seed = check._seed
        self._cooldowns.clear()
        self._actor._pointers(taps=bool(self._rules))
        if self._actor.mounted:
            self._start()
        return self
