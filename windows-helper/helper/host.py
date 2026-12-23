"""Link2Video native messaging host. No listening HTTP server or shell commands."""
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit, parse_qs
from urllib.request import urlopen
import uuid

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / 'config.json'
HOST = 'com.link2video.downloader'
MAX_MESSAGE = 16384
VERSION = '1.1.0'
QUALITIES = (480, 720, 1080, 1440, 2160)
TIME_LIMIT = 2 * 60 * 60
# Updated yt-dlp copies live in their own folders. engine.json names the one in use,
# so an interrupted update can never damage the copy that already works.
ENGINES = ROOT / 'engines'
ENGINE_FILE = ROOT / 'engine.json'
CHECK_FILE = ROOT / 'last-check.txt'
CHECK_EVERY = 24 * 60 * 60
PYPI_URL = 'https://pypi.org/pypi/yt-dlp/json'
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
write_lock = threading.Lock()
state_lock = threading.Lock()
active = None

def validate_url(value):
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError('Paste one supported video URL.')
    p = urlsplit(value.strip())
    if p.scheme != 'https' or p.username or p.password or p.port not in (None, 443):
        raise ValueError('Use an HTTPS video URL without login details or a custom port.')
    host = (p.hostname or '').lower()
    path = p.path
    ok = False
    if host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'):
        ok = (path == '/watch' and bool(parse_qs(p.query).get('v'))) or bool(re.fullmatch(r'/(shorts|live)/[\w-]+/?', path))
    elif host == 'youtu.be':
        ok = bool(re.fullmatch(r'/[\w-]+/?', path))
    elif host in ('instagram.com', 'www.instagram.com'):
        ok = bool(re.fullmatch(r'/(reel|reels|p)/[\w-]+/?', path))
    elif host in ('tiktok.com', 'www.tiktok.com', 'm.tiktok.com'):
        ok = bool(re.fullmatch(r'/@[^/]+/video/\d+/?', path)) or path.startswith('/t/')
    elif host in ('vm.tiktok.com', 'vt.tiktok.com'):
        ok = bool(re.fullmatch(r'/[\w-]+/?', path))
    elif host in ('facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com'):
        video_id = parse_qs(p.query).get('v', [''])[0]
        ok = (
            (path in ('/watch', '/watch/', '/video.php', '/video/video.php') and video_id.isdigit())
            or bool(re.fullmatch(r'/reel/\d+/?', path))
            or bool(re.fullmatch(r'/(?:[^/]+/)?videos/(?:[^/]+/)?\d+/?', path))
            or bool(re.fullmatch(r'/share/[vr]/[A-Za-z0-9_-]+/?', path))
        )
    elif host == 'fb.watch':
        ok = bool(re.fullmatch(r'/[A-Za-z0-9_-]+/?', path))
    if not ok:
        raise ValueError('Use a YouTube, Instagram, TikTok, or Facebook video/reel link.')
    return value.strip()

def read_message(stream):
    header = stream.read(4)
    if not header:
        return None
    if len(header) != 4:
        raise ValueError('Incomplete message header')
    size = struct.unpack('<I', header)[0]
    if size > MAX_MESSAGE:
        raise ValueError('Message too large')
    data = stream.read(size)
    if len(data) != size:
        raise ValueError('Incomplete message')
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ValueError('Expected an object')
    return result

def send(**data):
    raw = json.dumps(data, ensure_ascii=True).encode('utf-8')
    with write_lock:
        sys.stdout.buffer.write(struct.pack('<I', len(raw)) + raw)
        sys.stdout.buffer.flush()

def stop(job):
    job['cancel'].set()
    with state_lock:
        proc = job.get('proc')
    if proc and proc.poll() is None:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            proc.kill()

def version_key(text):
    return tuple(int(n) for n in re.findall(r'\d+', text or '')[:4])

