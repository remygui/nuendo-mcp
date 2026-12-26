"""Compare a named track's pan in Reader percent and NeoCP normalized units."""
import time


def verify_pan(track, target, reader, neo, delays=(0, 0.5, 1, 2, 2, 3)):
    result = dict(verified=False, target=target, track=track)
    for attempt, delay in enumerate(delays, 1):
        if delay:
            time.sleep(delay)
        result["attempts"] = attempt
        try:
            ch, = reader(track)["channels"]
            info = neo(track)
            if ch["track"] != track or info["name"] != track:
                return dict(result, error="track mismatch")
            a = ch["pan"]
            b = round(200 * info["pan"]["value"] - 100, 3)
            result.update(reader=a, neocp=b)
            if abs(a-target) <= 0.51 and abs(b-target) <= 0.51 and abs(a-b) <= 0.51:
                return dict(result, verified=True)
        except Exception as exc:
            return dict(result, error=str(exc))
    return dict(result, error="pan mismatch; inspect before any further write")
