"""Preflight for named fader/pan writes and independent fader verification."""
import math
import time


def exact_track(track, channels, bank):
    if not isinstance(track, str) or not track.strip() or track != track.strip() or track.lstrip('-').isdigit():
        raise ValueError('use an exact, nonnumeric track name')
    for rows, key in ((channels, 'track'), (bank, 'name')):
        hits = [r[key] for r in rows if str(r.get(key,'')).casefold() == track.casefold()]
        if hits != [track]:
            raise ValueError('track absent, ambiguous or not in current bank')


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def valid_args(name, args):
    if name == 'set_track_pan':
        p = args.get('pan')
        return number(p) and -1 <= p <= 1
    if 'db' in args:
        return 'normalized' not in args and number(args['db'])
    v = args.get('normalized')
    return number(v) and 0 <= v <= 1


def db(x):
    if str(x).lower() in ('-oo','-inf','-∞'):
        return -math.inf
    result = float(str(x).replace('dB','').strip())
    if not math.isfinite(result):
        raise ValueError('invalid dB')
    return result


def verify_volume(track, args, reader, neo, delays=(0,.5,1,2,2,3)):
    out = dict(verified=False, track=track)
    for attempt, delay in enumerate(delays,1):
        if delay:
            time.sleep(delay)
        out['attempts'] = attempt
        try:
            ch, = reader(track)['channels']
            info = neo(track)
            if ch['track'] != track or info['name'] != track:
                return dict(out,error='track mismatch')
            v = info['volume']
            out.update(reader=ch['volume_db'],neocp=v)
            a,b = db(ch['volume_db']),db(v['display'])
            if 'normalized' in args:
                target = args['normalized']
                ok = abs(v['value']-target) <= .00011 and ((a == -math.inf) == (target == 0))
            else:
                target = args['db']
                ok = a == -math.inf if target <= -120 else abs(a-target) <= .11
            if ok and (a == b or abs(a-b) <= .11):
                return dict(out,verified=True)
        except Exception as exc:
            return dict(out,error=str(exc))
    return dict(out,error='volume mismatch; inspect before any further write')


def stable_bank(read, pause=.25, during_wait=None):
    first = read()
    started = time.monotonic()
    if during_wait is not None:
        during_wait()
    time.sleep(max(0, pause - (time.monotonic() - started)))
    second = read()
    def signature(rows):
        return [(row.get('index'), row['name']) for row in rows]
    if not second or signature(first) != signature(second):
        raise ValueError('bank changed; wait and inspect mixer_overview')
    return second


def send_pair(track, slot, reader, neo):
    if type(slot) is not int or not 0 <= slot < 8:
        raise ValueError('send_slot must be 0..7')
    if reader['track'] != track or neo['name'] != track:
        raise ValueError('send track mismatch')
    a, = [s for s in reader['sends'] if s['slot'] == slot+1]
    b, = [s for s in neo['sends'] if s['slot'] == slot]
    dest = b['destination'].removeprefix(f'{slot+1}- ').strip()
    if not dest or dest.isdigit() or dest != a['destination']:
        raise ValueError('unconfirmed send destination')
    return a,b


def verify_send(args, dest, reader, neo, delays=(0,.5,1,2,2,3)):
    t = args['track']
    out = dict(verified=False, destination=dest, send_slot=args['send_slot'])
    for attempt, delay in enumerate(delays,1):
        if delay:
            time.sleep(delay)
        out['attempts'] = attempt
        try:
            a,b = send_pair(t,args['send_slot'],reader(t),neo(t))
            if a['destination'] != dest:
                return dict(out,error='destination changed')
            out.update(reader=a,neocp=b)
            if any(a[k] != b[k] or (k in args and a[k] != args[k]) for k in ('on','pre_fader')):
                continue
            x,y = db(a['volume_db']),db(b['level']['display'])
            if not (x == y or abs(x-y) <= .11):
                continue
            if 'normalized' in args and abs(b['level']['value']-args['normalized']) > .00011:
                continue
            return dict(out,verified=True)
        except Exception as exc:
            return dict(out,error=str(exc))
    return dict(out,error='send mismatch; inspect before any further write')
