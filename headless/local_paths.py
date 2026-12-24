"""Project-local installer preferences. Explicit environment paths take precedence."""
import json
import os
import re
from pathlib import Path


def reserved_name(name):
    # Python 3.13 added os.path.isreserved and deprecated PurePath.is_reserved.
    return os.path.isreserved(name) if hasattr(os.path,'isreserved') else Path(name).is_reserved()


def paths(base, env=os.environ):
    config = base/'local-settings.json'
    saved = {}
    if config.is_file():
        try:
            saved = json.loads(config.read_text(encoding='utf8'))
            if not isinstance(saved,dict) or not all(isinstance(saved.get(k),str) for k in ('game','runtime')):
                saved = {}
            elif not Path(saved['game']).is_absolute():
                saved = {}
            else:
                runtime = Path(saved['runtime'])
                if re.fullmatch(r'runtime(?:-[a-f0-9]{10})?',runtime.name) and (
                        runtime==Path(runtime.name) or runtime.parent.name.lower()=='headless'):
                    saved['runtime'] = base/runtime.name
                elif not runtime.is_absolute():
                    saved = {}
        except (OSError,ValueError):
            saved = {}
    game = env.get('MDPRO3_GAME_DIR') or saved.get('game')
    if not game:
        default = base.parent/'MDPro3-1.4.9.2-Test'
        sibling = default.parent.parent/default.name
        game = sibling if not (default/'MDPro3.exe').is_file() and (sibling/'MDPro3.exe').is_file() else default
    game = Path(game).resolve()
    paired = saved and Path(saved['game']).resolve()==game
    runtime = env.get('MDPRO3_RUNTIME_DIR') or (saved['runtime'] if paired else base/'runtime')
    return game, Path(runtime).resolve()
