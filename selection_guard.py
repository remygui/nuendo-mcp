"""Confirm the selected track in the live host, not just the MIDI mirror."""


def selected_for_write(bridge, track):
    # Called under the NeoCP operation lock. Never change the physical bank.
    rows = bridge.bank_channels()
    matches = [row for row in rows if row["name"].casefold() == track.casefold()]
    if len(matches) != 1 or matches[0]["name"] != track:
        raise ValueError("target no longer unique in current bank")
    slot = matches[0]["bank_slot"]
    prefix = f"ch{slot}"

    def check():
        if (bridge.channel_title("sel") != track or
                bridge.channel_title(prefix) != track or
                bridge.value(prefix + ".selected") != 1):
            raise ValueError("selection changed; inspect the track before continuing")
        if bridge.value(prefix + ".awrite") != 0 or bridge.value("sel.awrite") != 0:
            raise ValueError("automation write active or unknown")

    check()
    ids = bridge.request("runtime_ids", timeout=3)
    check()
    channels = ids["channels"]
    selected = ids.get("selected_uid")
    if not selected or not channels[slot].get("uid"):
        return False  # Host has no unique IDs: retain the original selection path.
    if selected != channels[slot]["uid"] or sum(c.get("uid")==selected for c in channels)!=1:
        raise ValueError("live selected channel identity mismatch")
    return True
