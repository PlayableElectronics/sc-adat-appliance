#!/usr/bin/env python3
"""awcam: see the AW2816's screen through the webcam, fast.

    awcam.py shot [NAME]     the screen at this moment -> ~/aw2816/cam/NAME.jpg (a blinking cursor can be missing)
    awcam.py held [NAME]     the darkest of the last second: the blinking cursor, armed buttons and the scene number are
                             always visible. What the MCP server and `./lab aw screen` show.
    awcam.py stop            stop the camera (it also stops by itself after 5 minutes)

One ffmpeg (in the audio-study image, container `awcam-live`) keeps the newest frames in a RAM folder, so a photo is a file
copy instead of a container start. The first photo starts it. Stop it before a take."""
import os, shutil, subprocess, sys, time

LIVE = os.environ.get('AWCAM_LIVE', '/dev/shm/awcam')
OUT = os.path.expanduser('~/aw2816/cam')
NAME, DEV = 'awcam-live', os.environ.get('AWCAM_DEV', '/dev/video0')
CROP = os.environ.get('AWCAM_CROP', 'crop=790:570:630:105')
LIFE = 300             # seconds; it costs most of a CPU core, so it doesn't stay on
LAG = 0.6              # a change shows within 0.15 s, the LCD has settled after 0.6 s (measured 2026-12-23)
HOLD = 1.0             # the held view then needs a whole blink on the new screen


class CamError(Exception):
    pass


def running():
    r = subprocess.run(['docker', 'ps', '-q', '-f', 'name=^%s$' % NAME], capture_output=True, text=True)
    return bool(r.stdout.strip())


def start():
    if not os.path.exists(DEV): raise CamError('no camera at %s' % DEV)
    os.makedirs(LIVE, exist_ok=True)
    clear()
    # one thread per codec: frame threads queue frames (the picture was 1.4 s late). 7 frames at 6/s span one blink.
    graph = ('[0]fps=6,%s,split=2[a][b];[a]eq=contrast=1.6:brightness=-0.25:gamma=0.7[shot];'
             '[b]format=gray,tmedian=radius=3:percentile=0,eq=contrast=1.6:brightness=-0.15[held]' % CROP)
    out = lambda pad, f: ['-map', pad, '-f', 'image2', '-update', '1', '-atomic_writing', '1', '-q:v', '3', '-threads', '1', '/live/' + f]
    r = subprocess.run(['docker', 'run', '-d', '--rm', '--network', 'none', '--name', NAME, '-u',
                        '%d:%d' % (os.getuid(), os.getgid()), '--group-add', str(os.stat(DEV).st_gid), '--device', DEV,
                        '-v', LIVE + ':/live', '--entrypoint', 'timeout', 'audio-study:latest', str(LIFE), 'ffmpeg',
                        '-hide_banner', '-loglevel', 'error', '-nostdin', '-fflags', 'nobuffer', '-threads', '1', '-f', 'v4l2', '-input_format', 'mjpeg',
                        '-framerate', '10', '-video_size', '1920x1080', '-i', DEV, '-filter_complex', graph]
                       + out('[shot]', 'shot.jpg') + out('[held]', 'held.jpg'), capture_output=True, text=True)
    if r.returncode: raise CamError('camera did not start: %s' % r.stderr.strip()[-300:])


def stop():
    subprocess.run(['docker', 'stop', '-t', '1', NAME], capture_output=True)
    clear()


def clear():
    for f in ('shot.jpg', 'held.jpg'):          # an old frame must never pass for a live one
        if os.path.exists(os.path.join(LIVE, f)): os.remove(os.path.join(LIVE, f))


def frame(kind='shot', settle=LAG):
    """Path of a live frame taken at least `settle` seconds from now (held: a whole blink after that)."""
    path = os.path.join(LIVE, kind + '.jpg')
    want = time.time() + settle + (0 if kind == 'shot' else HOLD)
    fresh = lambda age: os.path.exists(path) and time.time() - os.path.getmtime(path) < age
    if not fresh(2) and not running(): start(); want += 1.0
    end = want + 8
    while time.time() < end:
        if os.path.exists(path) and os.path.getmtime(path) >= want: return path
        time.sleep(0.03)
    raise CamError('the camera gives no picture (docker logs %s)' % NAME)


def shot(name='screen', kind='shot', settle=LAG):
    os.makedirs(OUT, exist_ok=True)
    to = os.path.join(OUT, name + '.jpg')
    shutil.copyfile(frame(kind, settle), to + '.new'); os.replace(to + '.new', to)      # old photos may be root's
    return to


def main(argv):
    cmd, name = (argv + ['shot'])[0], argv[1] if len(argv) > 1 else None
    try:
        if cmd == 'stop': stop(); print('stopped')
        elif cmd in ('shot', 'held'): print(shot(name or 'screen', cmd))
        else: print(__doc__); return 2
    except CamError as e:
        print('awcam: %s' % e, file=sys.stderr); return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
