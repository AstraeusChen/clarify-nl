# -*- coding: utf-8 -*-
"""clarify-nl —— 把含糊的自然语言变成可执行的规格。"""

from ._version import __version__, __author__
from .assemble import Spec
from .core import clarify, clarify_dict

__all__ = ["clarify", "clarify_dict", "Spec", "__version__", "__author__"]
