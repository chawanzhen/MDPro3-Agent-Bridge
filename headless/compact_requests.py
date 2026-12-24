"""Shorten the wire format without changing available decisions or plans."""

import hashlib
import json
import re


ALIASES = {"choice": "a", "repeat_pass": "r", "plan": "p", "priority_hints": "h", "resolution": "x"}
FIELDS = {alias: name for name, alias in ALIASES.items()}
KEYS = re.compile(r"(?<![A-Za-z_])(" + "|".join(ALIASES) + r")(?![A-Za-z_])")
CHOICE = re.compile(r'^\s*\{\s*"(?:choice|a)"\s*:\s*([0-9]+)\s*[,}]')


def compact_schema(schema):
    return {
        **schema,
        "properties": {ALIASES[key]: value for key, value in schema["properties"].items()},
        "required": [ALIASES[key] for key in schema["required"]],
    }


def compact_instructions(instructions):
    return KEYS.sub(lambda match: ALIASES[match.group()], instructions)


def first_choice_in_delta(text):
    match = CHOICE.match(text)
    return int(match[1]) if match else None


def view_base(state):
    """Only these two view fields can be reused across live decisions."""
    prompt, current = state['decision'], state['current']
    return {'player':state['player'], 'pid':state['pid'], 'id':prompt['id'],
            'opened':prompt['opened_utc_ms'], 'turn':current['turn'],
            'cards':current['cards'], 'recent':current['recent']}


def view_digest(base):
    return hashlib.sha256(json.dumps(base,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def delta_view(view, state, base, after, *, stream=False):
    current = state['current']
    if (not isinstance(base,dict) or base.get('id') != after or after >= view['id']
            or base.get('pid') != state.get('pid') or base.get('player') != state.get('player')
            or base.get('turn') != current.get('turn') or state.get('previous_digest') != view_digest(base)
            or view.get('plan_stopped')
            or len(current.get('chain',[])) > 1 or current.get('targets')):
        return {**view,'mode':'full'}
    if view.get('kind') not in (10,11,16,18,19):
        # For selection and confirmation, only reuse an identical board and history.
        if (not stream or view.get('kind') not in (12,13,15,26)
                or any(link.startswith('敌:') for link in current.get('chain',[]))
                or base['cards']!=current['cards'] or base['recent']!=current['recent']):
            return {**view,'mode':'full'}
    old, new = base['cards'], current['cards']
    changes = {key:value for key,value in new.items() if old.get(key) != value}
    changes.update({key:None for key in old if key not in new})
    result = {**view,'mode':'delta','base_id':after,'cards_delta':changes}
    del result['cards']
    if current['recent'] == base['recent']:
        del result['recent']
    return result
