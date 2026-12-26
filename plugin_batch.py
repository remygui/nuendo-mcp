"""Serialize same-track parameter changes with one MIDI bank preflight."""
import time
from mixer_guard import exact_track, stable_bank, number
from plugin_guard import target, verify


def apply_plugins(project_id, track, changes, reader, neo):
    if not project_id or not 1 <= len(changes) <= 8:
        raise ValueError('project ID and 1..8 changes required')
    for ch in changes:
        if set(ch) != {'plugin','parameter','expected','value'}:
            raise ValueError('require plugin, parameter, expected and value')
        for k in ('expected','value'):
            if not number(ch[k]) or not 0 <= ch[k] <= 1:
                raise ValueError('normalized values required')
    def health():
        s=reader('cubase_status',{})
        if s['project']['id']!=project_id or s['main_thread']['responding'] is not True:
            raise ValueError('wrong project or main thread unavailable')
    health()
    checked_at=time.monotonic()
    channels=[]
    def snapshot():
        channels.extend(reader('get_mixer',{})['channels'])
    def bank():
        return neo('bank_names',{})['tracks']
    original=stable_bank(bank,during_wait=snapshot)
    exact_track(track,channels,original)
    row,=[x for x in channels if x['track']==track]
    if row['automation_write']:
        raise ValueError('automation write enabled')
    results=[]
    for ch in changes:
        item=dict(plugin=ch['plugin'],parameter=ch['parameter'],submitted=False,verified=False)
        results.append(item)
        try:
            # Only the first item can reuse this batch's initial check. No cross-batch cache.
            if len(results)>1:
                health()
                checked_at=time.monotonic()
            current=bank()
            if [(r['index'],r['name']) for r in original]!=[(r['index'],r['name']) for r in current]:
                raise ValueError('bank changed')
            info=neo('get_track_info',dict(track=track))
            if info['name']!=track or info['automation_write'] is not False:
                raise ValueError('unsafe track state')
            args=dict(track=track,plugin=ch['plugin'],parameter=ch['parameter'],value=ch['value'])
            identity,old=target(args,reader)
            if identity[0]!=row['id'] or old!=ch['expected']:
                raise ValueError('stale track or parameter')
            if time.monotonic()-checked_at > .5:
                health()
            item.update(previous=old)
            # The callback holds the same bridge lock for validation and dispatch.
            reply=neo('set_plugin_parameter',dict(args,_batch_item=item,
                      _reuse=len(results)>1 and info.get('selected') is True))
            item.update(verify(args,identity,reply,reader))
            if not item['verified']:
                break
        except Exception as exc:
            item['error']=str(exc)
            break
    return dict(results=results,skipped=len(changes)-len(results),
                verified=len(results)==len(changes) and all(i['verified'] for i in results))
