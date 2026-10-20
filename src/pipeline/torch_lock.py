"""Serializes in-process torch inference. Concurrent generate() calls from
parallel pipeline blocks can deadlock on the Apple GPU backend."""

import threading

TORCH_LOCK = threading.Lock()
