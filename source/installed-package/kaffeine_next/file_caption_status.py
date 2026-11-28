# SPDX-License-Identifier: GPL-2.0-or-later
"""Honest local-file analysis status, independent of the DVB status UI."""
from __future__ import annotations


def media_time(seconds):
    """A compact playhead label; never interpret media time as host uptime."""
    milliseconds = max(0, round(float(seconds)*1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, fraction = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02}.{fraction:03}"


def file_analysis_status(*, position, analyzed_start=None, analyzed_end=None,
                         epoch_matches=False, running=True, error=None,
                         active_seconds=None, queued=0):
    """Report measured coverage, not an invented percentage/ETA/silence claim."""
    ready = bool(position is not None and epoch_matches and
                 analyzed_start is not None and analyzed_end is not None and
                 analyzed_start <= position < analyzed_end)
    if not running:
        return {"phase":"stopped", "ready":False,
                "message":"File subtitles stopped · Start subtitles to analyse again."}
    if position is None:
        return {"phase":"waiting", "ready":False,
                "message":"Waiting for the file playhead · open a local file in Playback."}
    playhead = media_time(position)
    if error and not ready:
        return {"phase":"error", "ready":ready,
                "message":f"Analysis needs attention at {playhead}: {str(error)[:180]} "
                          "· Check Whisper settings, then AI Caption Refresh. "
                          "Stop AI cancels the analysis pause."}
    if ready:
        ahead = max(0.0, analyzed_end-position)
        return {"phase":"ready", "ready":True,
                "message":f"Playhead {playhead} · analysed through {media_time(analyzed_end)} "
                          f"({ahead:.1f}s ahead) · {int(queued)} audio window(s) queued."}
    activity = (f"Whisper / translation working for {max(0.0,active_seconds):.1f}s"
                if active_seconds is not None else "Preparing current-position audio")
    return {"phase":"analysing", "ready":False,
            "message":f"{activity} · playhead {playhead} · {int(queued)} window(s) queued. "
                      "Playback waits for this position, not old captions. "
                      "Stop AI cancels the analysis pause."}
