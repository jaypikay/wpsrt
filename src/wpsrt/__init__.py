"""Wallpaper sorting based on resolution ratio"""

from __future__ import annotations

import ctypes
from pathlib import Path

_ROCM_SMI_LIB = Path("/opt/rocm/lib/librocm_smi64.so.1")

# ROCm torch wheels use `rsmi_init` without linking librocm_smi64, so
# `import torch` fails with "undefined symbol" unless it is loaded first.
if _ROCM_SMI_LIB.exists():
    ctypes.CDLL(str(_ROCM_SMI_LIB), mode=ctypes.RTLD_GLOBAL)
