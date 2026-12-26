"""Reader-side checks for the NeoCP convenience setter."""
import time


def target(args, read):
    track, plugin, param = (args[k] for k in ('track','plugin','parameter'))
    if not all(isinstance(v,str) and v.strip() for v in (track,plugin,param)):
        raise ValueError('track, plugin and parameter must be exact names')
    bank = read('get_inserts',dict(track=track))
    hits = [s for s in bank['inserts'] if plugin.casefold() in (s.get('plugin') or '').casefold()]
    if bank['track'] != track or len(hits)!=1 or hits[0]['plugin'] != plugin:
        raise ValueError('missing or ambiguous insert; use full plugin name')
    slot = hits[0]['slot']
    group = read('get_plugin_params',dict(track=track,slot=slot,filter=param))
    items = group['params']
    if (group['plugin']!=plugin or group['slot']!=slot or len(items)!=1
            or items[0]['name'].casefold()!=param.casefold()):
        raise ValueError('missing or ambiguous parameter; specify exact band and name')
    return (bank['track_id'],slot,items[0]['param_id']), items[0]['normalized']


def verify(args, identity, reply, read):
    out=dict(verified=False,slot=identity[1],param_id=identity[2])
    try:
        if (reply.get('plugin') != args['plugin'] or
                reply.get('parameter','').casefold()!=args['parameter'].casefold()):
            return dict(out,error='NeoCP reported different target; inspect manually')
        for i,delay in enumerate((0,.5,1,2),1):
            if delay:
                time.sleep(delay)
            key,val=target(args,read)
            if key!=identity:
                return dict(out,error='insert identity changed')
            out.update(attempts=i,normalized=val)
            if abs(val-args['value'])<=.00011:
                return dict(out,verified=True)
        return dict(out,error='parameter mismatch; do not repeat write')
    except Exception as exc:
        return dict(out,error=str(exc))
