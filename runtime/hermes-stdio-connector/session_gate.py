"""Pure acceptance gate; adapters must supply independently observed evidence."""
from datetime import datetime, timezone

def assess(required, observations, session_id, now=None):
    now = now or datetime.now(timezone.utc)
    if not session_id or not required or len(set(required)) != len(required):
        raise ValueError('nonempty unique requirements and session identity required')
    gaps = {}
    seen = set()
    for capability in required:
        r = observations.get(capability, {})
        try:
            age = (now - datetime.fromisoformat(r['observed_at'])).total_seconds()
            valid = (r['session_id'] == session_id and 0 <= age <= 300
                     and r['authenticated'] is True and r['probe_ok'] is True
                     and r['read_only'] is True
                     and r.get('capability') == capability
                     and isinstance(r.get('principal'), str) and bool(r['principal'].strip())
                     and isinstance(r.get('receipt_id'), str) and bool(r['receipt_id'].strip())
                     and r['receipt_id'] not in seen)
            if valid:
                seen.add(r['receipt_id'])
        except (KeyError, TypeError, ValueError):
            valid = False
        if not valid:
            gaps[capability] = 'UNVERIFIED'
    return {'state': 'DEGRADED' if gaps else 'READY', 'gaps': gaps,
            'session_id': session_id, 'scope': 'supplied evidence only'}

def bootstrap(required, trusted_probes, session_id, now=None):
    """Invoke host-configured probes; never consume caller-supplied receipts.

    Probe registry is a trusted host dependency, not model input. Each probe
    must independently establish identity and read-only scope.
    """
    observations = {}
    for name in required:
        probe = trusted_probes.get(name)
        if not callable(probe):
            continue
        try:
            result = probe()
            if not isinstance(result, dict):
                continue
        except Exception:
            continue
        observations[name] = dict(result)
    return assess(required, observations, session_id, now or datetime.now(timezone.utc))
