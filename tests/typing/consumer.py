"""Static consumer assertions, checked against the wheel with mypy."""

from pathlib import Path
from typing import assert_type

import flet_anim as anim


def on_error(event: anim.AnimationEvent[str]) -> None:
    assert_type(event.data, str)
    assert_type(event.name, str)


async def example(path: Path) -> None:
    assert_type(anim.Player(path, kind="live2d"), anim.Live2D)
    assert_type(anim.Player(path, kind="rive"), anim.Rive)
    assert_type(anim.Player(path, kind="sheet"), anim.SpriteSheet)
    assert_type(anim.Player(path, kind="aseprite"), anim.Aseprite)
    assert_type(anim.Player(path, kind="lottie"), anim.Lottie)
    assert_type(anim.Player(path, kind="gif"), anim.Gif)
    assert_type(anim.Player(path, kind="webp"), anim.AnimatedImage)
    actor = anim.Player(path, kind="spine", on_error=on_error)
    assert_type(actor, anim.Spine)
    actor.set_animation("wave")
    actor.set_skin("peach")
    assert_type(actor.clone(), anim.Spine)
    assert_type(actor.animations, tuple[str, ...])
    assert_type(actor.skins, tuple[str, ...])
    actor.play_once("wave", then="idle")
    assert_type(actor.on_tap("body", motion="wave"), anim.Spine)
    assert_type(actor.behavior.idle("idle"), anim.ModelBehavior)
    assert_type(actor.behavior.react({"bone": "body"}), anim.TapAction | None)
    actor.behavior.random_motion("wave", interval=(5, 15))
    pet = await anim.summon(actor, mode=anim.PetMode.DESKTOP)
    assert_type(pet, anim.DesktopPet[anim.Spine])
    assert_type(pet.player, anim.Spine)
    await pet.configure(opacity=0.75, mirror=True)
    await pet.close()
    assert_type(anim.find_models(path.parent), tuple[anim.ModelFile, ...])
    model = anim.Model.load(path)
    assert_type(model, anim.Model)
    assert_type(model.bones, tuple[anim.Bone, ...])
    assert_type(model.expressions, tuple[str, ...])
    assert_type(model.player(), anim.Spine | anim.Live2D)
    assert_type(model.validate(check_runtime=True), anim.ModelValidation)
    assert_type(anim.validate_model(path).runtime, anim.BackendCheck | None)
    async with anim.PetManager() as pets:
        handle = await pets.summon("one", actor)
        assert_type(handle, anim.DesktopPet[anim.Spine])
        assert_type(await pets.save(path), Path)
        assert_type(await pets.restore(path), tuple[str, ...])
    live = anim.Live2D(path)
    assert_type(live.clone(), anim.Live2D)
    assert_type(live.motions, tuple[tuple[str, int], ...])
    live.play_once("Tap", 0, then=("Idle", 0))
    live.look_at(0.4, 0.3)
    live.follow_cursor(False)
    live.on_tap("Head", motion=("Tap", 0), expression="Smile", duration=1)
    assert_type(actor.inspect(), anim.ModelStructure)
    assert_type(actor.list_layers(), tuple[anim.Layer, ...])
    assert_type(actor.list_bones(), tuple[anim.Bone, ...])
    async with actor.session() as session:
        assert_type(await session.frame(), anim.Frame)
        assert_type(session.pid, int | None)
        assert_type(session.structure, anim.ModelStructure)
        assert_type(await session.get_pose(), anim.ModelPose)
        assert_type(await session.get_mesh("slot-body"), anim.LayerMesh)
    assert_type(await actor.flush(), anim.Frame)
    auto = anim.Player(path)
    if isinstance(auto, anim.Spine):
        auto.queue_animation("idle")
    assert_type(anim.check_backend("gif"), anim.BackendCheck)