def engine_env(folder=None):
    env = os.environ.copy()
    env.pop('PYTHONPATH', None)
    env['PYTHONIOENCODING'] = 'utf-8'
    if folder is None:
        try:
            name = json.loads(ENGINE_FILE.read_text(encoding='utf-8'))['folder']
            if re.fullmatch(r'[0-9a-f]{32}', name) and (ENGINES / name / 'yt_dlp').is_dir():
                folder = ENGINES / name
        except (OSError, ValueError, KeyError, TypeError):
            pass
    if folder:
        env['PYTHONPATH'] = str(folder)
    return env

def run_job(job, cmd, env, limit):
    # Runs a cancellable child process and returns its output, or None if it failed.
    with state_lock:
        if job['cancel'].is_set():
            raise InterruptedError()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                text=True, encoding='utf-8', errors='replace', env=env, creationflags=NO_WINDOW)
        job['proc'] = proc
    try:
        out, _ = proc.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        out = None
    if job['cancel'].is_set():
        raise InterruptedError()
    return out if proc.returncode == 0 else None

def check_due():
    try:
        age = time.time() - float(CHECK_FILE.read_text())
        return not 0 <= age < CHECK_EVERY
    except (OSError, ValueError):
        return True

def update_engine(job):
    # Returns True only when a newer, working yt-dlp was installed. Never blocks a download.
    folder = None
    try:
        with urlopen(PYPI_URL, timeout=10) as response:
            latest = json.load(response)['info']['version']
        if not re.fullmatch(r'\d+(\.\d+)+', latest):
            return False
        current = run_job(job, [sys.executable, '-m', 'yt_dlp', '--version'], engine_env(), 60)
        if current and version_key(current) >= version_key(latest):
            CHECK_FILE.write_text(str(time.time()))
            return False
        send(type='progress', text='Updating the downloader (about a minute)…', percent=0)
        ENGINES.mkdir(exist_ok=True)
        name = uuid.uuid4().hex
        folder = ENGINES / name
        installed = run_job(job, [sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input',
                                  '--only-binary', ':all:', '--target', str(folder),
                                  'yt-dlp[default,curl-cffi]==' + latest], engine_env(), 600)
        works = installed is not None and run_job(
            job, [sys.executable, '-m', 'yt_dlp', '--version'], engine_env(folder), 60)
        if not works or version_key(works) != version_key(latest):
            shutil.rmtree(folder, ignore_errors=True)
            return False
        temporary = ENGINES / (name + '.json')
        temporary.write_text(json.dumps({'folder': name, 'version': latest}), encoding='utf-8')
        os.replace(temporary, ENGINE_FILE)
        CHECK_FILE.write_text(str(time.time()))
        # Old copies go after a day, in case another tab is still downloading with one.
        for old in ENGINES.iterdir():
            if old.is_dir() and old.name != name and time.time() - old.stat().st_mtime > CHECK_EVERY:
                shutil.rmtree(old, ignore_errors=True)
        return True
    except InterruptedError:
        if folder:
            shutil.rmtree(folder, ignore_errors=True)
        raise
    except Exception:
        if folder:
            shutil.rmtree(folder, ignore_errors=True)
        return False

def number(text):
    try:
        value = float(text)
        return value if 0 <= value < float('inf') else None
    except ValueError:
        return None

def size_text(value):
    for unit in ('B', 'KB', 'MB'):
        if value < 1024:
            return f'{value:.0f} {unit}' if unit != 'MB' else f'{value:.1f} MB'
        value /= 1024
    return f'{value:.2f} GB'

def progress_info(line):
    # Turns one yt-dlp progress line into (percent, details for the page, text such as
    # "Downloading video… 45% · 3.2 MB/s · 12.1 MB of 26.8 MB · 0:05 left").
    parts = (line[len('L2V_PROGRESS:'):].split('|') + [''] * 8)[:8]
    done, total, estimate, speed, eta = (number(x.strip()) for x in parts[:5])
    total = total or estimate
    match = re.search(r'(\d+(?:\.\d+)?)%', parts[5])
    pct = min(100, float(match.group(1))) if match else (min(100, done * 100 / total) if done and total else 0)
    if pct >= 100:
        return pct, {'stage': 'processing'}, 'Processing audio/video…'
    vcodec, acodec = parts[6].strip(), parts[7].strip()
    kind = ' audio' if vcodec == 'none' else ' video' if acodec == 'none' else ''
    text = [f'Downloading{kind}… {pct:.0f}%' if total or match else f'Downloading{kind}…']
    if speed:
        text.append(size_text(speed) + '/s')
    if done is not None:
        text.append(size_text(done) + (' of ' + size_text(total) if total else ''))
    if eta is not None:
        minutes, seconds = divmod(int(eta), 60)
        text.append(f'{minutes}:{seconds:02d} left')
    info = {'stage': kind.strip() or 'file', 'known': bool(total or match), 'speed': speed, 'eta': eta,
            'downloaded': done, 'total': total}
    return pct, info, ' · '.join(text)

