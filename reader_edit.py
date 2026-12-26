"""Bounded Reader-only edits. No physical bank navigation or implicit retries."""
import math
import time


def apply_mix(call, project_id, changes):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 8:
        raise ValueError('provide 1..8 edits')
    def project():
        s = call('cubase_status', {})
        if s.get('main_thread', {}).get('responding') is not True:
            raise RuntimeError('Nuendo main thread unavailable')
        if not project_id or s['project']['id'] != project_id:
            raise ValueError('project changed')
        if s['access']['mode'] not in ('assist','full'):
            raise PermissionError('Reader requires authorised assist access')
    project()
    channels = call('get_mixer', {})['channels']
    plan = []
    seen = set()
    for change in changes:
        if set(change) != {'id','track','field','value','expected'}:
            raise ValueError('require id, track, field, expected, value')
        uid, key, val = (change[k] for k in ('id','field','value'))
        if key not in ('pan','volume_db') or (uid,key) in seen:
            raise ValueError('unsupported or duplicate edit')
        seen.add((uid,key))
        row, = [r for r in channels if r['id']==uid]
        if not uid.startswith('trk_') or row['track']!=change['track'] or row[key]!=change['expected']:
            raise ValueError('stale track or value')
        if row['automation_write'] or row['automation_read']:
            raise ValueError('automation active')
        if not (key=='volume_db' and val=='-inf'):
            lo,hi = (-100,100) if key=='pan' else (-90,6)
            if type(val) not in (int,float) or not math.isfinite(val) or not lo<=val<=hi:
                raise ValueError('invalid mixer target')
        plan.append((row,key,val))
    results=[]
    for row,key,val in plan:
        uid=row['id']
        entry=dict(id=uid,track=row['track'],field=key,before=row[key],target=val,verified=False)
        results.append(entry)
        try:
            project()
            def read():
                ch,=call('get_mixer',dict(track=uid))['channels']
                if ch['id']!=uid or ch['track']!=row['track'] or ch['automation_write'] or ch['automation_read']:
                    raise ValueError('track changed')
                return ch[key]
            if read()!=row[key]:
                raise ValueError('stale value')
            entry['submitted']=True
            response=call('set_mixer',{'track':uid,key:val})
            if 'error' in response:
                raise ValueError(response['error'])
            for delay in (0,.25,.75):
                if delay:
                    time.sleep(delay)
                actual=read()
                entry['actual']=actual
                if actual==val or (type(actual) in (int,float) and type(val) in (int,float)
                                   and abs(actual-val)<=.051):
                    entry['verified']=True
                    break
            if not entry['verified']:
                raise ValueError('mismatch; inspect before retry')
        except Exception as exc:
            entry.setdefault('submitted',False)
            entry['error']=str(exc)
            break
    return dict(verified=len(results)==len(plan) and all(r['verified'] for r in results),
                results=results,skipped=len(plan)-len(results))
