"""Enumerate friendly names for Windows DirectShow video devices."""

from __future__ import annotations

import ctypes
import os
import uuid
from ctypes import wintypes


def enumerate_directshow_camera_names() -> list[str]:
    """Return camera names in DirectShow order, matching OpenCV's DSHOW IDs."""
    if os.name != "nt":
        return []

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class VariantValue(ctypes.Union):
        _fields_ = [("integer", ctypes.c_longlong), ("pointer", ctypes.c_void_p)]

    class VARIANT(ctypes.Structure):
        _fields_ = [
            ("vt", wintypes.WORD),
            ("reserved1", wintypes.WORD),
            ("reserved2", wintypes.WORD),
            ("reserved3", wintypes.WORD),
            ("value", VariantValue),
        ]

    def make_guid(value: str) -> GUID:
        return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)

    def method(pointer, slot: int, result_type, argument_types):
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(result_type, ctypes.c_void_p, *argument_types)(table[slot])

    ole32 = ctypes.OleDLL("ole32")
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_ulong,
        ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long
    oleaut32 = ctypes.OleDLL("oleaut32")
    oleaut32.VariantClear.argtypes = [ctypes.POINTER(VARIANT)]
    oleaut32.VariantClear.restype = ctypes.c_long

    initialized = ole32.CoInitializeEx(None, 0) in (0, 1)
    device_enum = ctypes.c_void_p()
    monikers = ctypes.c_void_p()
    names: list[str] = []
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(make_guid("62BE5D10-60EB-11D0-BD3B-00A0C911CE86")),
            None,
            1,  # CLSCTX_INPROC_SERVER
            ctypes.byref(make_guid("29840822-5B84-11D0-BD3B-00A0C911CE86")),
            ctypes.byref(device_enum),
        )
        if hr < 0 or not device_enum.value:
            return names

        hr = method(
            device_enum, 3, ctypes.c_long,
            [ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD],
        )(
            device_enum,
            ctypes.byref(make_guid("860BB310-5D01-11D0-BD3B-00A0C911CE86")),
            ctypes.byref(monikers),
            0,
        )
        if hr != 0 or not monikers.value:
            return names

        next_moniker = method(
            monikers, 3, ctypes.c_long,
            [wintypes.ULONG, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.ULONG)],
        )
        while True:
            moniker = ctypes.c_void_p()
            fetched = wintypes.ULONG()
            if next_moniker(monikers, 1, ctypes.byref(moniker), ctypes.byref(fetched)) != 0:
                break
            if not moniker.value:
                break

            bag = ctypes.c_void_p()
            try:
                hr = method(
                    moniker, 9, ctypes.c_long,
                    [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)],
                )(
                    moniker, None, None,
                    ctypes.byref(make_guid("55272A00-42CB-11CE-8135-00AA004BB851")),
                    ctypes.byref(bag),
                )
                if hr < 0 or not bag.value:
                    continue

                value = VARIANT()
                try:
                    hr = method(
                        bag, 3, ctypes.c_long,
                        [ctypes.c_wchar_p, ctypes.POINTER(VARIANT), ctypes.c_void_p],
                    )(bag, "FriendlyName", ctypes.byref(value), None)
                    if hr >= 0 and value.vt == 8 and value.value.pointer:
                        name = ctypes.wstring_at(value.value.pointer).strip()
                        if name:
                            names.append(name)
                finally:
                    oleaut32.VariantClear(ctypes.byref(value))
                    method(bag, 2, ctypes.c_ulong, [])(bag)
            finally:
                method(moniker, 2, ctypes.c_ulong, [])(moniker)
    except Exception:
        # Camera indices and fallback labels remain usable if name lookup fails.
        return names
    finally:
        if monikers.value:
            method(monikers, 2, ctypes.c_ulong, [])(monikers)
        if device_enum.value:
            method(device_enum, 2, ctypes.c_ulong, [])(device_enum)
        if initialized:
            ole32.CoUninitialize()
    return names
