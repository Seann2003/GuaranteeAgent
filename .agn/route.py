"""Deterministic model routing and token accounting; no extra LLM router call."""
import json, os, re, sys
from pathlib import Path

ROOT = Path('.agn')
MODELS = {'cheap': os.getenv('AGN_CHEAP_MODEL', 'gpt-6-luna'),
          'standard': os.getenv('AGN_STANDARD_MODEL', 'gpt-6.2-sol'),
          'strong': os.getenv('AGN_STRONG_MODEL', 'gpt-6.2-astra')}
CRITICAL = {'A05', 'A06', 'A07', 'A08', 'A09', 'A10', 'A14', 'A15'}

def route():
    raw = json.loads(Path('TASKS.json').read_text())
    tasks = raw if isinstance(raw, list) else raw.get('tasks', [])
    done = {t['id'] for t in tasks if t.get('status') == 'done'}
    ready = [t for t in tasks if t.get('status') in ('pending', 'in_progress')
             and set(t.get('dependencies', [])) <= done]
    task = next((t for t in ready if t.get('status') == 'in_progress'), ready[0] if ready else {})
    target = str(task.get('id', 'repair-verification'))
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', target):
        raise ValueError('Task IDs must be short alphanumeric identifiers')
    p = ROOT / 'route-state.json'
    prev = json.loads(p.read_text()) if p.exists() else {}
    attempts = prev.get('attempts', 0) + 1 if prev.get('target') == target else 1
    tier = task.get('complexity', 'standard')
    ids = set(task.get('acceptance_ids', []))
    critical = bool(ids & CRITICAL) or tier == 'critical'
    if attempts >= 3:
        key, effort = 'strong', 'high'
    elif attempts >= 2 or critical or not task:
        key, effort = 'standard', 'high'
    elif tier == 'routine':
        key, effort = 'cheap', 'low'
    else:
        key, effort = 'standard', 'medium'
    p.write_text(json.dumps({'target': target, 'attempts': attempts, 'model': MODELS[key], 'effort': effort}) + '\n')
    print(MODELS[key], effort, target, attempts, sep='\t')

def usage(path):
    totals = dict(input_tokens=0, cached_input_tokens=0, output_tokens=0, turns=0)
    for f in path:
        for line in f.read_text(encoding='utf-8', errors='replace').splitlines():
            try: event = json.loads(line)
            except ValueError: continue
            if event.get('type') == 'turn.completed' and isinstance(event.get('usage'), dict):
                info = event['usage']
                for k in ('input_tokens', 'cached_input_tokens', 'output_tokens'):
                    totals[k] += int(info.get(k, 0))
                totals['turns'] += 1
    return totals

if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'route': route()
    elif mode == 'model': print(MODELS[sys.argv[2]])
    elif mode == 'usage':
        t = usage(sorted((ROOT / 'logs').glob('*.jsonl')))
        t['total_tokens'] = t['input_tokens'] + t['output_tokens']
        (ROOT/'usage.json').write_text(json.dumps(t, indent=2)+'\n')
        print(t['total_tokens'])
    elif mode == 'check-turn':
        t = usage([Path(sys.argv[2])]); sys.exit(0 if t['turns'] else 1)
