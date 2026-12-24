"""Decode a video once and list its pictures and what the decoder complained about.

    python scripts/scan_video.py D:\\ride.mp4

validate_footage.py runs this as its own program, because FFmpeg only writes its
complaints to the error output, without a time. Here one thread decodes and the output
is flushed after every picture, so each complaint belongs to the picture that follows it.
"""

import ctypes
import json
import os
import re
import subprocess
import sys

import cv2

MARK = "@@avyukt "
# Only the picture decoder. Notes about the container or colours do not damage a picture.
COMPLAINT = re.compile(r"^\[(h264|hevc|mpeg4|vp8|vp9|av1|libdav1d|mjpeg|h263) @ [^\]]*\] (.+)")


def times(capture, tries, after=lambda time, key: None):
    """[(time, key frame)]. One failed read is not the end: damage causes that too."""
    found, failed = [], 0
    while failed <= tries:
        if capture.grab():
            failed = 0
            time = round(capture.get(cv2.CAP_PROP_POS_MSEC) / 1000, 4)
            found.append((time, capture.get(cv2.CAP_PROP_LRF_HAS_KEY_FRAME) == 1))
            after(*found[-1])
        else:
            failed += 1
            after(None, False)
    return found


def tries(capture) -> int:
    """How many reads may fail in a row: more than there are pictures."""
    count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
    return int(min(max(count, 300), 100_000))


def child(path):
    names = ("msvcrt", "ucrtbase") if os.name == "nt" else (None,)
    libraries = [ctypes.CDLL(name) for name in names]

    def say(value):
        for library in libraries:
            library.fflush(None)
        os.write(2, f"\n{MARK}{json.dumps(value)}\n".encode())

    raw = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_FORMAT, -1])
    packets = times(raw, tries(raw))
    raw.release()
    video = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])
    say({"packets": packets})
    times(video, tries(video), lambda time, key: time is None or say(time))
    say({"end": True})


def scan(path):
    """(packets, decoded times, [(time, complaint)]), or None if the check itself failed."""
    packets, decoded, doubts, complaint, ended = [], [], [], None, False
    process = subprocess.Popen([sys.executable, __file__, str(path)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE)
    for line in process.stderr:  # may be millions of lines, so only the first is kept
        line = line.decode("utf-8", "replace").strip()
        if not line.startswith(MARK):
            if complaint is None and packets and (match := COMPLAINT.match(line)):
                complaint = match[2]
            continue
        value = json.loads(line[len(MARK):])
        if isinstance(value, dict):
            packets, ended = value.get("packets", packets), "end" in value
            if ended and complaint and packets:
                doubts.append((max(t for t, _ in packets), complaint))
        else:
            decoded.append(value)
            if complaint:
                doubts.append((value, complaint))
            complaint = None
    return (packets, decoded, doubts) if process.wait() == 0 and ended else None


if __name__ == "__main__":
    child(sys.argv[1])