def clean_name(value, limit):
    # Same look-alike characters yt-dlp uses for the ones Windows does not allow.
    text = str(value or '').encode('utf-8', 'ignore').decode('utf-8')
    text = text.translate(str.maketrans('<>:"/\\|?*', '＜＞：＂⧸⧹｜？＊'))
    text = ' '.join(re.sub(r'[\x00-\x1f\x7f]', ' ', text).split())
    return text[:limit].strip(' .')

def find_media(work, printed):
    root = work.resolve()
    for file in printed:
        if file.is_file() and file.resolve().is_relative_to(root):
            return file
    found = [f for f in work.iterdir() if f.is_file() and f.suffix.lower() not in ('.part', '.ytdl', '.temp', '.json')]
    return max(found, key=lambda f: f.stat().st_size, default=None)

def save_media(file, meta, destination):
    video_id = clean_name(meta.get('id'), 40)
    title = clean_name(meta.get('title'), 100)
    tail = (f' [{video_id}]' if video_id else '') + ' - ' + uuid.uuid4().hex[:8] + file.suffix
    try:
        target = destination / ((title or 'video') + tail)
        shutil.move(str(file), target)
    except OSError:
        if not file.is_file():
            raise
        target = destination / ('video' + tail)
        shutil.move(str(file), target)
    return str(target)

def command(url, mode, quality, output, cfg):
    cmd = [sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-playlist', '--max-downloads', '1',
           '--no-colors', '--newline', '--progress', '--progress-delta', '1',
           '--progress-template', 'download:L2V_PROGRESS:%(progress.downloaded_bytes)s|%(progress.total_bytes)s|'
           '%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|%(progress._percent_str)s|'
           '%(info.vcodec)s|%(info.acodec)s',
           # JSON output is plain ASCII, so no title or folder name can be garbled on the way.
           '--print', 'before_dl:L2V_META:%(.{title,id})j',
           '--print', 'after_move:L2V_FILE:%(filepath)j',
           '--print', 'after_move:L2V_META:%(.{title,id})j', '--no-simulate',
           '--socket-timeout', '30', '--retries', '3', '--fragment-retries', '3',
           '--max-filesize', '2G' if quality <= 1080 else '10G',
           '--ffmpeg-location', str(Path(cfg['ffmpeg']).parent),
           '--js-runtimes', 'deno:' + cfg['deno'],
           '-o', str(output / 'media.%(ext)s')]
    if mode == 'audio':
        cmd += ['-f', 'bestaudio/best', '-x', '--audio-format', 'mp3', '--audio-quality', '192K']
    else:
        cmd += ['-f', 'bv*+ba/b/bv', '-S', f'res:{quality},ext:mp4:m4a', '--merge-output-format', 'mp4']
    return cmd + ['--', url]

