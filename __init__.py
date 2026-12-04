# -*- coding: utf-8 -*-
try:
    from .ym_bo_chat import YmBoChatMetadataProvider  # noqa: F401
except ModuleNotFoundError as error:   # BookOasis 밖(pytest가 이 폴더를 패키지로 읽을 때)
    if error.name not in ("flask", "plugins", "plugins.metadata", "plugins.metadata.base"):
        raise
