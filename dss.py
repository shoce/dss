# python3 -m py_compile dss.py
#python3	-m	py_compile	dss.py
# TODO separate golang server for thumbs, downloads and cleaning
# https://github.com/yt-dlp/yt-dlp
# TODO download progress reporting https://www.mintlify.wiki/yt-dlp/yt-dlp/api/youtubedl-class#add_progress_hook 
import sys, os, string, datetime, http.server, urllib.parse, urllib.request, json, io, gc, tracemalloc
sys.path.insert(0, "./vendor")
import unidecode, yt_dlp

tracemalloc.start(11)

SP = " "
TAB = "\t"
NL = "\n"
FNAMESEP = SP
TitleAllowedChars = set(string.ascii_letters + string.digits + ".,_" + "-+" + SP)
TitleCharReplacement = "-"
TitleWordsN = 11
TitleCharsMax = 111
YtdlOpts = {
    "quiet": False,
    "js_runtimes": { "deno": { "path": "./deno" } },
}
YtVideoFormat = "bestvideo[vcodec^=avc1][height<=800]+bestaudio[acodec^=mp4a]"
YtVideoMaxFormat = "bestvideo[vcodec^=avc1][height<=1600]+bestaudio[acodec^=mp4a]"
YtAudioFormat = "bestaudio[acodec^=mp4a]"
DownloadsDirDef = "downloads/"
DownloadsDirCleanEnabled = False
DownloadsDirMaxSizeDef = -1
TimeFormatDef = ":%Y:%m%d:%H%M:%S"
ReadBufferSize = 128 * 1024

def perr(msg): print(f"{msg}", file=sys.stderr, flush=True)
def fmtsize(n:int): return f"{n:,},"
def fmttime(t):
    lt = datetime.datetime.fromtimestamp(t).astimezone()
    return lt.strftime(TimeFormatDef) + ("-" if lt.utcoffset().total_seconds() else "+")
def sanitize_filename(name:str):
    name2 = unidecode.unidecode(name)
    name2 = "".join(c if c in TitleAllowedChars else TitleCharReplacement for c in name2)
    name2 = FNAMESEP.join(filter(None, name2.split(SP))).strip(FNAMESEP)
    #perr(f"DEBUG sanitize_filename name [{name2}]")
    return name2

DownloadsDir = os.path.abspath(os.getenv("DownloadsDir", DownloadsDirDef))
os.makedirs(DownloadsDir, exist_ok=True)
if os.getenv("DownloadsDirCleanEnabled"): DownloadsDirCleanEnabled = True
try: DownloadsDirMaxSize = int(os.getenv("DownloadsDirMaxSize"))
except: DownloadsDirMaxSize = DownloadsDirMaxSizeDef
perr(f"DEBUG DownloadsDir [{DownloadsDir}] DownloadsDirCleanEnabled <{DownloadsDirCleanEnabled}> DownloadsDirMaxSize <{fmtsize(DownloadsDirMaxSize)}>")

