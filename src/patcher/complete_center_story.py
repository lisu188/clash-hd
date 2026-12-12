"""Preserve the native movie size on the Complete HD 1920x1080 display."""

import struct


def coordinate_edits():
    # The opening story, logo and other full-screen movies use this one
    # destination RECT in PlayAviStretch. In-game inset movies use PlayAvi
    # with separate coordinates. Right and bottom are exclusive.
    left, top = (1920 - 640) // 2, (1080 - 480) // 2
    return ((0x519A00, struct.pack("<4i", 0, 0, 640, 480),
             struct.pack("<4i", left, top, left + 640, top + 480),
             "Center the 640x480 full-screen movie canvas without rescaling its contents."),)
