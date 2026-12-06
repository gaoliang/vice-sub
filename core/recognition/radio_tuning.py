"""Tune broadcast acquisition while retaining GameSub's ambiguity guards."""

from dataclasses import replace


def radio_config(config):
    return replace(config, interval=min(config.interval, 0.375))


def recent_broadcast_evidence(library, audio, end, expected, elapsed, candidate):
    config = library.cfg
    count = round(config.rate * 1.35)
    if len(audio) > count:
        recent = library.evidence(audio[-count:], end, expected, elapsed)
        if match := recent.discovery:
            current = (match.audio_id == expected[0]
                       and abs(match.offset_seconds - expected[1]) < config.jump)
            continuing_switch = (candidate is not None and recent.can_confirm_switch
                                 and match.audio_id == candidate.audio_id
                                 and abs(match.offset_seconds - candidate.offset_seconds
                                         - (end - candidate.capture_timestamp)) < config.jump / 2)
            if current or recent.can_switch or continuing_switch:
                return recent
    return library.evidence(audio, end, expected, elapsed)