def fetch(job, url, mode, quality, cfg, destination):
    with tempfile.TemporaryDirectory(prefix='link2video-', ignore_cleanup_errors=True) as work:
        work = Path(work)
        cmd = command(url, mode, quality, work, cfg)
        with state_lock:
            if job['cancel'].is_set():
                raise InterruptedError()
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace',
                                    env=engine_env(), creationflags=NO_WINDOW)
            job['proc'] = proc
        send(type='progress', text='Reading video information…', percent=0)
        errors = []
        files = []
        meta = {}
        for line in proc.stdout:
            line = line.strip()
            if line.startswith('L2V_PROGRESS:'):
                pct, info, text = progress_info(line)
                send(type='progress', text=text, percent=pct, title=str(meta.get('title') or '')[:300], info=info)
            elif line.startswith('L2V_FILE:'):
                files.append(Path(json.loads(line[len('L2V_FILE:'):])))
            elif line.startswith('L2V_META:'):
                meta = json.loads(line[len('L2V_META:'):])
            elif 'larger than max-filesize' in line:
                errors.append('This video is larger than the size limit. Choose a lower quality and try again.')
            elif 'ERROR:' in line or 'WARNING:' in line:
                errors.append(line[-700:])
                errors = errors[-4:]
        code = proc.wait()
        if job['cancel'].is_set():
            raise InterruptedError()
        # yt-dlp may return 101 after --max-downloads reaches its limit.
        if code not in (0, 101) or not files:
            raise RuntimeError('\n'.join(errors) or 'No downloadable video found. The platform may require login or block this request.')
        file = find_media(work, files)
        if not file:
            raise RuntimeError('The download finished but its file is missing. Antivirus software may have removed it.')
        return [save_media(file, meta, destination)], str(meta.get('title') or '')[:300]

def download(job, url, mode, quality, cfg):
    global active
    def timeout():
        job['timeout'] = True
        stop(job)
    timer = threading.Timer(TIME_LIMIT, timeout)
    timer.daemon = True
    timer.start()
    try:
        destination = Path(cfg['downloads'])
        destination.mkdir(parents=True, exist_ok=True)
        checked = check_due()
        if checked:
            send(type='progress', text='Checking for downloader updates…', percent=0)
            update_engine(job)
        try:
            saved, title = fetch(job, url, mode, quality, cfg, destination)
        except RuntimeError:
            # Sites change often. If a newer downloader exists, install it and try once more.
            if checked or not update_engine(job):
                raise
            saved, title = fetch(job, url, mode, quality, cfg, destination)
        send(type='done', files=saved, title=title, text='Saved to your Link2Video folder.')
    except InterruptedError:
        send(type='cancelled', text='Download timed out after 2 hours.' if job.get('timeout') else 'Download cancelled.')
    except Exception as exc:
        stop(job)
        send(type='error', text=str(exc)[:2400])
    finally:
        timer.cancel()
        with state_lock:
            active = None

def show_file(value, downloads):
    # Only files inside the Link2Video folder can be shown.
    file = Path(str(value or '')).resolve()
    if not file.is_relative_to(downloads.resolve()) or not file.is_file() or '"' in str(file):
        send(type='notice', text='That file was moved or deleted.')
        return
    subprocess.Popen(f'explorer /select,"{file}"')

def main():
    global active
    if os.name == 'nt':
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    cfg = json.loads(CONFIG.read_text(encoding='utf-8-sig'))
    if len(sys.argv) < 2 or sys.argv[1] not in cfg['origins']:
        return 1
    try:
        while True:
            msg = read_message(sys.stdin.buffer)
            if msg is None:
                break
            action = msg.get('action')
            try:
                if action == 'ping':
                    send(type='ready', text='Local helper connected', downloads=cfg['downloads'],
                         version=VERSION, qualities=QUALITIES)
                elif action == 'openFolder':
                    folder = Path(cfg['downloads'])
                    folder.mkdir(parents=True, exist_ok=True)
                    os.startfile(str(folder))
                elif action == 'showFile':
                    show_file(msg.get('file'), Path(cfg['downloads']))
                elif action == 'cancel':
                    if active:
                        stop(active)
                elif action == 'download':
                    if active:
                        raise ValueError('Wait for the current download to finish.')
                    url = validate_url(msg.get('url'))
                    mode, quality = msg.get('mode'), msg.get('quality')
                    if mode not in ('video', 'audio') or quality not in QUALITIES:
                        raise ValueError('Invalid download option')
                    job = {'cancel': threading.Event(), 'proc': None}
                    active = job
                    threading.Thread(target=download, args=(job, url, mode, quality, cfg), daemon=True).start()
                else:
                    raise ValueError('Unknown action')
            except (ValueError, OSError) as exc:
                send(type='error', text=str(exc))
    finally:
        if active:
            stop(active)
    return 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