class DSSHandler(http.server.BaseHTTPRequestHandler):
    server_version = "dss/1.0"
    sys_version = ""

    def do_GET(self):

        urlpath = urllib.parse.urlparse(self.path).path
        perr(f"DEBUG GET [{urlpath}]")

        urlpaths = ("/info/", "/audio/", "/video/", "/videomax/", "/thumb/")
        if urlpath.startswith(urlpaths):

            vurl = urlpath
            for p in urlpaths: vurl = vurl.removeprefix(p)
            if not vurl: return self.send_response_err(f"ERROR video url missing", status=400)
            vurl = "https://" + vurl
            perr(f"DEBUG vurl [{vurl}]")

            ytdlopts = YtdlOpts | {
                "format": YtVideoFormat,
            }
            try: vinfo = yt_dlp.YoutubeDL(ytdlopts).extract_info(vurl, download=False)
            except Exception as err: return self.send_response_err(f"ERROR {err}", status=500)

            vservice = vinfo.get("extractor_key") or "nil-service"
            vservice = sanitize_filename(vservice)
            vid = vinfo.get("id") or "nil-id"
            vid = sanitize_filename(vid)
            vdate = vinfo.get("upload_date") or vinfo.get("release_date") or "nil-date"
            perr(f"DEBUG vservice[{vservice}] vid [{vid}] vdate [{vdate}]")
            filedir = f"{vservice}" + FNAMESEP + f"{vid}"
            vtitle = vinfo.get("title") or "nil-title"
            vtitle = vtitle.strip()
            vtitle = sanitize_filename(vtitle)
            vtitle = FNAMESEP.join(vtitle.split()[:TitleWordsN])
            vtitle = vtitle[:TitleCharsMax]
            filename = f"{vdate}" + FNAMESEP + vtitle
            filename = os.path.join(filedir, filename)

            filename += ".."
            if urlpath.startswith("/info/"): filename += "json"
            elif urlpath.startswith("/audio/"): filename += "m4a"
            elif urlpath.startswith("/video/"): filename += "mp4"
            elif urlpath.startswith("/videomax/"): filename += "max.mp4"
            elif urlpath.startswith("/thumb/"): filename += "jpeg"

            perr(f"DEBUG filename [{filename}]")
            filepath = os.path.join(DownloadsDir, filename)
            perr(f"DEBUG filepath [{filepath}]")
            if os.path.isfile(filepath): return self.send_response_redirect(f"/downloads/{filename}")


        if urlpath.startswith("/info/"):
            
            vinfo["formats"][0]["fragments"] = list( vinfo["formats"][0]["fragments"] )
            respbody = json.dumps(vinfo, indent=TAB, ensure_ascii=False) + NL
            respbody = respbody.encode("utf-8")
            try:
                dirpath = os.path.dirname(filepath)
                if dirpath: os.makedirs(dirpath, exist_ok=True)
                with open(filepath, "wb") as f:
                    f.write(respbody)
            except OSError as open_write_err: return self.send_response_err(f"ERROR {open_write_err}", status=500)

            if os.path.isfile(filepath): self.send_response_redirect(f"/downloads/{filename}")
            else: self.send_response_err(f"ERROR file [{filename}] not found", status=500)

        elif urlpath.startswith("/audio/"):

            ytdlopts = YtdlOpts | {
                "format": YtAudioFormat,
                "outtmpl": filepath,
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "m4a",
                    "preferredquality": "0",
                }],
            }
            try: yt_dlp.YoutubeDL(ytdlopts).download([vurl])
            except Exception as download_err: return self.send_response_err(f"ERROR {download_err}", status=500)

            if os.path.isfile(filepath): self.send_response_redirect(f"/downloads/{filename}")
            else: self.send_response_err(f"ERROR file [{filename}] not found", status=500)

        elif urlpath.startswith("/video/"):

            ytdlopts = YtdlOpts | {
                "format": YtVideoFormat,
                "outtmpl": filepath,
                "merge_output_format": "mp4",
            }
            try: yt_dlp.YoutubeDL(ytdlopts).download([vurl])
            except Exception as download_err: return self.send_response_err(f"ERROR {download_err}", status=500)

            if os.path.isfile(filepath): self.send_response_redirect(f"/downloads/{filename}")
            else: self.send_response_err(f"ERROR file [{filename}] not found", status=500)

        elif urlpath.startswith("/videomax/"):

            ytdlopts = YtdlOpts | {
                "format": YtVideoMaxFormat,
                "outtmpl": filepath,
                "merge_output_format": "mp4",
            }
            try: yt_dlp.YoutubeDL(ytdlopts).download([vurl])
            except Exception as download_err: return self.send_response_err(f"ERROR {download_err}", status=500)

            if os.path.isfile(filepath): self.send_response_redirect(f"/downloads/{filename}")
            else: self.send_response_err(f"ERROR file [{filename}] not found", status=500)

        elif urlpath.startswith("/thumb/"):

            vthumburl = ""
            vthumbheight = 0
            for vt in vinfo.get("thumbnails", []):
                vtu = vt.get("url", "")
                vtupath = urllib.parse.urlparse(vtu).path
                vth = vt.get("height", 0)
                vtpref = vt.get("preference", 0)
                perr(f"DEBUG vinfo thumbnails url [{vtu}] height <{vth}> preference <{vtpref}>")
                if not vtupath.endswith(".jpg"): continue
                if vth > vthumbheight:
                    vthumburl = vtu
                    vthumbheight = vth
            perr(f"DEBUG vthumburl [{vthumburl}] vthumbheight <{vthumbheight}>")

            if not vthumburl: self.send_response_err(f"ERROR vthumburl empty", status=500)

            try:
                vthumbr = urllib.request.urlopen(vthumburl)
                dirpath = os.path.dirname(filepath)
                if dirpath: os.makedirs(dirpath, exist_ok=True)
                with open(filepath, "wb") as f:
                    while True:
                        chunk = vthumbr.read(ReadBufferSize)
                        if not chunk:
                            break
                        f.write(chunk)
            except Exception as url_file_copy_err: return self.send_response_err(f"ERROR {url_file_copy_err}", status=500)

            if os.path.isfile(filepath): self.send_response_redirect(f"/downloads/{filename}")
            else: self.send_response_err(f"ERROR file [{filename}] not found", status=500)

        elif urlpath.startswith("/downloads/"):

            filename = urlpath.removeprefix("/downloads/")
            filename = urllib.parse.unquote(filename)
            perr(f"DEBUG filename [{filename}]")
            if filename.startswith(("/", "../")):
                return self.send_response_err(f"HAHA nice try", status=404)

            if not filename:
                def scandir(rootdir, stripdir):
                    ff = []; ffsize = 0;
                    for f in os.scandir(rootdir):
                        if f.is_dir(follow_symlinks=False):
                            ff2, ffsize2 = scandir(f.path, stripdir)
                            ff.extend(ff2)
                            ffsize += ffsize2
                        if not f.is_file(follow_symlinks=False):
                            continue
                        fstat = f.stat(follow_symlinks=False)
                        fpath = os.path.relpath(f.path, stripdir)
                        ff.append((fpath, fstat.st_size, fstat.st_mtime, fstat.st_atime))
                        ffsize += fstat.st_size
                    return ff, ffsize
                ff, ffsize = scandir(DownloadsDir, DownloadsDir)
                perr(f"DEBUG DownloadsDir [{DownloadsDir}] size <{fmtsize(ffsize)}> DownloadsDirCleanEnabled <{DownloadsDirCleanEnabled}> DownloadsDirMaxSize <{fmtsize(DownloadsDirMaxSize)}>")
                if DownloadsDirCleanEnabled and DownloadsDirMaxSize>0 and ffsize>DownloadsDirMaxSize:
                    ff.sort(key=lambda x: x[3])
                    for f in ff:
                        fpath = os.path.join(DownloadsDir, f[0])
                        perr(f"DEBUG delete file path [{fpath}] size <{fmtsize(f[1])}> mtime <{fmttime(f[2])}> atime <{fmttime(f[3])}>")
                        if DownloadsDirCleanEnabled:
                            try: os.remove(fpath)
                            except OSError as err: perr(f"ERROR delete file path [{fpath}] {err}")
                        ffsize -= f[1]
                        if ffsize < DownloadsDirMaxSize: break
                ff.sort(key=lambda x: x[2])
                self.send_response(200)
                self.send_header("Content-Type", "text/tab-separated-values")
                self.end_headers()
                self.wfile.write(f"URL{NL}{TAB}SIZE{TAB}MTIME{NL}".encode("utf-8"))
                for f in ff: self.wfile.write(
                    f"http://{self.headers.get('Host')}/downloads/{f[0]}{NL}{TAB}<{fmtsize(f[1])}>{TAB}<{fmttime(f[2])}>{NL}"
                  .encode("utf-8"))
                self.wfile.write(
                    f"http://{self.headers.get('Host')}/downloads/{NL}{TAB}<{fmtsize(ffsize)}>{NL}"
                    .encode("utf-8"))
                return

            if filename.endswith(".json"): ctype = "application/json"
            elif filename.endswith(".m4a"): ctype = "audio/mp4"
            elif filename.endswith(".mp4"): ctype = "video/mp4"
            elif filename.endswith(".jpeg"): ctype = "image/jpeg"
            else: return self.send_response_err(f"ERROR invalid file suffix", status=400)

            filepath = os.path.join(DownloadsDir, filename)
            perr(f"DEBUG filepath [{filepath}]")

            if not os.path.isfile(filepath): return self.send_response_err(f"ERROR file not found", status=404)

            try: clength = os.path.getsize(filepath)
            except Exception as err: return self.send_response_err(f"ERROR get file size {err}", status=500)

            try:
                with open(filepath, "rb") as f:
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", clength)
                    self.end_headers()
                    while True:
                        fchunk = f.read(ReadBufferSize)
                        if not fchunk: break
                        self.wfile.write(fchunk)
            except BrokenPipeError as err: perr(f"ERROR serve file {err}")
            except ConnectionResetError as err: perr(f"ERROR serve file {err}")
            except Exception as err: return self.send_response_err(f"ERROR serve file {err}", status=500)

        elif urlpath == "/mem/":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            current, peak = tracemalloc.get_traced_memory()
            self.wfile.write(f"current <{fmtsize(int(current/1024))}kb> {NL}".encode("utf-8"))
            self.wfile.write(f"peak <{fmtsize(int(peak/1024))}kb> {NL}".encode("utf-8"))
            self.wfile.write(f"snapshot.statistics ( {NL}".encode("utf-8"))
            for s in tracemalloc.take_snapshot().statistics("lineno")[:22]:
                if s.size*s.count < 99*1024:
                    continue
                self.wfile.write(f"{TAB}total<{fmtsize(int(s.size*s.count/1024))}kb> size<{fmtsize(int(s.size/1024))}kb> count<{fmtsize(s.count)}> traceback[{s.traceback}] {NL}".encode("utf-8"))
            self.wfile.write(f") {NL}".encode("utf-8"))
            self.wfile.write(f"gc.get_objects ( {NL}".encode("utf-8"))
            for o in gc.get_objects():
                try:
                    size = sys.getsizeof(o)
                    if size < 99*1024:
                        continue
                    self.wfile.write(f"{TAB}size<{fmtsize(int(size/1024))}kb> type[{type(o).__name__}] repr[{repr(o)[:99]}] {NL}".encode("utf-8"))
                except Exception as err:
                    self.wfile.write(f"{TAB}ERROR {err} {NL}".encode("utf-8"))
            self.wfile.write(f") {NL}".encode("utf-8"))
            self.wfile.write(f"{NL}".encode("utf-8"))

        else: self.send_response_err(f"ERROR invalid url path prefix", status=400)


    def send_response_redirect(self, location, status=302):
        perr(f"DEBUG send_response_redirect status <{status}> location [{location}]")
        self.send_response(status)
        self.send_header("Location", location)
        self.end_headers()

    def send_response_err(self, err, add_headers={}, status=400):
        perr(f"DEBUG send_response_err status <{status}> err [{err}]")
        respbody = f"{err}{NL}".encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", len(respbody))
        for hkey, hval in add_headers.items(): self.send_header(hkey, hval)
        self.end_headers()
        self.wfile.write(respbody)

    def log_message(self, format, *args): pass

    def do_HEAD(self): self.send_response_err(f"GET method only", add_headers=dict(Allow="GET"), status=405)
    def do_POST(self): self.send_response_err(f"GET method only", add_headers=dict(Allow="GET"), status=405)



if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("", 80), DSSHandler)
    perr(f"http server listening on :80")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        perr(f"keyboard interrupt; shutting down")
        server.shutdown()


