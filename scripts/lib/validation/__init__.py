# SPDX-License-Identifier: GPL-3.0-or-later
"""Validation harness: engineering, scientific-optimization and contract-selftest tracks."""

from .tracks import TRACKS, TrackSpec, resolve_tracks

__all__ = ["TRACKS", "TrackSpec", "resolve_tracks"]
