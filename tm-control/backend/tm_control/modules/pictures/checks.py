"""The Status page's check for the reference pictures the device takes on its own (decision 32): one check in the Apps
group, about the place in use only.

It reads the place's flag, the count and free space the taker's ceiling is read from, and the takes that gave up. A
place that isn't in use is quiet whatever its takes say (a deploy drops them). The words name the camera's key and
never a place, a picture, or a point.
"""

from tm_control.core.checks import Check, Context, Fix

LOCATION = Fix(kind="link", text="Open the Location page", href="/location")
NONE_KEPT = "No place keeps reference pictures."
MIB = 2**20
GIB = 2**30


def _size(n: int) -> str:
    """Bytes for people, as the Device checks say them."""
    return f"{n / GIB:.1f} GB" if n >= GIB else f"{n // MIB} MB"


def reference_pictures(context: Context) -> list[Check]:
    """`ok` when the place in use keeps none, or keeps them and nothing is wrong; `warn` at the ceiling (which limit)
    and for each camera whose take gave up (its key)."""
    # Imported here: the apps package imports this module, and these import it back through the cameras package.
    from tm_control.modules.location.places import Places
    from tm_control.modules.pictures import store
    from tm_control.modules.pictures.takes import Takes

    def check(status, detail, fix=None):
        return [Check(id="apps.reference_pictures", title="Reference pictures", status=status, detail=detail, fix=fix)]

    if context.state is None:
        return check("ok", NONE_KEPT)
    place = Places(context.state).in_use()
    if place is None or not place.keep_pictures:
        return check("ok", NONE_KEPT)
    pictures = store.Pictures(context.state, context.settings.state_dir)
    count, _ = pictures.total()
    problems = []
    if count >= store.PICTURES_MAX:
        problems.append(
            f"The device has stopped taking reference pictures: it stores {store.PICTURES_MAX}, the most it keeps. "
            "Delete some on the Location page."
        )
    elif not pictures.has_room():
        problems.append(
            f"The device has stopped taking reference pictures: less than {_size(store.FREE_MIN)} is free on its card."
        )
    gave_up = sorted(take.camera for take in Takes(context.state).waiting()
                     if take.survey_id == place.id and take.gave_up)
    problems += [
        f"The device stopped trying for a picture of {camera}: for a day the camera gave none." for camera in gave_up
    ]
    if problems:
        return check("warn", " ".join(problems), LOCATION)
    return check("ok", f"Reference pictures are kept at the place in use. {count} are stored.")
