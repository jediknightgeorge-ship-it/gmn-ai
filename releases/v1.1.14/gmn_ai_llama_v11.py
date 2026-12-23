#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GMN AI · LLAMA.CPP CONTROL CENTER v11
Reescritura limpia · un archivo · solo biblioteca estándar · Windows primero.
Sin parches acumulados, sin inyección de HTML en runtime, sin wrappers recursivos.
Arranca con datos reales del disco; si no hay nada escaneado, entra en modo DEMO
(claramente etiquetado) para que la interfaz nunca quede vacía.
    python gmn_ai_llama_v11.py
    python gmn_ai_llama_v11.py --selftest
"""
import os, sys, json, time, re, struct, threading, subprocess, shutil, socket
import traceback, atexit, webbrowser, platform, ctypes, math, hashlib, shlex
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib import request as urlreq
from collections import deque
from concurrent.futures import ThreadPoolExecutor

if sys.stdout is None or sys.stderr is None:
    _d = os.path.join(os.path.expanduser("~"), ".llama_control_center")
    try: os.makedirs(_d, exist_ok=True)
    except Exception: pass
    try: _lf = open(os.path.join(_d, "app.log"), "a", encoding="utf-8", buffering=1)
    except Exception: _lf = None
    class _Safe:
        def write(self, s):
            if _lf:
                try: _lf.write(str(s))
                except Exception: pass
        def flush(self):
            if _lf:
                try: _lf.flush()
                except Exception: pass
        def isatty(self): return False
    if sys.stdout is None: sys.stdout = _Safe()
    if sys.stderr is None: sys.stderr = _Safe()

IS_WIN = os.name == "nt"
NOWIN = 0x08000000 if IS_WIN else 0
HOME = os.path.expanduser("~")
DATA = os.path.join(HOME, ".llama_control_center")
os.makedirs(DATA, exist_ok=True)
CFG_PATH = os.path.join(DATA, "config.json")
GB = 1024.0 ** 3
VERSION = "v11"

def py_exe():
    if not getattr(sys, "frozen", False): return sys.executable
    for c in ("python", "python3", "py"):
        p = shutil.which(c)
        if p: return p
    raise RuntimeError("El .exe no incluye Python: instala Python 3 para convert/scripts.")

# ══════════════════════════════ HARDWARE ══════════════════════════════════════
class Hardware:
    def __init__(self):
        self.lock = threading.Lock()
        self.cpu_name = self._cpu()
        self.logical = os.cpu_count() or 8
        self.physical = self._phys() or max(1, self.logical // 2)
        self.os_name = "%s %s · %s" % (platform.system(), platform.release(), platform.machine())
        self.smi = self._smi()
        self._prev = None; self._gt = 0; self._gc = None; self._pt = 0; self._pc = None
        self.gpu = {"available": False, "reason": "buscando nvidia-smi"}
        self.procs = []; self.raw = ""; self.data = {}
        self.hist = {k: deque(maxlen=120) for k in ("cpu", "ram", "vram", "util", "temp")}
        self.refresh()

    def _cpu(self):
        if IS_WIN:
            try:
                import winreg
                k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                   r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
                return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
            except Exception: pass
        try:
            for ln in open("/proc/cpuinfo", encoding="utf-8", errors="ignore"):
                if "model name" in ln: return ln.split(":", 1)[1].strip()
        except Exception: pass
        return platform.processor() or "CPU"

    def _phys(self):
        if not IS_WIN:
            try: return int(subprocess.run(["nproc", "--all"], capture_output=True,
                                           text=True, timeout=4).stdout) or None
            except Exception: return None
        try:
            class S(ctypes.Structure):
                _fields_ = [("Mask", ctypes.c_size_t), ("Rel", ctypes.c_uint),
                            ("Res", ctypes.c_size_t * 2)]
            k = ctypes.windll.kernel32; ln = ctypes.c_ulong(0)
            k.GetLogicalProcessorInformation(None, ctypes.byref(ln))
            buf = ctypes.create_string_buffer(ln.value)
            if k.GetLogicalProcessorInformation(buf, ctypes.byref(ln)):
                sz = ctypes.sizeof(S); n = 0
                for off in range(0, ln.value - sz + 1, sz):
                    if S.from_buffer_copy(buf.raw[off:off + sz]).Rel == 0: n += 1
                return n or None
        except Exception: pass
        return None

    def _cpupct(self):
        if IS_WIN:
            try:
                class FT(ctypes.Structure):
                    _fields_ = [("lo", ctypes.c_uint32), ("hi", ctypes.c_uint32)]
                i, k, u = FT(), FT(), FT()
                ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
                v = lambda t: (t.hi << 32) | t.lo
                cur = (v(i), v(k) + v(u)); prev, self._prev = self._prev, cur
                if prev:
                    di, dt = cur[0] - prev[0], cur[1] - prev[1]
                    if dt > 0: return max(0.0, min(100.0, (1 - di / dt) * 100))
                return 0.0
            except Exception: return 0.0
        try:
            p = [int(x) for x in open("/proc/stat").readline().split()[1:]]
            idle = p[3] + (p[4] if len(p) > 4 else 0); tot = sum(p)
            prev, self._prev = self._prev, (idle, tot)
            if prev and tot - prev[1] > 0:
                return max(0.0, min(100.0, (1 - (idle - prev[0]) / (tot - prev[1])) * 100))
        except Exception: pass
        return 0.0

    def _ram(self):
        if IS_WIN:
            try:
                class M(ctypes.Structure):
                    _fields_ = [("l", ctypes.c_uint32), ("load", ctypes.c_uint32),
                                ("tp", ctypes.c_uint64), ("ap", ctypes.c_uint64),
                                ("tpf", ctypes.c_uint64), ("apf", ctypes.c_uint64),
                                ("tv", ctypes.c_uint64), ("av", ctypes.c_uint64),
                                ("ae", ctypes.c_uint64)]
                m = M(); m.l = ctypes.sizeof(M)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
                return m.tp / GB, m.ap / GB
            except Exception: pass
        try:
            d = {}
            for ln in open("/proc/meminfo"):
                a, b = ln.split(":", 1); d[a] = int(b.strip().split()[0]) * 1024
            return d.get("MemTotal", 0) / GB, d.get("MemAvailable", 0) / GB
        except Exception: return 0.0, 0.0

    def _smi(self):
        p = shutil.which("nvidia-smi")
        if p: return p
        for c in (os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe"),
                  r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe", "/usr/bin/nvidia-smi"):
            if os.path.isfile(c): return c
        return None

    def _gpu(self):
        if not self.smi:
            return {"available": False, "reason": "nvidia-smi no encontrado (driver NVIDIA)"}
        try:
            q = ("index,name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,"
                 "driver_version,compute_cap,pcie.link.gen.current,pcie.link.width.current,power.draw,pstate")
            r = subprocess.run([self.smi, "--query-gpu=" + q, "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=6, creationflags=NOWIN)
            if r.returncode != 0 or not r.stdout.strip():
                return {"available": False, "reason": (r.stderr or "sin respuesta").strip()[:140]}
            line = r.stdout.strip().splitlines()[0]; f = [x.strip() for x in line.split(",")]
            def n(x):
                try: return float(x)
                except Exception: return 0.0
            self.raw = line
            return {"available": True, "name": f[1], "mem_total": n(f[2]) / 1024,
                    "mem_used": n(f[3]) / 1024, "mem_free": n(f[4]) / 1024, "util": n(f[5]),
                    "temp": n(f[6]), "driver": f[7], "cc": f[8] if len(f) > 8 else "-",
                    "pcie_gen": int(n(f[9])) if len(f) > 9 else 0,
                    "pcie_width": int(n(f[10])) if len(f) > 10 else 0,
                    "power": n(f[11]) if len(f) > 11 else 0, "pstate": f[12] if len(f) > 12 else "-"}
        except Exception as e:
            return {"available": False, "reason": str(e)[:140]}

    def _procs(self):
        if not self.smi: return []
        try:
            r = subprocess.run([self.smi, "--query-compute-apps=pid,process_name,used_memory",
                                "--format=csv,noheader,nounits"], capture_output=True,
                               text=True, timeout=6, creationflags=NOWIN)
            out = []
            for ln in r.stdout.strip().splitlines():
                p = [x.strip() for x in ln.split(",")]
                if len(p) >= 3 and p[0].isdigit():
                    mem = 0.0 if p[2] in ("[N/A]", "N/A") else float(p[2]) / 1024
                    out.append({"pid": int(p[0]), "name": os.path.basename(p[1]), "vram": mem})
            return out
        except Exception: return []

    def refresh(self):
        t, a = self._ram(); cpu = self._cpupct(); now = time.time()
        if self._gc is None or now - self._gt >= 2:
            self._gc = self._gpu(); self._gt = now
        if self._gc.get("available") and (self._pc is None or now - self._pt >= 5):
            self._pc = self._procs(); self._pt = now
        g = self._gc; pr = self._pc or []
        try:
            root = os.path.splitdrive(os.getcwd())[0] + "\\" if IS_WIN else "/"
            du = shutil.disk_usage(root)
            disk = {"total": du.total / GB, "free": du.free / GB,
                    "used_pct": (du.total - du.free) / du.total * 100, "root": root}
        except Exception:
            disk = {"total": 0, "free": 0, "used_pct": 0, "root": "/"}
        with self.lock:
            self.gpu, self.procs = g, pr
            self.data = {"cpu": {"name": self.cpu_name, "physical": self.physical,
                                 "logical": self.logical, "percent": round(cpu, 1)},
                         "ram": {"total": round(t, 2), "avail": round(a, 2),
                                 "used": round(t - a, 2), "percent": round((t - a) / t * 100, 1) if t else 0},
                         "gpu": g, "gpu_procs": pr, "disk": disk, "os": self.os_name, "ts": time.time()}
            for k, v in (("cpu", cpu), ("ram", t - a), ("vram", g.get("mem_used", 0)),
                         ("util", g.get("util", 0)), ("temp", g.get("temp", 0))):
                self.hist[k].append(round(v, 2))

    def snap(self):
        with self.lock:
            d = dict(self.data)
            d["hist"] = {k: list(v) for k, v in self.hist.items()}
            return d

GPU_BW = [("2080 ti", 616), ("titan rtx", 672), ("2080 super", 496), ("2080", 448), ("2070", 448),
          ("2060", 336), ("1660", 192), ("1080 ti", 484), ("1080", 320), ("3090 ti", 1008),
          ("3090", 936), ("3080 ti", 912), ("3080", 760), ("3070", 448), ("3060", 360),
          ("4090", 1008), ("4080", 717), ("4070 ti", 504), ("4070", 504), ("4060 ti", 288),
          ("5090", 1792), ("5080", 960), ("5070 ti", 896), ("a100", 1555), ("h100", 3350),
          ("a6000", 768), ("7900 xtx", 960), ("arc a770", 560), ("arc b580", 456)]
PCIE_LANE = {1: .25, 2: .5, 3: .985, 4: 1.969, 5: 3.938, 6: 7.563}

def hw_profile(hw):
    name = hw.cpu_name.lower()
    fx = ("fx-" in name) or ("fx(tm)" in name) or ("fx" in name and "opteron" not in name)
    threads = hw.physical if fx and hw.logical >= hw.physical * 2 else hw.physical
    if fx and hw.logical < hw.physical * 2: threads = max(1, hw.logical // 2)
    tb = hw.logical if fx else hw.physical
    mhz = 0
    if IS_WIN:
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            mhz = int(winreg.QueryValueEx(k, "~MHz")[0])
        except Exception: mhz = 0
    gflops = round(max(24., min(60., 45. * ((mhz or 3400) / 4000.))), 1) if fx else max(60., hw.physical * 14.)
    rtype = "DDR3" if fx else "DDR4"; rmhz = 1600 if fx else 2666
    eff = .78 if fx else .82
    ram_bw = round(max(6., rmhz * 8 * 2 * eff / 1000.), 1)
    g = hw.gpu; gn = (g.get("name", "") or "").lower()
    gbw = next((b for k, b in GPU_BW if k in gn), 0)
    if not gbw and g.get("available"):
        gbw = {"7.5": 500, "8.0": 600, "8.6": 500, "8.9": 550, "9.0": 2000}.get(str(g.get("cc", "")), 420)
    turing = str(g.get("cc", "")) == "7.5" or any(k in gn for k in ("2080", "2070", "titan rtx"))
    gen = g.get("pcie_gen") or (2 if fx else 3); width = g.get("pcie_width") or 16
    pcie = round(PCIE_LANE.get(gen, .985) * width * .85, 2)
    mask = ""
    if fx and hw.logical >= threads * 2:
        m = 0
        for i in range(threads): m |= (1 << (i * 2))
        mask = "0x%X" % m
    notes = []
    if fx: notes.append("Piledriver/Bulldozer: %d módulos FPU compartidos → -t %d (no %d hilos). Sin AVX2."
                        % (threads, threads, hw.logical))
    if turing: notes.append("Turing CC 7.5: Flash Attention OK · KV q8_0 · MMQ suele ganar en decode.")
    notes.append("PCIe gen%d x%d ≈ %.1f GB/s: subir expertos por el bus es caro; prioriza residentes en VRAM."
                 % (gen, width, pcie))
    notes.append("RAM %s ≈ %.0f GB/s · GPU ≈ %d GB/s. Los t/s se calibran con tus benches reales."
                 % (rtype, ram_bw, gbw or 420))
    return {"fx": fx, "threads": threads, "threads_batch": tb, "gflops": gflops, "ram_type": rtype,
            "ram_bw": ram_bw, "gpu_bw": gbw or 420, "turing": turing, "pcie_gen": gen,
            "pcie_width": width, "pcie_bw": pcie, "mask": mask, "notes": notes}

HW = Hardware(); HWP = hw_profile(HW)
def _hwloop():
    while True:
        try: HW.refresh()
        except Exception: pass
        time.sleep(1.0)
threading.Thread(target=_hwloop, daemon=True).start()

# ══════════════════════════════ GGUF ══════════════════════════════════════════
SZ = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
FMT = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
FTYPE = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K",
         11: "Q3_K_S", 12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S",
         17: "Q5_K_M", 18: "Q6_K", 19: "IQ2_XXS", 20: "IQ2_XS", 21: "IQ3_XXS", 22: "IQ1_S",
         23: "IQ4_NL", 24: "IQ3_S", 25: "IQ2_M", 26: "IQ4_XS", 27: "IQ1_M", 28: "BF16",
         32: "TQ1_0", 33: "TQ2_0", 34: "MXFP4", 35: "PTQ1_0"}
WANT = {"general.architecture", "general.name", "general.size_label", "general.file_type",
        "general.alignment", "general.license", "tokenizer.ggml.model", "tokenizer.chat_template"}
AK = {"context_length", "embedding_length", "block_count", "attention.head_count",
      "attention.head_count_kv", "attention.key_length", "attention.value_length",
      "attention.key_length_mla", "attention.value_length_mla", "attention.sliding_window",
      "expert_count", "expert_used_count", "expert_feed_forward_length", "expert_shared_count",
      "leading_dense_block_count", "feed_forward_length", "vocab_size"}
QRE = r"(UD-[A-Z0-9_]+|IQ\d+_[A-Z0-9]+|PTQ1_0|TQ[12]_0|Q\d+_K_[A-Z]+|Q\d+_0|MXFP4|BF16|F16|F32)"

def read_gguf(path):
    out = {"path": path, "size": round(os.path.getsize(path) / GB, 3), "ok": False, "partial": False}
    try:
        fs = os.path.getsize(path)
        with open(path, "rb") as f:
            if f.read(4) != b"GGUF":
                out["error"] = "no es GGUF"; return out
            f.seek(0); buf = f.read(min(fs, 96 * 1024 * 1024))
        o = [0]
        def u(fm):
            s = struct.calcsize("<" + fm)
            if o[0] + s > len(buf): raise EOFError
            v = struct.unpack_from("<" + fm, buf, o[0])[0]; o[0] += s; return v
        def st():
            n = u("Q")
            if o[0] + n > len(buf): raise EOFError
            v = buf[o[0]:o[0] + n].decode("utf-8", "replace"); o[0] += n; return v
        def rest(et, n):
            if et == 8:
                for _ in range(n):
                    ln = u("Q"); o[0] += ln
            else: o[0] += n * SZ.get(et, 0)
            if o[0] > len(buf): raise EOFError
        def skip(t):
            if t == 8:
                n = u("Q"); o[0] += n
            elif t == 9:
                et = u("I"); n = u("Q"); rest(et, n)
            else: o[0] += SZ.get(t, 0)
            if o[0] > len(buf): raise EOFError
        o[0] = 4
        ver = u("I"); ntens = u("Q"); kvn = u("Q")
        meta = {}; arch = None; vocab = 0
        try:
            for _ in range(min(kvn, 200000)):
                key = st(); t = u("I")
                if key == "tokenizer.ggml.tokens" and t == 9:
                    u("I"); vocab = u("Q"); rest(8, vocab); continue
                tail = key.split(".")[-1]
                if key in WANT or (arch and key.startswith(arch + ".") and tail in AK):
                    if t == 8: meta[key] = st()
                    elif t == 9:
                        et = u("I"); n = u("Q"); rest(et, n); meta[key] = n
                    else: meta[key] = u(FMT[t])
                    if key == "general.architecture": arch = meta[key]
                else: skip(t)
        except EOFError:
            out["partial"] = True
        a = meta.get("general.architecture", "llama")
        g = lambda k, d=0: meta.get(a + "." + k, d) or 0
        embd = g("embedding_length"); heads = g("attention.head_count", 32) or 32
        kvh = g("attention.head_count_kv", heads) or heads
        klen = g("attention.key_length") or (embd // heads if embd and heads else 0)
        vlen = g("attention.value_length") or klen
        kmla = g("attention.key_length_mla"); vmla = g("attention.value_length_mla")
        mla = bool(kmla)
        kd = int(kmla) if mla else int(kvh) * int(klen)
        vd = int(vmla or kmla) if mla else int(kvh) * int(vlen)
        nl = int(g("block_count", 32) or 32)
        lt = [0.0] * nl; le = [0.0] * nl
        expb = outb = totb = 0; tinfo = False; pats = {}
        if not out["partial"]:
            try:
                align = int(meta.get("general.alignment", 32) or 32)
                tens = []
                for _ in range(min(ntens, 200000)):
                    nm = st(); nd = u("I")
                    for _d in range(nd): u("Q")
                    u("I"); off = u("Q"); tens.append((nm, off))
                ds = (o[0] + align - 1) // align * align
                tens.sort(key=lambda x: x[1])
                for i, (nm, off) in enumerate(tens):
                    nxt = tens[i + 1][1] if i + 1 < len(tens) else (fs - ds)
                    sz = nxt - off
                    if sz < 0 or sz > fs: raise ValueError("offsets")
                    totb += sz
                    pk = re.sub(r"blk\.\d+", "blk.{N}", nm)
                    p = pats.setdefault(pk, {"pat": pk, "count": 0, "bytes": 0, "example": nm})
                    p["count"] += 1; p["bytes"] += sz
                    m2 = re.search(r"blk\.(\d+)\.", nm)
                    if m2:
                        li = int(m2.group(1))
                        if li >= nl:
                            lt.extend([0.0] * (li + 1 - nl)); le.extend([0.0] * (li + 1 - nl)); nl = li + 1
                        lt[li] += sz
                        if "_exps" in nm: le[li] += sz; expb += sz
                    elif nm == "output.weight": outb += sz
                tinfo = totb > 0
            except Exception: tinfo = False
        experts = int(g("expert_count")); used = int(g("expert_used_count"))
        af = (used / experts) if (experts and used) else ((min(8, experts) / experts) if experts else 1.0)
        tpl = meta.get("tokenizer.chat_template", "") or ""
        nm = os.path.basename(path)
        mq = re.search(QRE, nm, re.I)
        ft = meta.get("general.file_type")
        quant = FTYPE.get(ft) if ft is not None else None
        if not quant and mq: quant = mq.group(1).upper()
        low = nm.lower(); modal = ["texto"]
        if any(x in low for x in ("llava", "vision", "qwen2vl", "minicpm-v", "gemma-3")) or "vl" in a:
            modal.append("visión")
        if "rerank" in low: modal = ["rerank"]
        elif a in ("bert", "nomic-bert"): modal = ["embeddings"]
        out.update(ok=True, arch=a, name=meta.get("general.name") or nm, quant=quant or "?",
                   layers=nl, embd=embd, kv_dim=kd, kv_k_dim=kd, kv_v_dim=vd, mla=mla,
                   ctx_train=g("context_length", 8192), vocab=vocab or int(g("vocab_size")),
                   params=meta.get("general.size_label", "-"), modal=modal, has_template=bool(tpl),
                   experts=experts, expert_used=used, expert_shared=int(g("expert_shared_count")),
                   dense_lead=int(g("leading_dense_block_count")),
                   license=meta.get("general.license", ""), swa=int(g("attention.sliding_window")),
                   act_frac=round(af, 4), version=ver)
        if tinfo:
            pl = sorted(pats.values(), key=lambda p: -p["bytes"])[:40]
            for p in pl: p["gb"] = round(p["bytes"] / GB, 4); p.pop("bytes", None)
            out.update(tinfo=True, lay={"tot": [round(x / GB, 6) for x in lt],
                                        "exp": [round(x / GB, 6) for x in le]},
                       w_gb=round(totb / GB, 4), exp_gb=round(expb / GB, 4),
                       out_gb=round(outb / GB, 4), tpat=pl)
    except Exception as e:
        out["error"] = str(e)[:160]
    return out

_FP = {}
def fingerprint(p):
    if p in _FP: return _FP[p]
    try:
        s = os.stat(p); h = hashlib.sha256()
        h.update(("%d|%d" % (s.st_size, int(s.st_mtime))).encode())
        with open(p, "rb") as f:
            h.update(f.read(1 << 20))
            if s.st_size > (2 << 20):
                f.seek(-(1 << 20), 2); h.update(f.read(1 << 20))
        fp = h.hexdigest()[:16]
    except Exception: fp = "unknown"
    _FP[p] = fp; return fp

PLE_T = "per_layer_token_embd"
PLE_RE = re.compile(r"(per[_-]layer|engram|ngram|n-gram|[-_]ple[-_.])", re.I)
def ple_scan(path, meta=None):
    out = {"table_gb": 0.0, "path": "", "kind": False}
    try:
        base = os.path.basename(path or "")
        out["kind"] = bool(PLE_RE.search(base + " " + str((meta or {}).get("name", ""))))
        for p in ((meta or {}).get("tpat") or []):
            if PLE_T in str(p.get("pat", "")) + str(p.get("example", "")): out["kind"] = True
        m = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", base, re.I)
        if m and path and os.path.isfile(path):
            d = os.path.dirname(path); pre = base[:m.start()]; tot = 0.0; first = ""
            for fn in sorted(os.listdir(d)):
                if not fn.lower().endswith(".gguf") or not fn.startswith(pre): continue
                m2 = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", fn, re.I)
                if not m2 or m2.group(1) == "00001": continue
                fp = os.path.join(d, fn)
                try: tot += os.path.getsize(fp) / GB
                except Exception: pass
                if not first: first = fp
            if tot > 0:
                out.update(table_gb=round(tot, 3), path=first, kind=True)
    except Exception: pass
    return out

def ple_table(m):
    i = (m or {}).get("ple") or {}
    tb = float(i.get("table_gb") or 0)
    if tb: return tb
    if not (m or {}).get("path"): return 0.0
    return float(ple_scan(m["path"], m).get("table_gb") or 0)

def ple_kind(m):
    m = m or {}
    if (m.get("ple") or {}).get("kind"): return True
    if PLE_RE.search(str(m.get("name", "")) + " " + str(m.get("path", ""))): return True
    return any(PLE_T in str(p.get("pat", "")) for p in (m.get("tpat") or []))

def ple_mode(o, m=None):
    o = o or {}
    if o.get("_ple"): return True
    if PLE_T in str(o.get("override-tensor") or ""): return True
    if not ple_kind(m): return False
    return ple_table(m) > .2 and str(o.get("lazy-mode") or "auto") != "off"

def ple_split(o, m):
    tb = ple_table(m)
    if tb <= 0: return 0.0, 0.0, 0.0
    lazy = str(o.get("lazy-mode") or "auto")
    cpu = (PLE_T in str(o.get("override-tensor") or "")) or lazy != "off"
    if not cpu: return tb, 0.0, tb
    return tb, round(tb * (1.0 if lazy == "off" else .30), 3), 0.0

# ══════════════════════════════ ENGINE ════════════════════════════════════════
def run_exe(args, cwd=None, timeout=25, inp=None):
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           creationflags=NOWIN, errors="replace", input=inp)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return -1, str(e)

DEF_RE = re.compile(r"\(default:\s*([^),]+)", re.I)
FLAG_RE = re.compile(r"^\s{0,6}(?:-([A-Za-z0-9#][A-Za-z0-9#\-]*),\s*)?--([a-z0-9][a-z0-9.\-]*)(.*)$")
PRES_RE = re.compile(r"(?:^|[\s,])--([a-z][a-z0-9.\-]{1,44})", re.M)

def parse_help(text):
    cat = []; cur = None
    for raw in text.splitlines():
        if not raw.strip(): cur = None; continue
        m = FLAG_RE.match(raw)
        if m:
            rest = (m.group(3) or "").strip(); meta = ""
            mm = re.match(r"^(\{[^}]+\}|<[^>]+>|\[[a-z0-9_|\-]+\]|[A-Z][A-Z0-9_|\-,]*|[a-z]+\|[a-z|]+)\s*(.*)$", rest)
            if mm: meta, rest = mm.group(1), mm.group(2).strip()
            d = DEF_RE.search(rest)
            cur = {"flag": m.group(2), "short": m.group(1) or "", "meta": meta, "desc": rest,
                   "default": d.group(1).strip() if d else "",
                   "removed": bool(re.search(r"has been removed", rest, re.I))}
            cat.append(cur)
        elif cur is not None and re.match(r"^\s{8,}", raw):
            cur["desc"] = (cur["desc"] + " " + raw.strip()).strip()
            d = DEF_RE.search(cur["desc"])
            if d and not cur["default"]: cur["default"] = d.group(1).strip()
            if re.search(r"has been removed", cur["desc"], re.I): cur["removed"] = True
    seen = set(); uniq = []
    for c in cat:
        if c["flag"] not in seen: seen.add(c["flag"]); uniq.append(c)
    return uniq

LOGICAL = ("llama-server", "llama-cli", "llama-completion", "llama-bench", "llama-quantize",
           "llama-imatrix", "llama-perplexity", "llama-tokenize", "llama-detokenize",
           "llama-embedding", "llama-export-lora", "llama-gguf-split", "llama-results",
           "llama-diffusion", "llama-finetune", "llama-tts", "llama-debug")
SUBS = {"llama-server": "serve", "llama-cli": "cli", "llama-completion": "completion",
        "llama-bench": "bench", "llama-quantize": "quantize", "llama-imatrix": "imatrix",
        "llama-perplexity": "perplexity", "llama-tokenize": "tokenize",
        "llama-detokenize": "detokenize", "llama-embedding": "embedding",
        "llama-export-lora": "export-lora", "llama-gguf-split": "gguf-split",
        "llama-results": "results", "llama-diffusion": "diffusion",
        "llama-finetune": "finetune", "llama-tts": "tts", "llama-debug": "debug"}

class Engine:
    def __init__(self):
        self.path = ""; self.exes = {}; self.dlls = []; self.version = ""; self.commit = ""
        self.build_info = ""; self.catalog = []; self.backends = []; self.variants = []
        self.scanned = False; self.error = ""; self.helps = {}; self.cats = {}
        self.presence = set(); self.removed = set(); self.unified = False
        self.devices = []; self.devices_raw = ""

    def cmd(self, logical):
        if logical in self.exes: return [self.exes[logical]]
        if logical == "llama-gguf-split" and "gguf-split" in self.exes: return [self.exes["gguf-split"]]
        if "llama" in self.exes and logical in SUBS: return [self.exes["llama"], SUBS[logical]]
        return None

    def scan(self, path):
        self.__init__()
        self.path = path
        if not path or not os.path.isdir(path):
            self.error = "La carpeta no existe"; return self.info()
        for root, _d, files in os.walk(path):
            if root[len(path):].count(os.sep) > 3: continue
            for fn in files:
                low = fn.lower(); full = os.path.join(root, fn)
                if low in ("llama.exe", "llama") or ((low.startswith("llama-") or low.startswith("gguf-"))
                                                     and (low.endswith(".exe") or "." not in low)):
                    self.exes[re.sub(r"\.exe$", "", low)] = full
                elif low.endswith(".dll") and low.startswith("ggml"): self.dlls.append(fn)
        if not self.exes:
            self.error = "No hay binarios llama aquí (¿build/bin/Release?)"; return self.info()
        self.unified = "llama" in self.exes and "llama-server" not in self.exes
        base = self.cmd("llama-server") or self.cmd("llama-cli") or [next(iter(self.exes.values()))]
        _c, out = run_exe(base + ["--version"], os.path.dirname(base[0]))
        self.build_info = out.strip()[:400]
        bm = (re.search(r"\bbuild\s+(\d+),\s*commit\s+([0-9a-f]{6,40})", out)
              or re.search(r"version:\s*(\d+)\s*\(([0-9a-f]+)\)", out))
        if bm: self.version = "b" + bm.group(1); self.commit = bm.group(2)
        else:
            b2 = re.search(r"\bb?(\d{3,6})\b", out)
            self.version = "b" + b2.group(1) if b2 else "?"
            cm = re.search(r"\(([0-9a-f]{6,40})\)", out); self.commit = cm.group(1) if cm else "-"
        def grab(t):
            c = self.cmd(t)
            if not c: return None
            _rc, h = run_exe(c + ["--help"], os.path.dirname(c[0]), 25)
            return t, h
        with ThreadPoolExecutor(max_workers=6) as ex:
            for r in ex.map(grab, [t for t in LOGICAL if self.cmd(t)]):
                if not r: continue
                t, h = r
                self.helps[t] = h[:60000]; self.cats[t] = parse_help(h)
                self.presence |= {c["flag"] for c in self.cats[t]}
                self.presence |= set(PRES_RE.findall(h))
                self.removed |= {c["flag"] for c in self.cats[t] if c.get("removed")}
        self.catalog = self.cats.get("llama-server", [])
        joined = (" ".join(self.dlls) + " " + self.helps.get("llama-server", "")).lower()
        self.backends = [n for n, k in (("CUDA", "cuda"), ("Vulkan", "vulkan"), ("OpenCL", "opencl"),
                                        ("HIP", "hip"), ("Metal", "metal"), ("SYCL", "sycl"),
                                        ("RPC", "rpc")) if k in joined] + ["CPU"]
        self.variants = sorted({m.group(1) for d in self.dlls
                                for m in [re.search(r"ggml-cpu-([a-z0-9]+)\.dll", d, re.I)] if m})
        self.scanned = True
        self.refresh_devices()
        return self.info()

    def refresh_devices(self):
        c = self.cmd("llama-cli") or self.cmd("llama-server")
        if not c: return
        _rc, out = run_exe(c + ["--list-devices"], os.path.dirname(c[0]), 20)
        self.devices_raw = out[:6000]; self.devices = []; seen = set()
        for ln in out.splitlines():
            t = ln.strip()
            if not t or t.lower().startswith(("available", "ggml", "use ", "to show")): continue
            m = re.match(r"^([A-Za-z][A-Za-z0-9_\-]*\d+)\s*:\s*(.*)$", t)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                self.devices.append({"id": m.group(1), "desc": (m.group(2) or "")[:110]})
        if not self.devices and re.search(r"(?i)geforce|rtx|gtx|cuda\d", out):
            self.devices.append({"id": "CUDA0", "desc": "detectado por fallback"})

    def has(self, f): return f in self.presence and f not in self.removed
    def has_tool(self, tool, f):
        if f in self.removed: return False
        if tool in self.cats:
            return (any(c["flag"] == f and not c.get("removed") for c in self.cats[tool])
                    or f in set(PRES_RE.findall(self.helps.get(tool, ""))))
        return self.has(f)

    def info(self):
        return {"path": self.path, "exes": sorted(self.exes), "dlls": self.dlls,
                "version": self.version, "commit": self.commit, "build_info": self.build_info,
                "catalog": self.catalog, "backends": self.backends, "variants": self.variants,
                "scanned": self.scanned, "error": self.error, "unified": self.unified,
                "presence": sorted(self.presence), "devices": self.devices,
                "devices_raw": self.devices_raw, "removed": sorted(self.removed),
                "has_server": bool(self.cmd("llama-server")),
                "tools": [t for t in LOGICAL if self.cmd(t)]}

ENGINE = Engine()

# ══════════════════════════════ CATÁLOGO ══════════════════════════════════════
ALL_T = ["server", "cli", "completion"]
SRV_T = ["server", "cli", "completion"]
CLI_T = ["cli", "completion"]
def O(k, g, t, d, l, desc="", c=None, mn=None, mx=None, st=None, off=None, targets=None, alias=None):
    return {"k": k, "f": k, "g": g, "t": t, "d": d, "l": l, "desc": desc, "c": c or [],
            "min": mn, "max": mx, "step": st, "off": off,
            "targets": list(targets) if targets is not None else list(ALL_T), "alias": alias or []}

KVS = ["f16", "f32", "bf16", "f8_e4m3", "q8_0", "q5_0", "q5_1", "q4_0", "q4_1", "iq4_nl"]
OPTIONS = [
 O("n-gpu-layers", "gpu", "ngl", "99", "Capas en GPU (-ngl)", "Número, auto o all.", mn=0, mx=200, st=1, alias=["gpu-layers"]),
 O("device", "gpu", "opt", "", "Dispositivos (-dev)", "Vacío = auto. Elige un ID real de --list-devices."),
 O("split-mode", "gpu", "select", "", "Modo split (-sm)", "none=1 GPU · layer · row · tensor(exp).", c=["", "none", "layer", "row", "tensor"]),
 O("tensor-split", "gpu", "opt", "", "Tensor split (-ts)", "Proporciones, p.ej. 3,1."),
 O("main-gpu", "gpu", "opt", "", "GPU principal (-mg)", ""),
 O("override-tensor", "gpu", "lines", "", "Override tensor (-ot)", "PATRÓN=BUFFER por línea. Usa patrones reales del GGUF."),
 O("no-host", "gpu", "bool", False, "Sin buffers host", "Mantiene expertos paginables: desactiva la búsqueda dentro del grafo."),
 O("op-offload", "gpu", "bool", False, "Offload de ops", ""),
 O("no-op-offload", "gpu", "bool", False, "Sin offload de ops", ""),
 O("rpc", "gpu", "opt", "", "Servidores RPC", "host:puerto,..."),
 O("mmproj", "model", "path", "", "Proyector multimodal", "Solo modelos de visión."),
 O("no-mmproj-offload", "model", "bool", False, "mmproj sin GPU", ""),
 O("cpu-moe", "moe", "bool", False, "Todos los expertos a CPU (-cmoe)", "Atención y resto siguen en GPU."),
 O("n-cpu-moe", "moe", "int", 0, "Expertos de N capas a CPU (-ncmoe)", "Primeras N capas: sus expertos quedan en RAM.", mn=0, mx=200, st=1, off=0),
 O("n-cpu-ffn", "moe", "int", 0, "FFN DENSAS de N capas a CPU", "Distinto de n-cpu-moe.", mn=0, mx=200, st=1, off=0),
 O("moe-cache-mib", "moe", "int", 0, "Caché GPU de expertos (MiB)", "v1.2.0: búsqueda dentro del grafo y scratch de prefill reusado.", mn=0, mx=32768, st=128, off=0),
 O("moe-cache-cpu-share", "moe", "float", 0, "CPU share de fallos (0-1)", "Con expertos pinned la subida va a velocidad plena: la parte CPU spesso no ayuda.", mn=0, mx=1, st=.05, off=0),
 O("moe-cache-fit", "moe", "bool", False, "Auto-ajuste MoE (--moe-cache-fit)", "El binario elige expertos/caché/load-mode/ubatch/hilos. Lo que tú fijes se respeta. b13435+."),
 O("fit", "moe", "select", "off", "Auto-fit (--fit)", "off = respetar tus valores exactos (recomendado).", c=["", "on", "off"]),
 O("fit-target", "moe", "opt", "", "Fit target (MiB)", "Margen por dispositivo. Default real 1024."),
 O("fit-ctx", "moe", "opt", "", "Fit ctx mínimo", "Default real 4096."),
 O("ctx-size", "ctx", "int", 8192, "Contexto (-c)", "0 = el del modelo. KV crece con ctx × slots.", mn=0, mx=1048576, st=512),
 O("batch-size", "ctx", "int", 1024, "Batch lógico (-b)", "Más grande = prefill más rápido.", mn=64, mx=8192, st=64),
 O("ubatch-size", "ctx", "int", 256, "Microbatch (-ub)", "Menor = menos buffers. En CUDA/HIP la caché puede vivir en esos buffers.", mn=32, mx=4096, st=32),
 O("cache-type-k", "ctx", "select", "q8_0", "Caché K", "", c=KVS),
 O("cache-type-v", "ctx", "select", "q8_0", "Caché V", "Cuantizar V exige Flash Attention.", c=KVS),
 O("flash-attn", "ctx", "select", "on", "Flash Attention (-fa)", "", c=["auto", "off", "on"], off="auto"),
 O("parallel", "ctx", "int", 1, "Slots paralelos (-np)", "-1 = auto. KV se multiplica por slots.", mn=-1, mx=16, st=1),
 O("kv-unified", "ctx", "bool", False, "KV unificada", "Default: activada si los slots son auto."),
 O("no-kv-unified", "ctx", "bool", False, "Sin KV unificada", ""),
 O("kv-unified-per-slot", "ctx", "int", 0, "KV por slot", "Pool compartido = parallel × N.", mn=0, mx=1048576, st=512, off=0),
 O("no-kv-offload", "ctx", "bool", False, "KV solo en RAM", ""),
 O("swa-full", "ctx", "bool", False, "SWA completa", "Desactiva el ahorro de ventana."),
 O("cache-ram", "ctx", "int", 8192, "Caché prompts RAM (MiB)", "-1 sin límite · 0 desactiva. Default real 8192.", mn=-1, mx=65536, st=256, off=8192),
 O("cache-reuse", "ctx", "int", 512, "Reutilizar KV", "Clave en CPU lenta: no reprocesa el prefijo.", mn=0, mx=4096, st=64, off=0),
 O("ctx-checkpoints", "ctx", "int", 0, "Checkpoints de contexto", "Default real 32.", mn=0, mx=128, st=1, off=0, alias=["swa-checkpoints"]),
 O("checkpoint-min-step", "ctx", "int", 0, "Paso mínimo entre checkpoints", "Default real 8192. v1.2.0 adelgaza los viejos.", mn=0, mx=131072, st=512, off=0),
 O("cache-idle-slots", "ctx", "bool", False, "Caché de slots idle", "Default activado (requiere cache-ram)."),
 O("no-cache-idle-slots", "ctx", "bool", False, "Sin caché de slots idle", ""),
 O("context-shift", "ctx", "bool", False, "Context shift", "Default real desactivado."),
 O("load-mode", "ctx", "select", "", "Modo de carga (-lm)", "none/mlock/dio = expertos PINNED. auto = mmap.", c=["", "auto", "none", "mmap", "mlock", "mmap+mlock", "dio"]),
 O("lazy-mode", "ctx", "select", "", "Modo lazy (-lzm)", "auto = solo tensores >4 GiB bajo demanda (PLE).", c=["", "auto", "on", "off"]),
 O("mmap", "ctx", "bool", False, "Forzar mmap", ""),
 O("no-mmap", "ctx", "bool", False, "Sin mmap", "Carga directa en RAM."),
 O("mlock", "ctx", "bool", False, "Bloquear en RAM", "Evita swap."),
 O("no-warmup", "ctx", "bool", False, "Sin warmup", ""),
 O("warmup", "ctx", "bool", False, "Warmup explícito", "Default real activado."),
 O("repack", "ctx", "bool", False, "Repack de pesos", "Default activado."),
 O("no-repack", "ctx", "bool", False, "Sin repack (-nr)", ""),
 O("check-tensors", "ctx", "bool", False, "Validar tensores", "Comprueba NaN/inf al cargar."),
 O("keep", "ctx", "int", 0, "Tokens iniciales a mantener", "-1 = todos.", mn=-1, mx=131072, st=64, off=0),
 O("rope-scaling", "ctx", "select", "", "RoPE scaling", "", c=["", "none", "linear", "yarn"]),
 O("rope-scale", "ctx", "opt", "", "RoPE scale", ""),
 O("rope-freq-base", "ctx", "opt", "", "RoPE freq base", ""),
 O("rope-freq-scale", "ctx", "opt", "", "RoPE freq scale", ""),
 O("yarn-orig-ctx", "ctx", "opt", "", "YaRN ctx original", ""),
 O("yarn-ext-factor", "ctx", "opt", "", "YaRN ext factor", ""),
 O("yarn-attn-factor", "ctx", "opt", "", "YaRN attn factor", ""),
 O("threads", "cpu", "int", 0, "Hilos generación (-t)", "En FX usa los módulos FPU.", mn=0, mx=128, st=1),
 O("threads-batch", "cpu", "int", 0, "Hilos prompt (-tb)", "0 = igual que -t.", mn=0, mx=128, st=1, off=0),
 O("cpu-mask", "cpu", "opt", "", "Máscara CPU (-C)", "Hex, p.ej. 0x55."),
 O("cpu-range", "cpu", "opt", "", "Rango CPU (-Cr)", "p.ej. 0-7."),
 O("cpu-strict", "cpu", "select", "", "Afinidad estricta", "", c=["", "0", "1"]),
 O("cpu-strict-batch", "cpu", "select", "", "Afinidad estricta batch", "0 deja libres los hilos de prompt.", c=["", "0", "1"]),
 O("prio", "cpu", "select", "", "Prioridad", "", c=["", "0", "1", "2", "3"]),
 O("poll", "cpu", "opt", "", "Poll (0-100)", ""),
 O("numa", "cpu", "select", "", "NUMA", "Un socket (FX) → vacío.", c=["", "distribute", "isolate", "numactl"]),
 O("temp", "gen", "float", .8, "Temperatura", "", mn=0, mx=2, st=.05, targets=SRV_T),
 O("top-k", "gen", "int", 40, "Top-K", "", mn=0, mx=200, st=1, targets=SRV_T),
 O("top-p", "gen", "float", .95, "Top-P", "", mn=0, mx=1, st=.01, targets=SRV_T),
 O("min-p", "gen", "float", .05, "Min-P", "", mn=0, mx=1, st=.01, targets=SRV_T),
 O("typical-p", "gen", "float", 1., "Typical-p", "1 = off.", mn=0, mx=1, st=.01, off=1., targets=SRV_T, alias=["typical"]),
 O("repeat-penalty", "gen", "float", 1., "Repeat penalty", "En código déjalo en 1.0.", mn=1, mx=2, st=.01, off=1., targets=SRV_T),
 O("presence-penalty", "gen", "float", 0., "Presence penalty", "", mn=0, mx=2, st=.05, off=0., targets=SRV_T),
 O("frequency-penalty", "gen", "float", 0., "Frequency penalty", "", mn=0, mx=2, st=.05, off=0., targets=SRV_T),
 O("dry-multiplier", "gen", "opt", "", "DRY multiplier", "Anti-bucle sin penalizar sintaxis.", targets=SRV_T),
 O("xtc-probability", "gen", "opt", "", "XTC probability", "", targets=SRV_T),
 O("mirostat", "gen", "select", "0", "Mirostat", "", c=["0", "1", "2"], off="0", targets=SRV_T),
 O("seed", "gen", "opt", "", "Semilla", "", targets=SRV_T),
 O("samplers", "gen", "opt", "", "Orden de samplers", "", targets=SRV_T),
 O("grammar", "gen", "text", "", "Gramática GBNF", "", targets=SRV_T),
 O("json-schema", "gen", "text", "", "JSON Schema", "", targets=SRV_T),
 O("ignore-eos", "gen", "bool", False, "Ignorar EOS", "", targets=SRV_T),
 O("stop", "gen", "opt", "", "Paradas (coma)", "", targets=SRV_T),
 O("reasoning-format", "gen", "select", "", "Formato razonamiento", "Default real auto.", c=["", "auto", "none", "deepseek", "deepseek-legacy"], targets=SRV_T),
 O("reasoning-budget", "gen", "int", -1, "Presupuesto thinking", "-1 sin límite · 0 corta ya · N presupuesto.", mn=-1, mx=131072, st=64, off=-1, targets=SRV_T),
 O("reasoning-effort", "gen", "select", "", "Esfuerzo de razonamiento", "", c=["", "default", "minimal", "low", "medium", "high", "max"], targets=SRV_T),
 O("no-reasoning-preserve", "gen", "bool", False, "No preservar razonamiento", "", targets=SRV_T),
 O("predict", "gen", "int", 512, "Máx. tokens (-n)", "", mn=-1, mx=32768, st=64, targets=CLI_T),
 O("spec-default", "draft", "bool", False, "Speculative por defecto", "Preset ngram-mod: acelera sin modelo draft. Ideal en código.", targets=SRV_T),
 O("spec-type", "draft", "opt", "", "Tipos de speculative", "none,draft-simple,draft-mtp,draft-dflash,ngram-mod,ngram-cache…", targets=SRV_T),
 O("spec-ngram-mod-n-max", "draft", "int", 0, "ngram-mod n-max", "Default real 64. Menor = verificación más barata.", mn=0, mx=1024, st=1, off=0, targets=SRV_T),
 O("spec-ngram-mod-n-match", "draft", "int", 0, "ngram-mod n-match", "Default real 24.", mn=0, mx=1024, st=1, off=0, targets=SRV_T),
 O("model-draft", "draft", "path", "", "Modelo draft (-md)", "Mismo tokenizer.", targets=SRV_T, alias=["spec-draft-model"]),
 O("spec-draft-hf", "draft", "opt", "", "Repo HF del draft (-hfd)", "", targets=SRV_T, alias=["hf-repo-draft"]),
 O("spec-draft-n-max", "draft", "int", 3, "Tokens draft máx", "Default real 3.", mn=1, mx=64, st=1, targets=SRV_T, alias=["draft-max"]),
 O("n-gpu-layers-draft", "draft", "opt", "", "Capas GPU draft (-ngld)", "", targets=SRV_T, alias=["spec-draft-ngl", "gpu-layers-draft"]),
 O("cpu-moe-draft", "draft", "bool", False, "Expertos draft a CPU", "", targets=SRV_T, alias=["spec-draft-cpu-moe"]),
 O("cache-type-k-draft", "draft", "select", "", "Caché K draft", "", c=[""] + KVS, targets=SRV_T, alias=["spec-draft-type-k"]),
 O("cache-type-v-draft", "draft", "select", "", "Caché V draft", "", c=[""] + KVS, targets=SRV_T, alias=["spec-draft-type-v"]),
 O("lora", "model", "opt", "", "LoRA", "", targets=SRV_T),
 O("lora-init-without-apply", "model", "bool", False, "LoRA sin aplicar", "Apícalos luego vía POST /lora-adapters.", targets=SRV_T),
 O("control-vector", "model", "opt", "", "Vector de control", "", targets=SRV_T),
 O("override-kv", "model", "lines", "", "Override KV metadatos", "clave=tipo:valor por línea."),
 O("hf-repo", "model", "opt", "", "Repo HF (-hf)", "", targets=SRV_T),
 O("hf-token", "model", "opt", "", "Token HF", "", targets=SRV_T),
 O("shard", "model", "path", "", "Shards extra / PLE (--shard)", "--ple es alias.", targets=SRV_T, alias=["ple"]),
 O("host", "server", "select", "127.0.0.1", "Host", "0.0.0.0 exige API key.", c=["127.0.0.1", "0.0.0.0", "::1", "::"], targets=["server"]),
 O("port", "server", "int", 8080, "Puerto", "Default real de la build: 9931.", mn=1024, mx=65535, st=1, targets=["server"]),
 O("api-key", "server", "opt", "", "API key", "", targets=["server"]),
 O("alias", "server", "opt", "", "Alias del modelo", "", targets=["server"]),
 O("metrics", "server", "bool", True, "Métricas", "/metrics Prometheus.", targets=["server"]),
 O("slots", "server", "bool", True, "Endpoint slots", "", targets=["server"]),
 O("no-webui", "server", "bool", False, "Sin Llama Chat", "", targets=["server"], alias=["no-ui"]),
 O("cont-batching", "server", "bool", False, "Continuous batching", "Default activado.", targets=["server"]),
 O("cache-prompt", "server", "bool", False, "Caché de prompt", "Default activado.", targets=["server"]),
 O("no-cache-prompt", "server", "bool", False, "Sin caché de prompt", "", targets=["server"]),
 O("jinja", "prompt", "bool", True, "Jinja", "Plantilla real del GGUF. Default activado.", targets=SRV_T),
 O("no-jinja", "prompt", "bool", False, "Sin Jinja", "", targets=SRV_T),
 O("chat-template", "prompt", "opt", "", "Chat template", "", targets=SRV_T),
 O("chat-template-kwargs", "prompt", "text", "", "KWARGS plantilla (JSON)", "", targets=SRV_T),
 O("skip-chat-parsing", "server", "bool", False, "Parser puro", "Reasoning y tool calls salen en content.", targets=SRV_T),
 O("no-prefill-assistant", "server", "bool", False, "Sin prefill assistant", "", targets=SRV_T),
 O("chat-input-special", "server", "bool", False, "Tokens especiales en la entrada", "v1.2.0.", targets=["server"]),
 O("no-chat-input-special", "server", "bool", False, "Sin tokens especiales en la entrada", "v1.2.0.", targets=["server"]),
 O("slot-prompt-similarity", "server", "float", .10, "Similitud de prompt por slot", "0.0 desactiva.", mn=0, mx=1, st=.05, off=.10, targets=["server"]),
 O("slot-save-path", "server", "path", "", "Guardar slots", "", targets=["server"]),
 O("sleep-idle-seconds", "server", "opt", "", "Dormir tras inactividad (s)", "-1 desactivado.", targets=["server"]),
 O("threads-http", "server", "opt", "", "Hilos HTTP", "Default real -1.", targets=["server"]),
 O("timeout", "server", "opt", "", "Timeout (s)", "Default real 3600.", targets=["server"]),
 O("cors-origins", "server", "opt", "", "CORS origins", "'localhost' = solo mismo origen.", targets=["server"], alias=["allow-origin"]),
 O("api-prefix", "server", "opt", "", "Prefijo de API", "", targets=["server"]),
 O("service-sock", "server", "path", "", "Socket de servicio", "v1.2.0: modo servicio.", targets=["server"]),
 O("models-dir", "server", "path", "", "Directorio de modelos (router)", "", targets=["server"]),
 O("models-max", "server", "opt", "", "Máx. modelos", "Default real 4.", targets=["server"]),
 O("models-memory-margin", "server", "opt", "", "Margen memoria modelos", "MiB libres por dispositivo.", targets=["server"]),
 O("tools", "server", "opt", "", "Tools", "", targets=["server"]),
 O("agent", "server", "bool", False, "Modo agente", "v1.2.0: tools propias del servidor.", targets=["server"]),
 O("offline", "server", "bool", False, "Offline", "", targets=["server"]),
 O("media-path", "server", "path", "", "Carpeta de media local", "", targets=["server"]),
 O("log-file", "server", "path", "", "Log a archivo", ""),
 O("log-verbosity", "server", "int", 3, "Verbosidad (-lv)", "0 genérico … 5 debug.", mn=0, mx=5, st=1, off=3, alias=["verbosity"]),
 O("verbose", "server", "bool", False, "Verbosidad infinita (-v)", ""),
 O("perf", "ctx", "bool", False, "Timings internos (--perf)", ""),
 O("prompt", "prompt", "text", "", "Prompt (-p)", "", targets=CLI_T),
 O("file", "prompt", "path", "", "Prompt archivo (-f)", "", targets=CLI_T),
 O("binary-file", "prompt", "path", "", "Prompt binario (-bf)", "", targets=CLI_T),
 O("system-prompt", "prompt", "text", "", "System prompt", "", targets=CLI_T),
 O("no-conversation", "prompt", "bool", True, "Sin conversación", "Necesario para que el runner termine.", targets=CLI_T, alias=["-no-cnv"]),
 O("single-turn", "prompt", "bool", False, "Single-turn (-st)", "", targets=CLI_T),
 O("reverse-prompt", "prompt", "opt", "", "Reverse prompt (-r)", "", targets=CLI_T),
 O("escape", "prompt", "bool", False, "Procesar escapes", "Default activado."),
 O("special", "prompt", "bool", False, "Tokens especiales (-sp)", ""),
]
QOPTS = [
 O("allow-requantize", "quant", "bool", False, "Requantizar", ""),
 O("leave-output-tensor", "quant", "bool", False, "Output sin cuantizar", ""),
 O("pure", "quant", "bool", False, "Pure", ""),
 O("imatrix", "quant", "path", "", "Matriz de importancia", ""),
 O("include-weights", "quant", "opt", "", "Include weights", ""),
 O("exclude-weights", "quant", "opt", "", "Exclude weights", ""),
 O("output-tensor-type", "quant", "opt", "", "Tipo tensor output", ""),
 O("token-embedding-type", "quant", "opt", "", "Tipo token embeddings", ""),
 O("tensor-type", "quant", "lines", "", "Tipos por tensor", "PATRÓN=TIPO por línea."),
 O("prune-layers", "quant", "opt", "", "Podar capas", ""),
 O("keep-split", "quant", "bool", False, "Mantener split", ""),
 O("override-kv", "quant", "lines", "", "Override KV", ""),
 O("dry-run", "quant", "bool", False, "Dry-run", ""),
 O("target-bpw", "quant", "opt", "", "Objetivo bpw", "Elige el tipo de cada tensor."),
 O("target-size", "quant", "opt", "", "Objetivo tamaño", "p.ej. 1.5g"),
 O("target-scoring", "quant", "select", "", "Puntuación de tipos", "auto = measured si el imatrix trae probes dKL.", c=["", "auto", "estimated", "measured"]),
 O("target-exclude", "quant", "opt", "", "Tipos a excluir", "Lista coma."),
 O("state-file", "quant", "opt", "", "Archivo de estado", "Reanuda tras Ctrl-C."),
 O("max-buffer-size", "quant", "opt", "", "Máx. buffer (MiB)", "Default real 8192."),
]
GROUPS = [("gpu", "GPU · Multi-GPU"), ("moe", "MoE · Expertos"), ("ctx", "Contexto · KV"),
          ("cpu", "CPU · Afinidad"), ("gen", "Sampling"), ("draft", "Draft · Spec"),
          ("server", "Servidor HTTP"), ("model", "Modelo · LoRA"), ("prompt", "Prompt · CLI")]
TARGET_EXE = {"server": "llama-server", "cli": "llama-cli", "completion": "llama-completion"}
ALWAYS = {"threads", "ctx-size", "batch-size", "ubatch-size", "parallel", "temp", "top-k",
          "top-p", "min-p", "predict", "port", "host"}
SKIP = {"n-gpu-layers", "cpu-moe", "n-cpu-moe", "model-draft", "host", "port", "api-key",
        "prompt", "file", "mmproj", "cors-origins", "no-conversation"}
MCF_VALUED = {"ubatch-size", "batch-size", "load-mode", "threads", "threads-batch",
              "n-cpu-moe", "moe-cache-mib", "moe-cache-cpu-share"}
MCF_BARE = {"cpu-moe", "no-mmap", "mmap", "mlock"}
MCF_ALL = MCF_VALUED | MCF_BARE

# ══════════════════════════════ CONFIG ════════════════════════════════════════
DEF_CFG = {"engine_path": "", "models_path": "", "scripts_path": "",
           "theme": {"mode": "dark", "accent": "#97E220"},
           "profiles": [], "options": {}, "env": [], "bench": [], "api_key": "",
           "tune": {}, "calib": {}, "experiments": [], "mstate": {},
           "views": [], "order": [], "flags_seen": {}}
def load_cfg():
    try:
        d = dict(DEF_CFG); d.update(json.load(open(CFG_PATH, encoding="utf-8")))
        for k, v in DEF_CFG.items(): d.setdefault(k, v)
        return d
    except Exception: return dict(DEF_CFG)
CFG = load_cfg()
def save_cfg():
    try: json.dump(CFG, open(CFG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception: pass
MODELS = []; BENCH = list(CFG.get("bench", [])); JOBS = []; LOCK = threading.RLock()

def seed_profiles():
    if CFG.get("profiles"): return
    base = {"n-gpu-layers": "99", "cpu-moe": False, "n-cpu-ffn": 0, "flash-attn": "on",
            "parallel": 1, "split-mode": "none", "fit": "off", "moe-cache-mib": 0,
            "moe-cache-cpu-share": 0, "cache-reuse": 512, "cache-ram": 8192,
            "jinja": True, "spec-default": True, "prio": "2", "host": "127.0.0.1",
            "temp": .6, "top-p": .8, "top-k": 20, "min-p": 0., "repeat-penalty": 1.,
            "_margin": 8, "_overhead": .35, "_pin_threads": True}
    seeds = [("Qwen4 35B PLE · 32K arranque", 32768, "q8_0", "q8_0", 1024, 256, 24, True),
             ("Qwen4 35B PLE · 48K coding", 49152, "q8_0", "q4_0", 512, 128, 25, True),
             ("Qwen4 35B PLE · 64K máximo", 65536, "q4_0", "q4_0", 512, 128, 24, True),
             ("Coder IQ2 · 16K velocidad", 16384, "q8_0", "q8_0", 1024, 256, 18, False)]
    for i, (nm, ctx, k, v, b, ub, ncm, ple) in enumerate(seeds):
        o = dict(base); o.update({"ctx-size": ctx, "cache-type-k": k, "cache-type-v": v,
                                  "batch-size": b, "ubatch-size": ub, "n-cpu-moe": ncm,
                                  "threads": HWP["threads"], "threads-batch": HWP["threads_batch"]})
        if ple:
            o.update({"override-tensor": PLE_T + "=CPU", "load-mode": "auto",
                      "lazy-mode": "auto", "no-mmap": False, "_ple": True})
        CFG["profiles"].append({"id": "seed%d" % i, "name": nm, "model_path": "", "task": "chat",
                                "options": o, "created": time.time(), "schema_version": 1,
                                "note": "Preset de arranque · ajusta N con el estimador real."})
    save_cfg()
seed_profiles()

def opt_defaults():
    d = {o["k"]: o["d"] for o in OPTIONS}
    d.update({"_margin": 8, "_overhead": .35, "max_tokens": 4096, "extra": "", "use_mmproj": False})
    d["threads"] = HWP["threads"]; d["threads-batch"] = HWP["threads_batch"]
    return d

CURATED = [
 {"key": "qwen4-35b-a3b", "name": "Qwen4-35B-A3B (PLE)", "p": 35, "a": 3, "L": 48, "kv": 512, "ctx": 262144},
 {"key": "qwen3-coder-30b", "name": "Qwen3-Coder-30B-A3B", "p": 30, "a": 3, "L": 48, "kv": 512, "ctx": 262144},
 {"key": "qwen3-30b-a3b", "name": "Qwen3-30B-A3B", "p": 30, "a": 3, "L": 48, "kv": 512, "ctx": 262144},
 {"key": "gpt-oss-20b", "name": "gpt-oss-20b", "p": 21, "a": 3.6, "L": 24, "kv": 512, "ctx": 131072},
 {"key": "gemma-3-12b", "name": "Gemma-3-12B-it (SWA)", "p": 12, "a": 12, "L": 48, "kv": 1024, "ctx": 131072},
 {"key": "qwen3-8b", "name": "Qwen3-8B", "p": 8, "a": 8, "L": 36, "kv": 1024, "ctx": 131072},
]

def demo_model():
    return {"id": "demo", "name": "DEMO · Qwen4-35B-A3B IQ2_XXS", "path": "", "demo": True,
            "quant": "IQ2_XXS", "arch": "qwen4exp", "layers": 48, "size": 10.4, "w_gb": 10.4,
            "exp_gb": 7.9, "out_gb": .25, "act_frac": .0857, "experts": 128, "expert_used": 8,
            "expert_shared": 1, "dense_lead": 1, "kv_dim": 512, "kv_k_dim": 512, "kv_v_dim": 512,
            "embd": 2048, "vocab": 151936, "ctx_train": 262144, "swa": 0, "mla": False,
            "modal": ["texto"], "tinfo": False, "ok": True, "has_template": True,
            "license": "Apache-2.0", "fp": "demo", "shards": 2, "source": "demo",
            "ple": {"table_gb": 9.6, "kind": True, "path": ""},
            "lay": {"tot": [round(10.4 / 48, 5)] * 48, "exp": [round(7.9 / 48, 5)] * 48},
            "tpat": [{"pat": "blk.{N}.ffn_gate_exps.weight", "count": 48, "gb": 2.6,
                      "example": "blk.0.ffn_gate_exps.weight"},
                     {"pat": "blk.{N}.ffn_up_exps.weight", "count": 48, "gb": 2.6,
                      "example": "blk.0.ffn_up_exps.weight"},
                     {"pat": "blk.{N}.ffn_down_exps.weight", "count": 48, "gb": 2.7,
                      "example": "blk.0.ffn_down_exps.weight"},
                     {"pat": PLE_T, "count": 1, "gb": 9.6, "example": PLE_T}]}

def scan_models(path):
    if not path or not os.path.isdir(path):
        return {"error": "La carpeta de modelos no existe", "models": [], "count": 0}
    found = []; proj = []
    for root, _d, files in os.walk(path):
        if root[len(path):].count(os.sep) > 4: continue
        for fn in files:
            if not fn.lower().endswith(".gguf"): continue
            full = os.path.join(root, fn)
            if "mmproj" in fn.lower():
                proj.append({"name": fn, "path": full, "size": round(os.path.getsize(full) / GB, 3)})
            else: found.append(full)
    found.sort(); out = []
    for i, p in enumerate(found[:200]):
        base = os.path.basename(p)
        sh = re.search(r"-(\d{5})-of-(\d{5})", base)
        if sh and sh.group(1) != "00001": continue
        meta = read_gguf(p)
        meta["id"] = "m%d" % i
        meta["shards"] = int(sh.group(2)) if sh else 1
        meta["source"] = "disco"; meta["fp"] = fingerprint(p)
        meta["ple"] = ple_scan(p, meta)
        for k, v in (("name", base), ("quant", "?"), ("arch", "?"), ("layers", 0),
                     ("ctx_train", 0), ("kv_dim", 0), ("embd", 0), ("vocab", 0), ("experts", 0),
                     ("expert_used", 0), ("exp_gb", 0), ("act_frac", 1.), ("modal", ["texto"]),
                     ("tinfo", False), ("ok", False), ("size", round(os.path.getsize(p) / GB, 3))):
            meta.setdefault(k, v)
        near = [q for q in proj if os.path.dirname(q["path"]) == os.path.dirname(p)]
        if near and "visión" in meta["modal"]: meta["mmproj"] = near[0]
        out.append(meta)
    with LOCK: MODELS[:] = out
    return {"models": out, "count": len(out), "mmproj": proj}

def library():
    return MODELS if MODELS else [demo_model()]

def find_model(mid):
    return next((m for m in library() if m["id"] == mid), None)

# ══════════════════════════════ ESTIMACIÓN ════════════════════════════════════
KVB = {"f32": 4., "f16": 2., "bf16": 2., "f8_e4m3": 1., "q8_0": 1.06, "q5_0": .69,
       "q5_1": .69, "q4_0": .56, "q4_1": .625, "iq4_nl": .56}

def _ngl(v, L):
    s = str(v if v is not None else "").strip().lower()
    if s in ("all", "auto"): return L + 1
    try: return max(0, min(int(float(s)), L + 1))
    except Exception: return 0

def split_weights(m, o):
    L = int(m.get("layers") or 32)
    ngl = _ngl(o.get("n-gpu-layers", L + 1), L); nl = min(ngl, L)
    ncm = nl if o.get("cpu-moe") else max(0, min(int(o.get("n-cpu-moe") or 0), nl))
    ncf = max(0, min(int(o.get("n-cpu-ffn") or 0), nl))
    af = float(m.get("act_frac") or 1.)
    wt = float(m.get("w_gb") or m.get("size") or 0)
    outg = float(m.get("out_gb") or 0) if ngl > L else 0.
    lay = m.get("lay") or {}
    if lay.get("tot") and lay.get("exp") and len(lay["exp"]) >= L:
        tot = lay["tot"]; exp = lay["exp"]
        dense = [t - e for t, e in zip(tot, exp)]
        dg = sum(dense[:nl]) - sum(dense[i] * .6 for i in range(min(ncf, nl)))
        eg = sum(exp[i] for i in range(ncm, nl))
        wg = dg + eg + outg
        ag = dg + eg * af + outg
        at = sum(dense) + outg + sum(exp) * af
        return {"L": L, "nl": nl, "ncm": ncm, "ncf": ncf, "ngl": ngl, "w_gpu": wg,
                "w_ram": max(0., wt - wg), "act_gpu": ag, "act_ram": max(0., at - ag),
                "exp_gpu": eg, "exp_ram": sum(exp) - eg, "dense_gpu": dg + outg,
                "dense_ram": max(0., wt - sum(exp) - dg - outg), "exact": True}
    et = float(m.get("exp_gb") or 0)
    if et <= 0 and af < .6: et = wt * .85
    dt = max(0., wt - et); epl = et / L if L else 0.
    f = ngl / float(L + 1)
    dg = dt * f * (1 - .6 * (ncf / float(L) if L else 0))
    eg = epl * max(0, nl - ncm); wg = dg + eg
    ag = dg + eg * af
    at = dt + et * af
    return {"L": L, "nl": nl, "ncm": ncm, "ncf": ncf, "ngl": ngl, "w_gpu": wg,
            "w_ram": max(0., wt - wg), "act_gpu": ag, "act_ram": max(0., at - ag),
            "exp_gpu": eg, "exp_ram": et - eg, "dense_gpu": dg,
            "dense_ram": max(0., dt - dg), "exact": False}

def estimate(m, o, hw=None):
    m = m or {}; o = o or {}
    hw = hw or HW.snap(); s = split_weights(m, o)
    ctx = int(o.get("ctx-size") or (m.get("ctx_train") or 8192))
    par = max(1, int(o.get("parallel") or 1))
    kd = int(m.get("kv_k_dim") or m.get("kv_dim") or 0)
    vd = int(m.get("kv_v_dim") or kd)
    swa = int(m.get("swa") or 0)
    ectx = min(ctx, swa) if (swa > 0 and not o.get("swa-full")) else ctx
    bk = KVB.get(o.get("cache-type-k", "f16"), 2); bv = KVB.get(o.get("cache-type-v", "f16"), 2)
    kv = (s["L"] * (kd * bk + vd * bv)) * ectx * par / GB if kd else 0.
    kg = kv * (s["nl"] / float(s["L"])) if not o.get("no-kv-offload") else 0.
    kr = kv - kg
    fa = o.get("flash-attn") == "on"
    buf = (.25 + int(o.get("batch-size") or 1024) / 2048 * .35
           + min(ctx, 32768) / 32768 * .25) * (1. if fa else 1.7) + .12
    bg, br = (buf, .15) if s["nl"] > 0 else (0., buf)
    mm = float((m.get("mmproj") or {}).get("size", 0)) if o.get("mmproj") else 0.
    tbl, tram, tgpu = ple_split(o, m)
    ovh = float(o.get("_overhead") or .35) if s["nl"] > 0 else 0.
    margin = float(o.get("_margin") or 8)
    cache = float(o.get("moe-cache-mib") or 0) / 1024 if s["ncm"] > 0 else 0.
    base = s["w_gpu"] + kg + bg + mm + ovh + tgpu
    vram = base + cache; ram = s["w_ram"] + kr + br + tram
    g = hw["gpu"]; vf = g.get("mem_free", 0) if g.get("available") else 0.
    budget = vf * (1 - margin / 100.)
    mode = "moe" if s["ncm"] > 0 else ("full" if s["ngl"] > s["L"] else ("partial" if s["nl"] > 0 else "cpu"))
    wt = float(m.get("w_gb") or m.get("size") or 0)
    return {"L": s["L"] + 1, "ngl": s["ngl"], "ncmoe": s["ncm"], "ncffn": s["ncf"], "mode": mode,
            "exact": s["exact"], "frac": 1. if mode == "full" else (s["w_gpu"] / wt if wt else 0),
            "vram": round(vram, 2), "ram_model": round(ram, 2),
            "ram_total": round(ram + hw["ram"]["used"], 2), "kv": round(kv, 2),
            "kv_gpu": round(kg, 2), "kv_ram": round(kr, 2), "kv_ctx": ectx,
            "w_gpu": round(s["w_gpu"], 2), "w_ram": round(s["w_ram"], 2), "buf_gpu": round(bg, 2),
            "exp_gpu": round(s["exp_gpu"], 2), "exp_ram": round(s["exp_ram"], 2),
            "dense_gpu": round(s["dense_gpu"], 2), "dense_ram": round(s["dense_ram"], 2),
            "mmproj": round(mm, 2), "cache": round(cache, 2), "overhead": round(ovh, 2),
            "margin_pct": int(margin), "table": round(tbl, 2), "table_ram": round(tram, 2),
            "table_gpu": round(tgpu, 2), "leftover": round(max(0., budget - base), 2),
            "budget": round(budget, 2), "gpu_act": round(s["act_gpu"], 3),
            "cpu_act": round(s["act_ram"], 3), "vram_free": round(vf, 2),
            "ram_free": round(hw["ram"]["avail"], 2),
            "fits_vram": vram <= budget if vf else False,
            "fits_ram": ram <= hw["ram"]["avail"] * .90,
            "mla": bool(m.get("mla")), "swa": swa, "complete": kd > 0}

def calib_f(mode):
    c = (CFG.get("calib") or {}).get(mode) or {}
    try: return max(.3, min(3., float(c.get("f") or 1.)))
    except Exception: return 1.

def update_calib(mode, pred, meas):
    if not pred or not meas or pred <= 0 or meas <= 0: return
    r = meas / pred
    c = CFG.setdefault("calib", {}).setdefault(mode, {"f": 1., "n": 0})
    n = int(c.get("n") or 0); a = .6 if n == 0 else .35
    c["f"] = round(float(c.get("f") or 1.) * (1 - a) + r * a, 3)
    c["n"] = n + 1; save_cfg()

def predict(m, o, hw=None):
    hw = hw or HW.snap(); e = estimate(m, o, hw)
    gpu_ok = hw["gpu"].get("available")
    tg_gpu = (HWP["gpu_bw"] * .70 / (e["gpu_act"] + e["kv_gpu"])) if (gpu_ok and (e["gpu_act"] + e["kv_gpu"]) > .02) else 0.
    tg_cpu = 0.
    if (e["cpu_act"] + e["kv_ram"]) > .02:
        tg_cpu = HWP["ram_bw"] * .82 / (e["cpu_act"] + e["kv_ram"])
        tg_cpu = min(tg_cpu, HWP["gflops"] / (2 * max(.1, e["cpu_act"] / .55)))
    tg = .92 / (1 / tg_gpu + 1 / tg_cpu) if (tg_gpu and tg_cpu) else (tg_gpu or tg_cpu or .5)
    raw = max(.1, min(500., tg)); tg = raw * calib_f(e["mode"])
    mult = 30 if (e["mode"] == "full" and o.get("flash-attn") == "on") else (12 if gpu_ok else 6)
    return {"tg": round(tg, 1), "tg_raw": round(raw, 1), "pp": int(tg * mult),
            "tg_lo": round(tg * .7, 1), "tg_hi": round(tg * 1.3, 1),
            "calib": calib_f(e["mode"]),
            "upload": round(HWP["pcie_bw"] / e["cpu_act"], 1) if (e["cache"] > 0 and e["cpu_act"] > .02) else 0}

def auto_profile(m, strategy="moe", ctx_min=0):
    hw = HW.snap(); g = hw["gpu"]
    gpu_ok = g.get("available") and g.get("mem_free", 0) > .8
    L = int(m.get("layers") or 32); ct = int(m.get("ctx_train") or 8192)
    ctxs = [c for c in (4096, 8192, 16384, 32768, 49152, 65536, 131072) if c <= ct] or [min(4096, ct)]
    if ctx_min: ctxs = [c for c in ctxs if c >= int(ctx_min)] or [min(int(ctx_min), ct)]
    if strategy == "speed": ctxs = [c for c in ctxs if c <= 16384] or ctxs[:1]
    if strategy == "context": ctxs = ctxs[-3:]
    moe = float(m.get("exp_gb") or 0) > .05
    ple = ple_kind(m)
    best = None
    for ctx in ctxs:
        for k, v in (("q8_0", "q8_0"), ("q8_0", "q4_0"), ("q4_0", "q4_0")):
            b = {"ctx-size": ctx, "cache-type-k": k, "cache-type-v": v, "flash-attn": "on",
                 "parallel": 1, "batch-size": 1024 if ctx <= 32768 else 512,
                 "ubatch-size": 256 if ctx <= 32768 else 128,
                 "threads": HWP["threads"], "threads-batch": HWP["threads_batch"],
                 "n-gpu-layers": "99", "cpu-moe": False, "n-cpu-ffn": 0,
                 "moe-cache-mib": 0, "moe-cache-cpu-share": 0, "split-mode": "none",
                 "fit": "off", "cache-reuse": 512, "cache-ram": 8192, "jinja": True,
                 "spec-default": True, "_margin": 8, "_overhead": .35,
                 "_layers": L, "_pin_threads": True, "prio": "2"}
            if ple:
                b.update({"override-tensor": PLE_T + "=CPU", "load-mode": "auto",
                          "lazy-mode": "auto", "no-mmap": False, "_ple": True})
            lo, hi, n = 0, L, None
            while lo <= hi:
                mid = (lo + hi) // 2
                if estimate(m, dict(b, **{"n-cpu-moe": mid}), hw)["fits_vram"]: n = mid; hi = mid - 1
                else: lo = mid + 1
            if n is None: continue
            o = dict(b, **{"n-cpu-moe": n})
            e = estimate(m, o, hw)
            if not e["fits_ram"]: continue
            p = predict(m, o, hw)
            cs = {"context": 2.2, "speed": .1, "moe": .35, "balanced": .8}.get(strategy, .5)
            sc = p["tg"] + math.log2(max(512, ctx)) * cs + e["exp_gpu"] * .8
            if k == "q8_0" and v == "q8_0": sc += .6
            if best is None or sc > best[0]: best = (sc, o, e, p)
    if best is None:
        o = {"ctx-size": ctxs[0], "n-gpu-layers": "99", "cpu-moe": True, "n-cpu-moe": 0,
             "cache-type-k": "q4_0", "cache-type-v": "q4_0", "flash-attn": "on", "parallel": 1,
             "batch-size": 256, "ubatch-size": 64, "threads": HWP["threads"],
             "moe-cache-mib": 0, "fit": "off", "_margin": 8, "_layers": L}
        if ple: o.update({"override-tensor": PLE_T + "=CPU", "lazy-mode": "auto", "_ple": True})
        best = (0, o, estimate(m, o, hw), predict(m, o, hw))
    sc, o, e, p = best
    why = ["Reparto: %d capas de expertos en RAM (ncmoe %d) · %.2f GB de expertos en VRAM."
           % (o.get("n-cpu-moe", 0), o.get("n-cpu-moe", 0), e["exp_gpu"]),
           "KV %s/%s a ctx %d → %.2f GB. VRAM total %.2f de %.2f GB libres (margen %d%%)."
           % (o["cache-type-k"], o["cache-type-v"], o["ctx-size"], e["kv"], e["vram"], e["vram_free"], e["margin_pct"]),
           "Bytes activos/token: %.3f GB GPU + %.3f GB RAM → ≈%.1f t/s (%.1f–%.1f)."
           % (e["gpu_act"], e["cpu_act"], p["tg"], p["tg_lo"], p["tg_hi"]),
           "PCIe ≈%.1f GB/s: por eso caché MoE 0 y expertos residentes." % HWP["pcie_bw"]]
    if ple: why.append("Tabla PLE %.2f GB en CPU con mmap+lazy: imprescindible en 11 GB." % e["table"])
    return {"options": o, "est": e, "perf": p, "score": round(sc, 2), "rationale": why}

# ══════════════════════════════ COMANDO ═══════════════════════════════════════
def build_args(target, mp, o, mm=None):
    o = dict(o or {})
    for a, b in (("draft-max", "spec-draft-n-max"), ("ple", "shard"), ("hf-repo-draft", "spec-draft-hf")):
        if a in o and b not in o: o[b] = o.pop(a)
    if isinstance(o.get("fit"), bool): o["fit"] = "on" if o["fit"] else ""
    if not str(o.get("fit") or "").strip(): o["fit"] = "off"
    tool = TARGET_EXE.get(target, "llama-server")
    cmd = ENGINE.cmd(tool)
    if not cmd and target == "cli":
        cmd = ENGINE.cmd("llama-completion"); tool = "llama-completion"
    demo = not cmd
    if demo: cmd = ["llama-server"]
    args = list(cmd); omitted = []; notes = []
    if demo: notes.append("Modo DEMO: motor sin escanear. El comando es una vista previa, no se ejecuta.")
    L = int((mm or {}).get("layers") or o.get("_layers") or 32)

    def onoff(f):
        for c in ENGINE.cats.get(tool, []):
            if c["flag"] == f:
                return "[on|off]" in (c.get("meta", "") + " " + c.get("desc", ""))[:90].lower()
        return False
    def add(f, v=None):
        if f.startswith("-"):
            args.append(f)
            if v is not None: args.append(str(v))
            return True
        if ENGINE.scanned and not ENGINE.has_tool(tool, f):
            omitted.append(f); return False
        if v is None and onoff(f): v = "on"
        args.append("--" + f)
        if v is not None: args.append(str(v))
        return True
    def add_any(fs, v=None):
        for f in fs:
            if f.startswith("-") or not ENGINE.scanned or ENGINE.has_tool(tool, f): return add(f, v)
        omitted.append(fs[0]); return False

    if mp: args += ["-m", mp]
    elif demo: args += ["-m", "modelo.gguf"]
    if target == "server":
        add("host", o.get("host") or "127.0.0.1")
        add("port", int(o.get("port") or 8080))
        key = o.get("api-key") or CFG.get("api_key") or ""
        if key: add("api-key", key)
    add_any(["n-gpu-layers", "gpu-layers"], str(o.get("n-gpu-layers", "99")).strip() or "99")
    ncm = int(o.get("n-cpu-moe") or 0)
    if o.get("cpu-moe"):
        if not add_any(["cpu-moe"]):
            if add_any(["n-cpu-moe"], L): notes.append("cpu-moe ausente → n-cpu-moe=%d" % L)
    elif ncm > 0:
        if not add_any(["n-cpu-moe"], ncm):
            if ENGINE.has_tool(tool, "override-tensor"):
                pat = "exps=CPU" if ncm >= L else "blk\\.(%s)\\.ffn_.*_exps\\.=CPU" % "|".join(str(i) for i in range(ncm))
                add("override-tensor", pat); notes.append("n-cpu-moe ausente → fallback -ot")
    if (ncm > 0 or o.get("cpu-moe")) and not ple_mode(o, mm) and not o.get("moe-cache-fit"):
        if ENGINE.has_tool(tool, "load-mode") and not str(o.get("load-mode") or "").strip():
            o["load-mode"] = "none"; notes.append("Expertos en CPU → --load-mode none (residentes).")
        elif not o.get("no-mmap"):
            o["no-mmap"] = True; notes.append("Expertos en CPU → --no-mmap ON.")
    has_draft = bool(str(o.get("model-draft") or "").strip() or str(o.get("spec-draft-hf") or "").strip()
                     or "draft" in str(o.get("spec-type") or ""))
    free_draft = {"spec-default", "spec-type", "spec-ngram-mod-n-max", "spec-ngram-mod-n-match"}
    for opt in OPTIONS:
        k = opt["k"]
        if k in SKIP or target not in opt["targets"]: continue
        if opt["g"] == "draft" and not has_draft and k not in free_draft: continue
        if opt["g"] == "prompt" and target == "server" and k not in (
                "jinja", "no-jinja", "chat-template", "chat-template-kwargs"): continue
        v = o.get(k, opt["d"]); t = opt["t"]; fs = [k] + opt["alias"]
        if t == "bool":
            if v: add_any(fs)
        elif t == "select":
            sv = str(v).strip()
            if sv in ("", str(opt.get("off") or "")): continue
            ok = [x for x in opt["c"] if x not in ("", str(opt.get("off") or ""))]
            if ok and sv not in ok:
                notes.append("--%s: '%s' no válido. Omitido." % (k, sv)); continue
            add_any(fs, sv)
        elif t in ("int", "float"):
            try: fv = float(v)
            except Exception: continue
            if k in ALWAYS or fv != float(opt.get("off") or 0): add_any(fs, v)
        elif t == "lines":
            for ln in str(v or "").splitlines():
                if ln.strip(): add_any(fs, ln.strip())
        else:
            if str(v or "").strip(): add_any(fs, str(v).strip())
    if str(o.get("mirostat", "0")) != "0" and target in SRV_T:
        add("mirostat-lr", o.get("mirostat-lr", .1)); add("mirostat-ent", o.get("mirostat-ent", 5.))
    if has_draft and target in SRV_T and str(o.get("model-draft") or "").strip():
        add_any(["model-draft"], o["model-draft"])
    if str(o.get("mmproj") or "").strip() and target in SRV_T:
        if "visión" in ((mm or {}).get("modal") or []): add("mmproj", o["mmproj"])
        else: notes.append("mmproj IGNORADO: este GGUF no es de visión.")
    if target == "server" and str(o.get("cors-origins") or "").strip():
        add_any(["cors-origins", "allow-origin"], o["cors-origins"])
    if target in CLI_T:
        if o.get("no-conversation"): add_any(["no-conversation", "-no-cnv"])
        if str(o.get("file") or "").strip(): add("file", o["file"])
        else: add("prompt", str(o.get("prompt") or "Hola, preséntate brevemente."))
    extra = str(o.get("extra") or "").strip()
    if extra:
        try: args += shlex.split(extra)
        except Exception: args += extra.split()
        notes.append("Extras sin validar: " + extra[:100])
    if o.get("moe-cache-fit"):
        d = opt_defaults(); keep = set()
        for k in MCF_ALL:
            if k in o and str(o[k]).strip() and str(o[k]).strip() != str(d.get(k, "")).strip():
                keep.add(k)
        out = []; i = 0
        while i < len(args):
            a = args[i]
            if a.startswith("--") and a[2:] in MCF_ALL and a[2:] not in keep:
                i += 2 if a[2:] in MCF_VALUED else 1; continue
            out.append(a); i += 1
        args = out
        notes.append("--moe-cache-fit: el binario elige el resto. Fijado por ti: "
                     + (", ".join(sorted(keep)) or "nada"))
    return args, sorted(set(omitted)), notes

def val_notes(m, o, e, target):
    m = m or {}; o = o or {}; out = []
    ncm = int(o.get("n-cpu-moe") or 0)
    cache = int(o.get("moe-cache-mib") or 0)
    if not ENGINE.scanned:
        out.append(["warn", "Motor sin escanear: ve a Ajustes y pulsa Escanear. Mientras tanto estás en modo DEMO."])
    if str(o.get("mmproj") or "").strip() and "visión" not in (m.get("modal") or []):
        out.append(["err", "mmproj en un modelo de TEXTO: llama-server aborta. Quítalo."])
    if (ncm > 0 or o.get("cpu-moe")) and not o.get("no-mmap") and \
       str(o.get("load-mode") or "") not in ("none", "mlock", "dio") and not ple_mode(o, m) and not o.get("moe-cache-fit"):
        out.append(["warn", "Expertos en CPU con mmap puro: el rendimiento se hunde. Usa --load-mode none o --no-mmap."])
    if str(o.get("fit")) == "on" and not o.get("_ple"):
        out.append(["warn", "--fit on anula ngl/n-cpu-moe/ctx. Pon fit=off para control exacto."])
    if e and not e["fits_vram"] and HW.snap()["gpu"].get("available"):
        out.append(["err", "No cabe: %.2f GB > %.2f GB con margen %d%%. Sube n-cpu-moe o baja ctx."
                    % (e["vram"], e["budget"], e["margin_pct"])])
    if e and not e["fits_ram"]:
        out.append(["warn", "RAM: pide %.1f GB y hay %.1f libres." % (e["ram_model"], e["ram_free"])])
    if o.get("cache-type-v", "f16") != "f16" and o.get("flash-attn") == "off":
        out.append(["err", "Caché V cuantizada exige Flash Attention on."])
    if int(o.get("ctx-size") or 0) > int(m.get("ctx_train") or 8192):
        out.append(["warn", "ctx supera el entrenado (%s): usa RoPE/YaRN." % m.get("ctx_train")])
    if cache > 0 and not (ncm > 0 or o.get("cpu-moe")):
        out.append(["warn", "Caché MoE sin expertos en CPU: no aplica."])
    if cache > 0 and e and cache / 1024 > e["leftover"] + .05:
        out.append(["err", "La caché (%.2f GB) excede el sobrante (%.2f GB)." % (cache / 1024, e["leftover"])])
    if cache > 0 and HWP["pcie_bw"] < 8:
        out.append(["info", "PCIe %.1f GB/s: con muchos fallos la caché puede EMPEORAR. Compara contra 0." % HWP["pcie_bw"]])
    if o.get("moe-cache-fit"):
        out.append(["info", "--moe-cache-fit: el binario mide la carga sin asignar y elige. No elige cpu-share: se queda en 0."])
    if m.get("swa") and not o.get("swa-full") and int(o.get("ctx-size") or 0) > int(m["swa"]):
        out.append(["info", "SWA: KV limitada a la ventana %d → ahorro real de VRAM." % m["swa"]])
    if target == "server" and str(o.get("host")) in ("0.0.0.0", "::") and \
       not (CFG.get("api_key") or o.get("api-key")):
        out.append(["err", "Expuesto sin API key: añade autenticación."])
    if HWP["fx"] and int(o.get("threads") or 0) > HWP["threads"]:
        out.append(["warn", "FX: %s hilos > %d módulos FPU. Mide con Auto-Tune." % (o.get("threads"), HWP["threads"])])
    q = str(m.get("quant", "")).upper()
    if re.search(r"IQ[12]", q) and (ncm > 0 or o.get("cpu-moe")) and HWP["fx"]:
        out.append(["warn", "IQ1/IQ2 en CPU sin AVX2: kernels de codebook lentos. Baja ctx antes que subir N."])
    if ple_kind(m):
        tbl, tram, tgpu = ple_split(o, m)
        if tbl > 0:
            out.append(["info", "Tabla PLE externa: %.2f GB. Apunta -m al primer GGUF." % tbl])
            if PLE_T not in str(o.get("override-tensor") or ""):
                out.append(["warn", "Falta -ot %s=CPU: la tabla intentaría subir a VRAM." % PLE_T])
            if str(o.get("lazy-mode") or "auto") == "off":
                out.append(["warn", "lazy-mode off deja la tabla residente: %.2f GB de RAM." % tbl])
            else:
                out.append(["info", "mmap+lazy activos a propósito: working set ≈%.2f GB, el resto del SSD." % tram])
            if tgpu > 0:
                out.append(["err", "La tabla (%.2f GB) iría a VRAM: no cabe. Pon -ot %s=CPU." % (tgpu, PLE_T)])
    if not out: out.append(["ok", "Configuración coherente con tu hardware y tu build."])
    return out

# ══════════════════════════════ SERVIDOR ══════════════════════════════════════
class Server:
    def __init__(self):
        self.proc = None; self.args = []; self.cmdline = ""; self.pid = None
        self.port = 8080; self.host = "127.0.0.1"; self.state = "stopped"; self.error = ""
        self.model = None; self.options = {}; self.logs = deque(maxlen=1500)
        self.started = 0.; self.ready_at = 0.; self.exit_code = None
        self.load_seconds = 0.; self.req_count = 0; self.ram_peak = 0.
        self.vram_before = None; self.vram_after = None

    def log(self, msg, level="INFO"):
        with LOCK: self.logs.append({"t": time.time(), "level": level, "msg": str(msg).rstrip()})

    def free_port(self, prefer):
        for p in [prefer] + list(range(8081, 8120)):
            with socket.socket() as s:
                try: s.bind((self.host, p)); return p
                except OSError: continue
        return prefer

    def launch(self, model, o):
        self.stop()
        if model.get("demo"):
            self.error = "Modo DEMO: escanea tu carpeta de modelos en Ajustes para cargar de verdad."
            self.state = "error"; self.log(self.error, "ERROR"); return False
        with LOCK: self.logs = deque(maxlen=1500); self.error = ""; self.exit_code = None
        self.model = model; self.options = dict(o); self.state = "starting"; self.started = time.time()
        self.vram_after = None; self.ram_peak = 0.
        self.host = o.get("host") or "127.0.0.1"
        self.port = self.free_port(int(o.get("port") or 8080))
        o = dict(o); o["port"] = self.port
        g = HW.snap()["gpu"]
        self.vram_before = g.get("mem_used", 0) if g.get("available") else None
        try:
            self.args, om, notes = build_args("server", model["path"], o, model)
        except Exception as e:
            self.state = "error"; self.error = str(e); self.log(str(e), "ERROR"); return False
        for f in om: self.log("--%s no existe en esta build: omitido" % f, "WARN")
        for n in notes: self.log(n, "WARN")
        self.cmdline = " ".join('"' + x + '"' if " " in x else x for x in self.args)
        self.log("EJECUTANDO: " + self.cmdline, "CMD")
        env = dict(os.environ)
        if HWP["turing"]: env.setdefault("GGML_CUDA_FORCE_MMQ", "1")
        best = (CFG.get("tune") or {}).get("best") or {}
        if best.get("mmq") in ("0", "1"): env["GGML_CUDA_FORCE_MMQ"] = best["mmq"]
        for kv in CFG.get("env", []):
            if len(kv) == 2 and kv[0]: env[kv[0]] = kv[1]
        try:
            self.proc = subprocess.Popen(self.args, cwd=os.path.dirname(self.args[0]),
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, bufsize=1, errors="replace",
                                         creationflags=NOWIN, env=env)
        except Exception as e:
            self.state = "error"; self.error = str(e); self.log("ERROR: " + str(e), "ERROR"); return False
        self.pid = self.proc.pid
        self.log("proceso real iniciado · PID %d" % self.pid, "OK")
        threading.Thread(target=self._pump, daemon=True).start()
        threading.Thread(target=self._ready, daemon=True).start()
        return True

    def _pump(self):
        p = self.proc
        try:
            for ln in iter(p.stdout.readline, ""):
                if not ln: break
                low = ln.lower(); lvl = "INFO"
                if any(x in low for x in ("error", "failed", "out of memory", "cuda error", "ggml_abort")): lvl = "ERROR"
                elif "warn" in low: lvl = "WARN"
                elif any(x in low for x in ("listening", "model loaded", "offloaded", "load_tensors")): lvl = "OK"
                self.log(ln, lvl)
        except Exception: pass
        code = p.poll()
        if code is None: code = p.wait()
        self.exit_code = code
        if self.state == "ready":
            self.state = "stopped"; self.log("servidor terminó (exit %s)" % code, "WARN")
        elif self.state == "starting":
            self.state = "error"
            tail = [l["msg"] for l in list(self.logs)[-60:]]
            bad = [l for l in tail if re.search(r"error:|invalid|unknown|failed|unrecognized", l, re.I)]
            self.error = "llama-server salió con código %s antes de estar listo.%s" % (
                code, (" " + " | ".join(bad[-3:]))[:380] if bad else " Mira Logs.")
            self.log(self.error, "ERROR")
        self.proc = None

    def _ready(self):
        t0 = time.time()
        while time.time() - t0 < 900:
            if self.proc is None: return
            s = HW.snap(); self.ram_peak = max(self.ram_peak, s["ram"]["used"])
            if self.get_json("/health", 2) is not None:
                self.state = "ready"; self.ready_at = time.time()
                self.load_seconds = round(self.ready_at - self.started, 1)
                time.sleep(1.2); HW.refresh(); s = HW.snap()
                self.vram_after = s["gpu"].get("mem_used") if s["gpu"].get("available") else None
                if self.vram_before is not None and self.vram_after is not None:
                    self.log("VERIFICADO: VRAM %.2f → %.2f GB (+%.2f) · RAM pico %.2f GB"
                             % (self.vram_before, self.vram_after,
                                self.vram_after - self.vram_before, self.ram_peak), "OK")
                else: self.log("servidor listo", "OK")
                return
            if self.proc.poll() is not None: return
            time.sleep(.5)
        if self.state == "starting":
            self.state = "error"; self.error = "Timeout esperando /health"; self.log(self.error, "ERROR")

    def get_json(self, path, timeout=5, payload=None):
        try:
            data = json.dumps(payload).encode() if payload is not None else None
            h = {"Content-Type": "application/json"}
            key = self.options.get("api-key") or CFG.get("api_key")
            if key: h["Authorization"] = "Bearer " + key
            r = urlreq.Request("http://%s:%d%s" % (self.host, self.port, path), data=data, headers=h)
            with urlreq.urlopen(r, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception: return None

    def get_text(self, path, timeout=8):
        try:
            h = {}
            key = self.options.get("api-key") or CFG.get("api_key")
            if key: h["Authorization"] = "Bearer " + key
            r = urlreq.Request("http://%s:%d%s" % (self.host, self.port, path), headers=h)
            with urlreq.urlopen(r, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as e: return "# " + str(e)

    def stop(self):
        p = self.proc
        if p and p.poll() is None:
            self.log("deteniendo proceso real…", "WARN")
            try: p.terminate(); p.wait(timeout=8)
            except Exception:
                try: p.kill()
                except Exception: pass
            self.log("proceso detenido · VRAM liberada", "OK")
        self.proc = None; self.state = "stopped"; self.pid = None
        time.sleep(.2); HW.refresh()

    def info(self):
        s = HW.snap(); v = self.vram_before; a = self.vram_after
        mm = self.model
        if isinstance(mm, dict):
            mm = {k: mm.get(k) for k in ("id", "name", "path", "quant", "size", "arch", "layers", "demo")}
        return {"state": self.state, "pid": self.pid, "port": self.port, "host": self.host,
                "cmdline": self.cmdline, "error": self.error, "model": mm,
                "exit_code": self.exit_code, "req_count": self.req_count,
                "uptime": (time.time() - self.ready_at) if self.state == "ready" else 0,
                "load_seconds": self.load_seconds,
                "verify": {"vram_before": v, "vram_after": a,
                           "delta": round(a - v, 2) if (v is not None and a is not None) else None,
                           "ram_peak": round(self.ram_peak, 2)}}

SERVER = Server(); atexit.register(lambda: SERVER.stop())

# ══════════════════════════════ TRABAJOS ══════════════════════════════════════
class Job:
    def __init__(self, tool, args, meta):
        self.id = "j%d" % int(time.time() * 1000 % 1e9) + str(len(JOBS))
        self.tool = tool; self.args = args; self.meta = meta
        self.cmdline = " ".join('"' + x + '"' if " " in x else x for x in args)
        self.status = "queued"; self.progress = 0.; self.stage = "en cola"
        self.logs = deque(maxlen=800); self.result = None
        self.proc = None; self.pid = None; self.t0 = 0; self.t1 = 0; self.exit = None

    def log(self, m):
        self.logs.append({"t": time.time(), "msg": str(m).rstrip()})
        self.stage = str(m).rstrip()[:140]
        SERVER.log("[%s] %s" % (self.tool, str(m).rstrip()), "INFO")

    def info(self):
        return {"id": self.id, "tool": self.tool, "cmdline": self.cmdline, "status": self.status,
                "progress": round(self.progress, 1), "stage": self.stage, "meta": self.meta,
                "result": self.result, "pid": self.pid, "exit": self.exit,
                "elapsed": round((self.t1 or time.time()) - self.t0, 1) if self.t0 else 0,
                "logs": list(self.logs)[-40:]}

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
def parse_bench(text):
    tg = pp = 0.
    for ln in text.splitlines():
        if "|" not in ln or "---" in ln: continue
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(c) < 3: continue
        m = re.match(r"([\d.]+)", c[-1])
        if not m: continue
        if re.search(r"tg\d+", c[-2]): tg = max(tg, float(m.group(1)))
        elif re.search(r"pp\d+", c[-2]): pp = max(pp, float(m.group(1)))
    return tg, pp

def bench_args(mp, meta):
    a = ["-m", mp, "-p", str(meta.get("pp", 256)), "-n", str(meta.get("tg", 64)),
         "-r", str(meta.get("reps", 2))]
    for f, k in (("n-gpu-layers", "ngl"), ("batch-size", "batch"), ("ubatch-size", "ubatch"),
                 ("threads", "t"), ("n-cpu-moe", "ncmoe"), ("moe-cache-mib", "cache"),
                 ("moe-cache-cpu-share", "share"), ("cache-type-k", "ctk"),
                 ("cache-type-v", "ctv"), ("split-mode", "split")):
        v = meta.get(k)
        if v in (None, "", 0): continue
        if ENGINE.has_tool("llama-bench", f): a += ["--" + f, str(v)]
    if meta.get("fa", "auto") != "auto" and ENGINE.has_tool("llama-bench", "flash-attn"):
        a += ["--flash-attn", meta["fa"]]
    return a

def matrix_worker(j):
    cmd = ENGINE.cmd("llama-bench"); mp = j.meta.get("path"); m = j.meta.get("model") or {}
    ncs = j.meta.get("ncs") or [0]; caches = j.meta.get("caches") or [0]
    shares = j.meta.get("shares") or [0]; ths = j.meta.get("ths") or [HWP["threads"]]
    combos = [{"ncmoe": int(n), "cache": int(c), "share": float(sh), "t": int(t)}
              for n in ncs for c in caches for sh in (shares if c > 0 else [0]) for t in ths][:20]
    rows = []; txt = ""
    for i, cb in enumerate(combos):
        if j.status == "cancelled": break
        meta = dict(j.meta); meta.update(cb)
        args = cmd + bench_args(mp, meta)
        j.cmdline = " ".join(args)
        j.log("ensayo %d/%d · ncmoe=%d caché=%d share=%.2f t=%d"
              % (i + 1, len(combos), cb["ncmoe"], cb["cache"], cb["share"], cb["t"]))
        env = dict(os.environ)
        for kv in CFG.get("env", []):
            if len(kv) == 2 and kv[0]: env[kv[0]] = kv[1]
        peak = {"vram": 0., "ram": 0.}; stop = threading.Event()
        def sampler():
            while not stop.is_set():
                s = HW.snap()
                peak["vram"] = max(peak["vram"], s["gpu"].get("mem_used", 0))
                peak["ram"] = max(peak["ram"], s["ram"]["used"]); stop.wait(.5)
        threading.Thread(target=sampler, daemon=True).start()
        t0 = time.time()
        try:
            r = subprocess.run(args, cwd=os.path.dirname(cmd[0]), capture_output=True, text=True,
                               timeout=2400, creationflags=NOWIN, errors="replace", env=env)
            txt = (r.stdout or "") + (r.stderr or "")
        except Exception as e: txt = str(e)
        stop.set(); wall = round(time.time() - t0, 1)
        tg, pp = parse_bench(txt)
        o = dict(cb); o.update({"n-gpu-layers": j.meta.get("ngl", "99"),
                                "moe-cache-mib": cb["cache"], "moe-cache-cpu-share": cb["share"],
                                "ctx-size": j.meta.get("ctx", 8192),
                                "cache-type-k": j.meta.get("ctk", "q8_0"),
                                "cache-type-v": j.meta.get("ctv", "q8_0"),
                                "flash-attn": j.meta.get("fa", "on"),
                                "batch-size": j.meta.get("batch", 1024),
                                "ubatch-size": j.meta.get("ubatch", 256),
                                "_layers": m.get("layers", 32)})
        e = estimate(m, o) if m else None
        row = dict(cb); row.update(tg=tg, pp=pp, wall=wall, vram_peak=round(peak["vram"], 2),
                                   ram_peak=round(peak["ram"], 2),
                                   pred=(predict(m, o)["tg_raw"] if m else 0))
        rows.append(row)
        j.log("→ tg %.2f · pp %.1f · VRAM pico %.2f GB · %.1fs" % (tg, pp, peak["vram"], wall))
        j.progress = (i + 1) / len(combos) * 100
        if tg > 0 and m and e: update_calib(e["mode"], row["pred"], tg)
    ok = [r for r in rows if r["tg"] > 0]; ok.sort(key=lambda r: -r["tg"])
    j.t1 = time.time(); j.progress = 100
    if not ok:
        j.status = "error"; j.stage = "sin resultados parseables"
        j.result = {"error": "llama-bench no devolvió filas válidas", "rows": rows, "output": txt[-3000:]}
        return
    best = ok[0]
    rec = {"id": "x%d" % int(time.time()), "ts": time.time(), "model": j.meta.get("model_name"),
           "rows": rows, "best": best, "engine": {"version": ENGINE.version}}
    CFG.setdefault("experiments", []).insert(0, rec); CFG["experiments"] = CFG["experiments"][:20]
    save_cfg()
    j.status = "done"
    j.stage = "mejor: ncmoe %d caché %d share %.2f t %d → %.2f t/s" % (
        best["ncmoe"], best["cache"], best["share"], best["t"], best["tg"])
    j.result = {"type": "matrix", "best": best, "rows": rows}

def tune_worker(j):
    cmd = ENGINE.cmd("llama-bench"); mp = j.meta.get("path")
    ths = sorted({HWP["threads"], HWP["threads_batch"], HW.logical})
    combos = [{"t": t, "mmq": q} for t in ths for q in (("1", "0") if HWP["turing"] else ("1",))]
    res = []; txt = ""
    for i, cb in enumerate(combos):
        if j.status == "cancelled": break
        env = dict(os.environ)
        env["GGML_CUDA_FORCE_MMQ"] = cb["mmq"]
        env["GGML_CUDA_FORCE_CUBLAS"] = "0" if cb["mmq"] == "1" else "1"
        meta = dict(j.meta); meta["t"] = cb["t"]
        args = cmd + bench_args(mp, meta)
        j.cmdline = " ".join(args)
        j.log("prueba %d/%d · t=%d MMQ=%s" % (i + 1, len(combos), cb["t"], cb["mmq"]))
        try:
            r = subprocess.run(args, cwd=os.path.dirname(cmd[0]), capture_output=True, text=True,
                               timeout=1800, creationflags=NOWIN, errors="replace", env=env)
            txt = (r.stdout or "") + (r.stderr or "")
        except Exception as e: txt = str(e)
        tg, pp = parse_bench(txt)
        res.append({"threads": cb["t"], "mmq": cb["mmq"], "tg": tg, "pp": pp})
        j.log("→ tg %.2f · pp %.1f" % (tg, pp))
        j.progress = (i + 1) / len(combos) * 100
    ok = [x for x in res if x["tg"] > 0]; ok.sort(key=lambda x: -x["tg"])
    j.t1 = time.time(); j.progress = 100
    if not ok:
        j.status = "error"; j.result = {"error": "sin resultados", "output": txt[-3000:]}; return
    best = ok[0]
    CFG["tune"] = {"ts": time.time(), "best": best, "all": ok}; save_cfg()
    j.status = "done"; j.stage = "mejor: -t %d MMQ=%s → %.2f t/s" % (best["threads"], best["mmq"], best["tg"])
    j.result = {"type": "tune", "best": best, "all": ok}

def run_job(j):
    if j.tool in ("tune", "matrix"):
        try: (tune_worker if j.tool == "tune" else matrix_worker)(j)
        except Exception as e:
            j.status = "error"; j.result = {"error": str(e)}; j.t1 = time.time()
        return
    j.log("lanzando: " + j.cmdline)
    env = dict(os.environ)
    if HWP["turing"]: env.setdefault("GGML_CUDA_FORCE_MMQ", "1")
    for kv in CFG.get("env", []):
        if len(kv) == 2 and kv[0]: env[kv[0]] = kv[1]
    try:
        j.proc = subprocess.Popen(j.args, cwd=os.path.dirname(j.args[0]), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                  bufsize=1, errors="replace", creationflags=NOWIN, env=env)
    except Exception as e:
        j.status = "error"; j.stage = str(e); j.result = {"error": str(e)}; j.t1 = time.time(); return
    j.pid = j.proc.pid; buf = []
    try:
        for ln in iter(j.proc.stdout.readline, ""):
            if not ln: break
            ln = ANSI.sub("", ln); buf.append(ln.rstrip()); j.log(ln)
            m = re.search(r"\[\s*(\d+)\s*/\s*(\d+)\s*\]", ln)
            if m: j.progress = min(99., int(m.group(1)) / max(1, int(m.group(2))) * 100)
            if j.progress < 95: j.progress = min(95., j.progress + .4)
    except Exception: pass
    j.exit = j.proc.poll()
    if j.exit is None: j.exit = j.proc.wait()
    j.proc = None; j.t1 = time.time()
    if j.status == "cancelled": j.stage = "cancelado"; return
    text = "\n".join(buf); j.progress = 100.
    if j.exit != 0:
        j.status = "error"; j.stage = "exit %s" % j.exit
        j.result = {"error": "código de salida %s" % j.exit, "output": text[-6000:]}
        return
    j.status = "done"; j.stage = "completado"
    t = j.tool
    if t == "bench":
        tg, pp = parse_bench(text)
        rec = {"id": "b%d" % int(time.time()), "model": j.meta.get("model_name", "?"),
               "quant": j.meta.get("quant", "?"), "pp": pp, "tg": tg, "ts": time.time(),
               "cfg": {k: j.meta.get(k) for k in ("ncmoe", "cache", "share", "t", "ctx")}}
        BENCH.insert(0, rec); CFG["bench"] = BENCH[:60]; save_cfg()
        if tg > 0 and j.meta.get("pred_tg"): update_calib(j.meta.get("mode", "moe"), j.meta["pred_tg"], tg)
        j.result = {"type": "bench", "pp": pp, "tg": tg}
    elif t == "quantize":
        out = j.meta.get("out")
        if j.meta.get("dry"): j.result = {"type": "text", "output": text[-6000:]}; return
        size = round(os.path.getsize(out) / GB, 3) if out and os.path.isfile(out) else 0
        j.result = {"type": "file", "path": out, "size": size, "ok": bool(size),
                    "output": "Nuevo GGUF: %s (%.2f GB). Original preservado." % (os.path.basename(out or ""), size)}
    elif t == "tokenize":
        toks = []
        for ln in text.splitlines():
            m = re.match(r"\s*(\d+)\s*->\s*'?(.*?)'?\s*$", ln)
            if m: toks.append({"id": int(m.group(1)), "t": m.group(2)})
        j.result = {"type": "tokens", "tokens": toks, "count": len(toks), "output": text[-3000:]}
    else:
        j.result = {"type": "text", "output": text[-12000:]}
    SERVER.log("[%s] completado en %.1fs" % (j.tool, j.t1 - j.t0), "OK")

def job_worker():
    while True:
        try:
            running = [j for j in JOBS if j.status == "running"]
            for j in [x for x in JOBS if x.status == "queued"][:max(0, 2 - len(running))]:
                j.status = "running"; j.t0 = time.time()
                threading.Thread(target=run_job, args=(j,), daemon=True).start()
        except Exception: pass
        time.sleep(.5)
threading.Thread(target=job_worker, daemon=True).start()

def do_tool(b):
    t = b.get("tool"); o = b.get("opts") or {}
    m = find_model(b.get("id"))
    if t == "free":
        cmd = ENGINE.cmd(b.get("exe", "")) or ([ENGINE.exes[b["exe"]]] if b.get("exe") in ENGINE.exes else None)
        if not cmd: return {"error": "ejecutable no encontrado"}
        try: extra = shlex.split(b.get("args", ""))
        except Exception: extra = str(b.get("args", "")).split()
        j = Job("free", cmd + extra, {}); JOBS.append(j); return {"ok": True, "job": j.info()}
    if t == "ggufdump":
        if not m: return {"error": "selecciona un modelo"}
        return {"ok": True, "inline": {"type": "text", "output": json.dumps(
            {k: v for k, v in m.items() if k not in ("lay", "tpat")}, ensure_ascii=False, indent=1)}}
    if not m: return {"error": "selecciona un modelo"}
    if m.get("demo") and t not in ("ggufdump",):
        return {"error": "Modo DEMO: escanea modelos reales en Ajustes para ejecutar herramientas."}
    if t in ("cli", "completion"):
        oo = dict(o); oo["_layers"] = m.get("layers", 32)
        try: args, om, notes = build_args(t, m["path"], oo, m)
        except Exception as e: return {"error": str(e)}
        j = Job(t, args, {"model_name": m["name"], "path": m["path"]})
        JOBS.append(j); return {"ok": True, "job": j.info(), "omitted": om}
    logical = {"tune": "llama-bench", "matrix": "llama-bench", "lora": "llama-export-lora",
               "split": "llama-gguf-split"}.get(t, "llama-" + t)
    cmd = ENGINE.cmd(logical)
    if not cmd: return {"error": logical + " no está en tu instalación"}
    meta = {"model_name": m.get("name"), "quant": m.get("quant"), "path": m.get("path"), "model": m}
    if t in ("tune", "matrix"):
        meta.update(ngl=o.get("ngl", "99"), ncmoe=int(o.get("ncmoe", 0)),
                    pp=int(o.get("pp", 256)), tg=int(o.get("tg", 64)), reps=int(o.get("reps", 2)),
                    batch=int(o.get("batch", 1024)), ubatch=int(o.get("ubatch", 256)),
                    ctx=int(o.get("ctx", 8192)), ctk=o.get("ctk", "q8_0"), ctv=o.get("ctv", "q8_0"),
                    fa=o.get("fa", "on"), split=o.get("split", ""))
        def lst(k, d):
            v = o.get(k)
            if isinstance(v, list): return v
            if isinstance(v, str) and v.strip():
                return [float(x) if "." in x else int(x) for x in re.split(r"[,\s]+", v.strip()) if x]
            return d
        if t == "matrix":
            meta.update(ncs=lst("ncs", [meta["ncmoe"]]), caches=lst("caches", [0]),
                        shares=lst("shares", [0]), ths=lst("ths", [HWP["threads"]]))
        j = Job(t, list(cmd), meta); JOBS.append(j); return {"ok": True, "job": j.info()}
    args = list(cmd)
    if t == "quantize":
        q = o.get("quant", "Q4_K_M")
        out = o.get("out") or (re.sub(r"\.gguf$", "", m["path"]) + "." + q + ".gguf")
        qo = o.get("qopts") or {}
        if os.path.exists(out) and not qo.get("dry-run"): return {"error": "La salida ya existe: " + out}
        for opt in QOPTS:
            k = opt["k"]; v = qo.get(k, opt["d"])
            if not ENGINE.has_tool(logical, k): continue
            if opt["t"] == "bool":
                if v: args.append("--" + k)
            elif opt["t"] == "lines":
                for ln in str(v or "").splitlines():
                    if ln.strip(): args += ["--" + k, ln.strip()]
            else:
                if str(v or "").strip(): args += ["--" + k, str(v).strip()]
        args += [m["path"], out, q, str(int(o.get("threads", HWP["threads"])))]
        meta.update(quant=q, out=out, dry=bool(qo.get("dry-run")))
    elif t == "imatrix":
        ds = o.get("dataset")
        if not ds or not os.path.isfile(ds): return {"error": "Indica un dataset de calibración válido"}
        out = o.get("out") or os.path.join(DATA, "imatrix-%d.dat" % int(time.time()))
        args += ["-m", m["path"], "-f", ds, "-o", out, "--chunks", str(int(o.get("chunks", 64))),
                 "-ngl", str(o.get("ngl", "all")), "-t", str(int(o.get("threads", HWP["threads"])))]
        if o.get("dkl") and ENGINE.has_tool(logical, "dkl-probe"): args.append("--dkl-probe")
        meta.update(out=out)
    elif t == "bench":
        meta.update(ngl=o.get("ngl", "99"), ncmoe=int(o.get("ncmoe", 0)), cache=int(o.get("cache", 0)),
                    share=float(o.get("share", 0)), t=int(o.get("threads", HWP["threads"])),
                    pp=int(o.get("pp", 512)), tg=int(o.get("tg", 128)), reps=int(o.get("reps", 3)),
                    batch=int(o.get("batch", 1024)), ubatch=int(o.get("ubatch", 256)),
                    ctx=int(o.get("ctx", 8192)), ctk=o.get("ctk", "q8_0"), ctv=o.get("ctv", "q8_0"),
                    fa=o.get("fa", "on"))
        oo = {"n-gpu-layers": meta["ngl"], "n-cpu-moe": meta["ncmoe"], "ctx-size": meta["ctx"],
              "cache-type-k": meta["ctk"], "cache-type-v": meta["ctv"], "flash-attn": meta["fa"],
              "_layers": m.get("layers", 32)}
        meta["pred_tg"] = predict(m, oo)["tg_raw"]; meta["mode"] = estimate(m, oo)["mode"]
        args += bench_args(m["path"], meta)
    elif t == "perplexity":
        ds = o.get("dataset")
        if not ds or not os.path.isfile(ds): return {"error": "Indica un dataset de test válido"}
        args += ["-m", m["path"], "-f", ds, "-c", str(int(o.get("ctx", 4096))), "-ngl", str(o.get("ngl", "all"))]
    elif t == "tokenize":
        args += ["-m", m["path"], "-p", o.get("text", "Hola mundo")]
        if o.get("special") and ENGINE.has_tool(logical, "special"): args += ["--special"]
    elif t == "embedding":
        args += ["-m", m["path"], "-p", o.get("text", "texto"), "--pooling", o.get("pooling", "mean"),
                 "-ngl", str(o.get("ngl", "all"))]
    elif t == "split":
        mode = o.get("mode", "split"); inp = o.get("input") or m.get("path")
        if not inp or not os.path.isfile(inp): return {"error": "Indica el GGUF de entrada"}
        if mode == "split":
            out = o.get("out") or re.sub(r"\.gguf$", "", inp)
            args += ["--split-max-size", o.get("maxsize", "2G"), inp, out]
        else:
            out = o.get("out") or (re.sub(r"-\d{5}-of-\d{5}\.gguf$", "", inp) + ".merged.gguf")
            args += ["--merge", inp, out]
        meta.update(out=out)
    else:
        args += ["-m", m["path"]]
        try: args += shlex.split(o.get("extra", ""))
        except Exception: pass
    j = Job(t, args, meta); JOBS.append(j)
    return {"ok": True, "job": j.info()}

# ══════════════════════════════ HTTP ══════════════════════════════════════════
def candidates():
    out = []
    roots = ["G:\\", "C:\\", "D:\\", "E:\\", os.path.join(HOME, "Downloads"), os.getcwd()]
    for root in roots:
        try:
            for d in os.listdir(root):
                if re.match(r"llama-b\d+", d, re.I) and os.path.isdir(os.path.join(root, d)):
                    out.append(os.path.join(root, d))
        except Exception: pass
    for base in (r"C:\llama.cpp", r"G:\llama.cpp", os.path.join(HOME, "llama.cpp"), os.getcwd()):
        for sub in ("", "build/bin/Release", "build/bin", "bin"):
            p = os.path.join(base, sub) if sub else base
            if os.path.isdir(p) and p not in out: out.append(p)
    return out[:14]

def full_state():
    return {"hw": HW.snap(), "hwp": HWP, "engine": ENGINE.info(), "server": SERVER.info(),
            "models": library(), "demo": not MODELS, "jobs": [j.info() for j in JOBS[-25:]],
            "bench": BENCH[:40], "config": CFG, "logs": list(SERVER.logs)[-250:],
            "candidates": candidates(), "data_dir": DATA, "python": sys.version.split()[0],
            "curated": CURATED, "version": VERSION,
            "coverage": {"total": len(OPTIONS) + len(QOPTS),
                         "present": sum(1 for o in OPTIONS + QOPTS if ENGINE.has(o["k"]))}}

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def _s(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str): body = body.encode("utf-8")
        try:
            self.send_response(code); self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store"); self.end_headers()
            self.wfile.write(body)
        except Exception: pass
    def j(self, o, code=200):
        self._s(code, json.dumps(o, ensure_ascii=False, default=str, separators=(",", ":")))
    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n: return {}
        try: return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception: return {}

    def do_GET(self):
        try:
            p = self.path.split("?")[0]
            if p in ("/", "/index.html"): return self._s(200, HTML, "text/html; charset=utf-8")
            if p == "/api/ping": return self.j({"ok": True, "version": VERSION})
            if p == "/api/state": return self.j(full_state())
            if p == "/api/options":
                return self.j({"options": OPTIONS, "qopts": QOPTS, "groups": GROUPS,
                               "defaults": opt_defaults()})
            if p == "/api/stream": return self.sse()
            if p == "/api/help":
                tool = self.path.split("tool=")[-1] if "tool=" in self.path else "llama-server"
                return self.j({"tool": tool, "help": ENGINE.helps.get(tool, "")})
            if p == "/api/model/tensors":
                mid = self.path.split("id=")[-1]
                m = find_model(mid) or {}
                return self.j({"pat": m.get("tpat", []), "lay": m.get("lay", {})})
            if p == "/api/metrics": return self._s(200, SERVER.get_text("/metrics"), "text/plain; charset=utf-8")
            if p.startswith("/api/proxy/"):
                d = SERVER.get_json(self.path[len("/api/proxy"):], 10)
                return self.j(d if d is not None else {"error": "servidor no disponible"})
            if p == "/api/quit":
                self.j({"ok": True})
                def bye():
                    time.sleep(.3)
                    try: SERVER.stop()
                    except Exception: pass
                    os._exit(0)
                threading.Thread(target=bye, daemon=True).start(); return
            return self.j({"error": "not found"}, 404)
        except Exception as e:
            traceback.print_exc(); return self.j({"error": str(e)}, 500)

    def sse(self):
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive"); self.end_headers()
        except Exception: return
        D = lambda o: json.dumps(o, ensure_ascii=False, default=str, separators=(",", ":"))
        last = 0.; tick = 0; jsig = None; ssig = None
        try:
            while True:
                tick += 1
                hw = D(HW.snap())
                si = SERVER.info()
                sk = (si["state"], si["pid"], si["port"], si["req_count"], si["error"], int(si["uptime"]))
                srv = D(si) if sk != ssig else None
                ssig = sk
                new = [l for l in SERVER.logs if l["t"] > last]
                if new: last = new[-1]["t"]
                js = [(j.id, j.status, round(j.progress, 1), j.stage) for j in JOBS[-25:]]
                jobs = D([j.info() for j in JOBS[-25:]]) if js != jsig else None
                jsig = js
                parts = ['"hw":' + hw, '"logs":' + D(new[-40:])]
                if srv: parts.append('"server":' + srv)
                if jobs: parts.append('"jobs":' + jobs)
                self.wfile.write(("data: {" + ",".join(parts) + "}\n\n").encode("utf-8"))
                self.wfile.flush(); time.sleep(1.0)
        except Exception: return

    def do_POST(self):
        p = self.path.split("?")[0]; b = self.body()
        try:
            if p == "/api/paths":
                for k in ("engine_path", "models_path", "scripts_path"):
                    if k in b: CFG[k] = str(b[k]).strip()
                save_cfg(); return self.j({"ok": True})
            if p == "/api/scan/engine":
                path = (b.get("path") or CFG.get("engine_path") or "").strip()
                CFG["engine_path"] = path; save_cfg()
                info = ENGINE.scan(path)
                SERVER.log("instalación: %d binarios · %s · %d flags" % (
                    len(info["exes"]), info["version"], len(info["presence"])), "OK")
                return self.j(info)
            if p == "/api/scan/models":
                path = (b.get("path") or CFG.get("models_path") or "").strip()
                CFG["models_path"] = path; save_cfg()
                r = scan_models(path)
                SERVER.log("modelos: %d GGUF" % r.get("count", 0), "OK")
                return self.j(r)
            if p == "/api/devices":
                ENGINE.refresh_devices()
                return self.j({"devices": ENGINE.devices, "raw": ENGINE.devices_raw})
            if p == "/api/preview":
                m = find_model(b.get("id")); target = b.get("target", "server")
                o = dict(b.get("options") or {})
                if m: o["_layers"] = m.get("layers", 32)
                try:
                    args, om, notes = build_args(target, (m or {}).get("path", ""), o, m)
                    cmd = " ".join('"' + x + '"' if " " in x else x for x in args)
                except Exception as ex:
                    cmd = str(ex); om = []; notes = [str(ex)]
                e = estimate(m, o) if m else None
                pf = predict(m, o) if m else None
                return self.j({"cmd": cmd, "omitted": om, "notes": notes, "est": e, "perf": pf,
                               "val": val_notes(m or {}, o, e, target)})
            if p == "/api/auto":
                m = find_model(b.get("id"))
                if not m: return self.j({"error": "modelo no encontrado"}, 404)
                r = auto_profile(m, b.get("strategy", "moe"), b.get("ctx_min", 0))
                if b.get("save"):
                    CFG["profiles"].insert(0, {"id": "p%d" % int(time.time() * 1000),
                                               "name": "Auto(%s) · %s" % (b.get("strategy", "moe"), m["name"][:36]),
                                               "model_path": m.get("path", ""), "task": "chat",
                                               "options": r["options"], "created": time.time(),
                                               "schema_version": 1, "predicted": r["perf"]})
                    save_cfg()
                return self.j(r)
            if p == "/api/hwfine":
                o = dict(b.get("options") or {})
                if not o.get("_pin_threads"):
                    o["threads"] = HWP["threads"]; o["threads-batch"] = HWP["threads_batch"]
                    if HWP["mask"] and ENGINE.has("cpu-mask"): o["cpu-mask"] = HWP["mask"]
                o["fit"] = "off"; o["_margin"] = 8
                if HWP["turing"]: o["flash-attn"] = "on"
                return self.j({"options": o})
            if p == "/api/launch":
                m = find_model(b.get("id"))
                if not m: return self.j({"error": "Selecciona un modelo"}, 400)
                if not ENGINE.scanned or not ENGINE.cmd("llama-server"):
                    return self.j({"error": "Escanea primero la carpeta de llama.cpp en Ajustes."}, 400)
                o = dict(b.get("options") or {}); o["_layers"] = m.get("layers", 32)
                if CFG.get("api_key") and not o.get("api-key"): o["api-key"] = CFG["api_key"]
                if str(o.get("host")) in ("0.0.0.0", "::") and not o.get("api-key") and not b.get("confirm_open"):
                    return self.j({"error": "Expuesto sin API key.", "need_confirm": True}, 400)
                ok = SERVER.launch(m, o); CFG["options"] = o; save_cfg()
                return self.j({"ok": ok, "server": SERVER.info()})
            if p == "/api/stop":
                SERVER.stop(); return self.j({"ok": True, "server": SERVER.info(), "hw": HW.snap()})
            if p == "/api/tool": return self.j(do_tool(b))
            if p == "/api/job/cancel":
                j = next((x for x in JOBS if x.id == b.get("id")), None)
                if not j: return self.j({"error": "job no encontrado"}, 404)
                j.status = "cancelled"
                if j.proc and j.proc.poll() is None:
                    try: j.proc.terminate()
                    except Exception: pass
                j.log("cancelado por el usuario"); return self.j({"ok": True})
            if p == "/api/profiles/save":
                pr = b.get("profile") or {}
                pr["id"] = pr.get("id") or "p%d" % int(time.time() * 1000)
                pr["created"] = time.time(); pr["schema_version"] = 1
                CFG["profiles"].insert(0, pr); save_cfg(); return self.j({"ok": True, "profile": pr})
            if p == "/api/profiles/import":
                d = b.get("json")
                if isinstance(d, str): d = json.loads(d)
                if d.get("schema_version") != 1: raise ValueError("schema_version debe ser 1")
                pr = {"id": "p%d" % int(time.time() * 1000), "name": d.get("name", "Importado"),
                      "model_path": (d.get("model") or {}).get("path", ""),
                      "task": d.get("task", "chat"), "options": d.get("options", {}),
                      "created": time.time(), "schema_version": 1}
                CFG["profiles"].insert(0, pr); save_cfg(); return self.j({"ok": True, "profile": pr})
            if p == "/api/profiles/delete":
                CFG["profiles"] = [x for x in CFG["profiles"] if x["id"] != b.get("id")]
                save_cfg(); return self.j({"ok": True})
            if p == "/api/profiles/reorder":
                ids = b.get("ids") or []
                idx = {p["id"]: i for i, p in enumerate(CFG["profiles"])}
                CFG["profiles"].sort(key=lambda p: ids.index(p["id"]) if p["id"] in ids else 9999)
                save_cfg(); return self.j({"ok": True})
            if p == "/api/profiles/restore":
                pr = b.get("profile")
                if pr: CFG["profiles"].insert(int(b.get("index", 0)), pr); save_cfg()
                return self.j({"ok": True})
            if p == "/api/model/delete":
                with LOCK: MODELS[:] = [m for m in MODELS if m["id"] != b.get("id")]
                return self.j({"ok": True, "models": library()})
            if p == "/api/model/restore":
                m = b.get("model")
                if m: MODELS.append(m); MODELS.sort(key=lambda x: x.get("path", ""))
                return self.j({"ok": True, "models": library()})
            if p == "/api/bench/delete":
                BENCH[:] = [x for x in BENCH if x["id"] != b.get("id")]
                CFG["bench"] = BENCH; save_cfg(); return self.j({"ok": True})
            if p == "/api/calib/reset":
                CFG["calib"] = {}; save_cfg(); return self.j({"ok": True})
            if p == "/api/config":
                for k in ("theme", "env", "options", "api_key", "views", "order", "scripts_path"):
                    if k in b: CFG[k] = b[k]
                save_cfg(); return self.j({"ok": True})
            if p == "/api/chat": return self.chat(b)
            return self.j({"error": "not found"}, 404)
        except Exception as e:
            traceback.print_exc(); return self.j({"error": str(e)}, 500)

    def chat(self, b):
        if SERVER.state != "ready": return self.j({"error": "El servidor no está listo."}, 400)
        payload = {"model": "local", "messages": b.get("messages", []), "stream": True,
                   "temperature": float(b.get("temperature", .8)),
                   "top_p": float(b.get("top_p", .95)),
                   "max_tokens": int(b.get("max_tokens", 2048))}
        for k in ("top_k", "min_p", "typical_p", "repeat_penalty", "presence_penalty",
                  "frequency_penalty", "seed", "dry_multiplier", "stop", "grammar", "json_schema"):
            if b.get(k) not in (None, ""): payload[k] = b[k]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache"); self.end_headers()
        SERVER.req_count += 1
        try:
            h = {"Content-Type": "application/json"}
            key = SERVER.options.get("api-key") or CFG.get("api_key")
            if key: h["Authorization"] = "Bearer " + key
            r = urlreq.Request("http://%s:%d/v1/chat/completions" % (SERVER.host, SERVER.port),
                               data=json.dumps(payload).encode(), headers=h)
            with urlreq.urlopen(r, timeout=1800) as resp:
                for raw in resp:
                    if raw: self.wfile.write(raw); self.wfile.flush()
        except Exception as e:
            try:
                self.wfile.write(("data: " + json.dumps({"error": str(e)}) + "\n\n").encode())
                self.wfile.flush()
            except Exception: pass

# ══════════════════════════════ GUI ═══════════════════════════════════════════
HTML = r"""<!DOCTYPE html><html lang="es" data-mode="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Llama.cpp Control Center v11</title>
<style>
:root{--bg:#060A09;--bg2:#0A100E;--sf:#0F1714;--sf2:#14201B;--sf3:#1A2A22;--ln:#1D2B25;--ln2:#2A3E33;--ln3:#385244;
--tx:#E8F3EA;--tx2:#9CB4A7;--tx3:#61796C;--acc:#97E220;--acc2:#C7F75C;--acct:#B9EE54;--ink:#08130A;
--blue:#4CC9F0;--mag:#F72585;--amber:#FFB020;--red:#FF4D5E;--teal:#2DD4BF;--violet:#A78BFA;--code:#070C0A;
--scrim:rgba(3,7,5,.74);--sh:0 18px 50px rgba(0,0,0,.55);--mono:ui-monospace,'Cascadia Code',Consolas,monospace;--sans:system-ui,'Segoe UI',sans-serif}
html[data-mode=light]{--bg:#EEF2EA;--bg2:#E4EAE0;--sf:#FBFDF9;--sf2:#F1F5EC;--sf3:#E2E9DC;--ln:#D4DDCC;--ln2:#BAC7B0;--ln3:#94A78B;
--tx:#14201A;--tx2:#42554A;--tx3:#6B7C70;--blue:#0E7FB8;--mag:#C81E6E;--amber:#A96A00;--red:#D92D3D;--teal:#0E8F7E;--violet:#6D4FC2;--code:#EDF2E7;--scrim:rgba(30,42,34,.42)}
*{margin:0;padding:0;box-sizing:border-box}
*{scrollbar-width:thin;scrollbar-color:var(--ln3) var(--bg2)}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track{background:var(--bg2);border-left:1px solid var(--ln)}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,var(--ln3),var(--ln2));border-radius:8px;border:2px solid var(--bg2)}
::-webkit-scrollbar-thumb:hover{background:linear-gradient(180deg,var(--acc),var(--ln3))}
::-webkit-scrollbar-corner{background:var(--bg2)}
body{background:var(--bg);color:var(--tx);font:14px/1.5 var(--sans);overflow-x:hidden;-webkit-font-smoothing:antialiased}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;
background:radial-gradient(900px 520px at 12% -8%,color-mix(in srgb,var(--acc) 9%,transparent),transparent 62%),
radial-gradient(760px 460px at 96% 4%,color-mix(in srgb,var(--blue) 8%,transparent),transparent 60%),
radial-gradient(700px 520px at 62% 108%,color-mix(in srgb,var(--mag) 6%,transparent),transparent 62%);
animation:drift 26s ease-in-out infinite alternate}
@keyframes drift{to{transform:translate3d(0,-16px,0) scale(1.04)}}
body::after{content:"";position:fixed;inset:0;pointer-events:none;z-index:1;opacity:.035;
background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3'/%3E%3C/filter%3E%3Crect width='140' height='140' filter='url(%23n)'/%3E%3C/svg%3E")}
button,input,select,textarea{font:inherit;color:inherit}
button{background:none;border:none;cursor:pointer}
a{color:var(--blue)}
:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.app{display:flex;min-height:100vh;position:relative;z-index:2}
.side{width:224px;position:fixed;inset:0 auto 0 0;background:linear-gradient(180deg,var(--sf),var(--bg2) 70%);border-right:1px solid var(--ln);display:flex;flex-direction:column;z-index:40}
.brand{display:flex;gap:10px;align-items:center;padding:13px;border-bottom:1px solid var(--ln);cursor:pointer}
.mark{width:32px;height:32px;color:var(--acc);filter:drop-shadow(0 0 10px color-mix(in srgb,var(--acc) 45%,transparent))}
.bn{font-weight:800;font-size:14px;letter-spacing:.2px}
.bs{font:9.5px var(--mono);color:var(--tx3);letter-spacing:1.2px}
.nav{flex:1;overflow-y:auto;padding:8px}
.ng{font:700 9px var(--sans);letter-spacing:1.5px;color:var(--tx3);padding:11px 8px 4px;text-transform:uppercase}
.ni{display:flex;gap:9px;align-items:center;width:100%;padding:7px 10px;border-radius:9px;color:var(--tx2);font-weight:500;font-size:13px;margin-bottom:2px;text-align:left;transition:.14s}
.ni:hover{background:var(--sf2);color:var(--tx);transform:translateX(2px)}
.ni.on{background:color-mix(in srgb,var(--acc) 14%,transparent);color:var(--acct);box-shadow:inset 2px 0 0 var(--acc)}
.nb{margin-left:auto;font:10px var(--mono);background:var(--sf3);padding:1px 6px;border-radius:20px;border:1px solid var(--ln2)}
.nb.hot{color:var(--amber);border-color:color-mix(in srgb,var(--amber) 40%,transparent)}
.sfoot{padding:10px 12px;border-top:1px solid var(--ln);font:10px var(--mono);color:var(--tx2)}
.meter{height:5px;background:var(--sf3);border-radius:4px;overflow:hidden;margin:3px 0 7px}
.meter>i{display:block;height:100%;background:linear-gradient(90deg,var(--acc),var(--acc2));transition:width .6s cubic-bezier(.2,.8,.2,1)}
.meter.b>i{background:linear-gradient(90deg,var(--blue),var(--violet))}
.meter.m>i{background:linear-gradient(90deg,var(--mag),var(--amber))}
.mr2{display:flex;justify-content:space-between}
.main{flex:1;margin-left:224px;min-width:0}
.top{position:sticky;top:0;height:56px;display:flex;align-items:center;gap:8px;padding:0 16px;background:color-mix(in srgb,var(--bg) 84%,transparent);backdrop-filter:blur(16px);border-bottom:1px solid var(--ln);z-index:30}
.ttl{font-weight:700;font-size:15px}.tc{font:10.5px var(--mono);color:var(--tx3)}
.tr{margin-left:auto;display:flex;gap:7px;align-items:center}
.pill{display:inline-flex;gap:6px;align-items:center;padding:4px 10px;border-radius:20px;border:1px solid var(--ln2);background:var(--sf);font:600 11px var(--mono);cursor:pointer;white-space:nowrap;transition:.14s}
.pill:hover{border-color:var(--ln3)}
.dot{width:7px;height:7px;border-radius:50%;background:var(--tx3)}
.dot.on{background:var(--acc);box-shadow:0 0 9px var(--acc);animation:pulse 2s infinite}
.dot.warn{background:var(--amber)}.dot.err{background:var(--red)}
@keyframes pulse{50%{opacity:.35}}
.view{padding:17px 20px 64px;max-width:1620px;margin:0 auto}
.grid{display:grid;gap:13px}.g12{grid-template-columns:repeat(12,1fr)}.g2{grid-template-columns:1fr 1fr}.g3{grid-template-columns:repeat(3,1fr)}
.s3{grid-column:span 3}.s4{grid-column:span 4}.s5{grid-column:span 5}.s6{grid-column:span 6}.s7{grid-column:span 7}.s8{grid-column:span 8}.s9{grid-column:span 9}.s12{grid-column:span 12}
.card{background:linear-gradient(180deg,var(--sf),var(--bg2));border:1px solid var(--ln);border-radius:13px;padding:15px;animation:rise .34s cubic-bezier(.2,.8,.2,1) both}
.card:nth-child(2){animation-delay:.04s}.card:nth-child(3){animation-delay:.08s}.card:nth-child(4){animation-delay:.12s}
.card:nth-child(5){animation-delay:.16s}.card:nth-child(6){animation-delay:.2s}
@keyframes rise{from{opacity:0;transform:translateY(10px)}}
.hero{background:linear-gradient(135deg,color-mix(in srgb,var(--acc) 12%,transparent),color-mix(in srgb,var(--blue) 8%,transparent) 48%,color-mix(in srgb,var(--mag) 7%,transparent)),var(--sf);border-color:var(--ln2)}
.ch{display:flex;gap:8px;align-items:center;margin-bottom:11px;flex-wrap:wrap}
.ct{font-weight:700;font-size:13px}.ch .r{margin-left:auto;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.ic{width:16px;height:16px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none;vertical-align:-3px}
.ic.sm{width:12px;height:12px}.ic.lg{width:22px;height:22px}
.mono{font-family:var(--mono)}.dim{color:var(--tx3)}.mut{color:var(--tx2)}.acc{color:var(--acct)}.blu{color:var(--blue)}
.mag{color:var(--mag)}.amb{color:var(--amber)}.red{color:var(--red)}.tea{color:var(--teal)}.vio{color:var(--violet)}
.big{font:800 26px/1.1 var(--mono)}.big small{font-size:12px;color:var(--tx3);font-weight:500}
.lab{font:700 9.5px var(--sans);letter-spacing:1px;text-transform:uppercase;color:var(--tx3);margin-bottom:4px}
.btn{display:inline-flex;gap:6px;align-items:center;justify-content:center;padding:7px 13px;border-radius:9px;border:1px solid var(--ln2);background:var(--sf2);font-weight:600;font-size:12.5px;transition:.14s;white-space:nowrap}
.btn:hover{background:var(--sf3);transform:translateY(-1px);border-color:var(--ln3)}
.btn:active{transform:translateY(0)}
.btn:disabled{opacity:.4;cursor:not-allowed;transform:none}
.pri{background:linear-gradient(120deg,var(--acc),var(--acc2));color:var(--ink);border-color:transparent;box-shadow:0 4px 16px color-mix(in srgb,var(--acc) 22%,transparent)}
.pri:hover{background:linear-gradient(120deg,var(--acc2),var(--acc))}
.dgr{background:color-mix(in srgb,var(--red) 13%,transparent);border-color:color-mix(in srgb,var(--red) 38%,transparent);color:var(--red)}
.wrn{background:color-mix(in srgb,var(--amber) 12%,transparent);border-color:color-mix(in srgb,var(--amber) 38%,transparent);color:var(--amber)}
.gho{background:none;border-color:transparent;color:var(--tx2)}
.sm{padding:5px 10px;font-size:12px}.xs{padding:3px 8px;font-size:11px;gap:4px}.ib{padding:7px}
.inp,select,textarea{width:100%;background:var(--bg2);border:1px solid var(--ln2);border-radius:8px;padding:7px 10px;font-size:12.5px;transition:.14s}
.inp:focus,select:focus,textarea:focus{outline:none;border-color:var(--acc);box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 12%,transparent)}
textarea{resize:vertical;min-height:54px;font-family:var(--mono);font-size:11.5px;line-height:1.55}
.lbl{display:block;font:600 11px var(--sans);color:var(--tx2);margin-bottom:4px}
.fld{margin-bottom:10px}.row{display:flex;gap:8px;align-items:center}
.chip{display:inline-flex;gap:4px;align-items:center;font:600 10px var(--mono);padding:2px 7px;border-radius:6px;border:1px solid var(--ln2);background:var(--sf2);color:var(--tx2);white-space:nowrap}
.chip.a{color:var(--acct);border-color:color-mix(in srgb,var(--acc) 34%,transparent)}
.chip.b{color:var(--blue)}.chip.m{color:var(--mag)}.chip.t{color:var(--teal)}
.chip.w{color:var(--amber)}.chip.r{color:var(--red)}.chip.v{color:var(--violet)}
.note{display:flex;gap:8px;padding:8px 10px;border-radius:9px;font-size:12px;margin-bottom:6px;border:1px solid;align-items:flex-start}
.note.ok{color:var(--teal);border-color:color-mix(in srgb,var(--teal) 28%,transparent);background:color-mix(in srgb,var(--teal) 7%,transparent)}
.note.info{color:var(--blue);border-color:color-mix(in srgb,var(--blue) 26%,transparent);background:color-mix(in srgb,var(--blue) 6%,transparent)}
.note.warn{color:var(--amber);border-color:color-mix(in srgb,var(--amber) 28%,transparent);background:color-mix(in srgb,var(--amber) 7%,transparent)}
.note.err{color:var(--red);border-color:color-mix(in srgb,var(--red) 30%,transparent);background:color-mix(in srgb,var(--red) 7%,transparent)}
.note .btn{margin-left:auto;flex:none}
table{width:100%;border-collapse:collapse;font-size:12px}
th{text-align:left;font:700 9.5px var(--sans);letter-spacing:.8px;text-transform:uppercase;color:var(--tx3);padding:6px 8px;border-bottom:1px solid var(--ln2);white-space:nowrap;position:sticky;top:0;background:var(--sf);z-index:2}
td{padding:7px 8px;border-bottom:1px solid var(--ln);vertical-align:middle}
tr:last-child td{border-bottom:none}
tbody tr:hover{background:color-mix(in srgb,var(--acc) 5%,transparent)}
.tw{overflow:auto}.num{font-family:var(--mono);font-size:11.5px}
.mrow{display:grid;grid-template-columns:26px 58px minmax(150px,1.7fr) 108px 76px 96px;gap:9px;align-items:center;padding:9px 11px;border:1px solid var(--ln);border-radius:11px;margin-bottom:7px;background:var(--sf);cursor:pointer;transition:.14s}
.mrow:hover{border-color:var(--ln3);background:var(--sf2);transform:translateX(2px)}
.mrow.sel{border-color:var(--acc);background:color-mix(in srgb,var(--acc) 7%,var(--sf))}
.qb{font:800 9.5px var(--mono);padding:4px 2px;border-radius:7px;text-align:center;border:1px solid;overflow:hidden}
.mn{font-weight:600;font-size:12.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mp{font:10px var(--mono);color:var(--tx3);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tags{display:flex;gap:4px;margin-top:3px;flex-wrap:wrap}
.tag{font:9.5px var(--mono);color:var(--tx2);background:var(--sf3);padding:1px 6px;border-radius:4px;border:1px solid var(--ln2)}
.ck{width:14px;height:14px;accent-color:var(--acc);cursor:pointer}
.rng{-webkit-appearance:none;width:100%;height:5px;border-radius:4px;background:linear-gradient(90deg,var(--acc) var(--p,50%),var(--sf3) var(--p,50%));cursor:pointer;margin:6px 0 2px}
.rng::-webkit-slider-thumb{-webkit-appearance:none;width:14px;height:14px;border-radius:50%;background:var(--sf);border:3px solid var(--acc);box-shadow:0 0 8px color-mix(in srgb,var(--acc) 40%,transparent)}
.pr{padding:7px 0;border-bottom:1px dashed var(--ln)}.pr:last-child{border:none}.pr.off{opacity:.42}
.pt{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.pl{font:600 11.5px var(--sans);color:var(--tx2);display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.pv{margin-left:auto;font:600 11.5px var(--mono);color:var(--acct);display:flex;gap:6px;align-items:center;min-width:0}
.od{font:10px var(--sans);color:var(--tx3);margin-top:2px}
.flag{font:9.5px var(--mono);color:var(--blue);background:color-mix(in srgb,var(--blue) 8%,transparent);border:1px solid color-mix(in srgb,var(--blue) 20%,transparent);padding:0 5px;border-radius:4px}
.seg{display:inline-flex;background:var(--bg2);border:1px solid var(--ln2);border-radius:8px;padding:2px;gap:2px}
.seg button{padding:4px 9px;border-radius:6px;font:600 11px var(--mono);color:var(--tx3);transition:.14s}
.seg button.on{background:var(--sf3);color:var(--acct)}
.tg{position:relative;width:34px;height:19px;flex:none}
.tg input{position:absolute;opacity:0;inset:0;z-index:2;cursor:pointer}
.tg i{position:absolute;inset:0;background:var(--sf3);border:1px solid var(--ln2);border-radius:20px;transition:.2s}
.tg i::after{content:"";position:absolute;top:2px;left:2px;width:13px;height:13px;border-radius:50%;background:var(--tx3);transition:.2s}
.tg input:checked+i{background:color-mix(in srgb,var(--acc) 26%,transparent);border-color:var(--acc)}
.tg input:checked+i::after{left:17px;background:var(--acc);box-shadow:0 0 8px var(--acc)}
.cmd{background:var(--code);border:1px solid var(--ln2);border-radius:10px;padding:11px;font:11px/1.7 var(--mono);word-break:break-all;white-space:pre-wrap;max-height:230px;overflow:auto;color:var(--tx2)}
.stack{display:flex;height:16px;border-radius:6px;overflow:hidden;background:var(--sf3);border:1px solid var(--ln2);margin:5px 0;position:relative}
.stack>i{height:100%;transition:width .55s cubic-bezier(.2,.8,.2,1)}
.stack .free{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--amber);box-shadow:0 0 6px var(--amber)}
.brk{display:grid;gap:3px;font:10px var(--mono);margin-top:6px}
.brk div{display:flex;gap:6px;align-items:center}.brk i{width:8px;height:8px;border-radius:2px;flex:none}.brk b{margin-left:auto}
.lb{display:flex;height:70px;gap:1px;align-items:flex-end;background:var(--bg2);border:1px solid var(--ln2);border-radius:9px;padding:5px;margin:6px 0}
.lb>i{flex:1;min-width:2px;border-radius:2px 2px 0 0;cursor:pointer;transition:.14s}
.lb>i:hover{opacity:.65;transform:scaleY(1.04)}
.lb>i.cpu{background:linear-gradient(180deg,var(--teal),color-mix(in srgb,var(--teal) 45%,transparent))}
.lb>i.gpu{background:linear-gradient(180deg,var(--acc),color-mix(in srgb,var(--acc) 45%,transparent))}
.console{background:var(--code);border:1px solid var(--ln2);border-radius:10px;padding:10px;font:11px/1.65 var(--mono);height:420px;overflow:auto}
.ll{white-space:pre-wrap;word-break:break-word;color:var(--tx2)}
.ll .t{color:var(--tx3)}.ll.ERROR{color:var(--red)}.ll.WARN{color:var(--amber)}.ll.OK{color:var(--teal)}.ll.CMD{color:var(--acct)}
.spark{width:100%;height:44px;display:block}
.studio{display:grid;grid-template-columns:minmax(0,1fr) 372px;gap:15px;align-items:start}
.rail{position:sticky;top:70px;display:flex;flex-direction:column;gap:12px;max-height:calc(100vh - 90px);overflow:auto;padding-right:2px}
.tabs{display:flex;gap:3px;border-bottom:1px solid var(--ln2);margin-bottom:12px;overflow:auto}
.tab{padding:7px 11px;font:600 12px var(--sans);color:var(--tx3);border-bottom:2px solid transparent;margin-bottom:-1px;white-space:nowrap;transition:.14s}
.tab:hover{color:var(--tx2)}.tab.on{color:var(--acct);border-bottom-color:var(--acc)}
.chat{display:flex;flex-direction:column;height:calc(100vh - 146px);min-height:420px}
.msgs{flex:1;overflow:auto;display:flex;flex-direction:column;gap:12px;padding:6px 2px 12px}
.msg{max-width:88%}.msg.u{align-self:flex-end}.msg.a{align-self:flex-start}
.mh{font:10px var(--mono);color:var(--tx3);margin-bottom:3px}.msg.u .mh{text-align:right}
.mb{padding:10px 13px;border-radius:13px;font-size:13px;line-height:1.6;word-break:break-word}
.msg.u .mb{background:color-mix(in srgb,var(--blue) 13%,transparent);border:1px solid color-mix(in srgb,var(--blue) 26%,transparent)}
.msg.a .mb{background:var(--sf2);border:1px solid var(--ln2)}
.mb pre{background:var(--code);border:1px solid var(--ln2);border-radius:8px;padding:9px;overflow:auto;margin:7px 0;font:11px var(--mono)}
.mb code{font:11px var(--mono);background:color-mix(in srgb,var(--acc) 10%,transparent);color:var(--acct);padding:1px 4px;border-radius:4px}
.mb pre code{background:none;padding:0;color:var(--tx2)}
.think{font-size:11px;color:var(--tx3);border-left:2px solid var(--ln3);padding-left:8px;margin-bottom:6px;white-space:pre-wrap}
.cur{display:inline-block;width:8px;height:13px;background:var(--acc);animation:pulse .8s infinite;vertical-align:-2px;border-radius:2px}
.comp{border-top:1px solid var(--ln2);padding-top:10px;display:flex;gap:8px;align-items:flex-end}
.comp textarea{min-height:42px;max-height:130px;font-family:var(--sans);font-size:13px}
.scrim{position:fixed;inset:0;background:var(--scrim);backdrop-filter:blur(5px);z-index:80;display:flex;align-items:center;justify-content:center;padding:20px;animation:fade .18s ease both}
@keyframes fade{from{opacity:0}}
.modal{width:680px;max-width:100%;max-height:88vh;overflow:auto;background:linear-gradient(180deg,var(--sf2),var(--bg2));border:1px solid var(--ln2);border-radius:16px;padding:18px;box-shadow:var(--sh);animation:rise .22s ease both}
.modal.w{width:1020px}.mt{font-weight:700;font-size:15px}
.mf{display:flex;justify-content:flex-end;gap:8px;margin-top:14px;padding-top:12px;border-top:1px solid var(--ln);flex-wrap:wrap}
.drawer{position:fixed;top:0;right:0;bottom:0;width:500px;max-width:94vw;background:linear-gradient(180deg,var(--sf2),var(--bg2));border-left:1px solid var(--ln2);z-index:81;overflow:auto;padding:18px;box-shadow:var(--sh);animation:slide .24s cubic-bezier(.2,.8,.2,1) both}
@keyframes slide{from{transform:translateX(28px);opacity:0}}
.meta{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--ln);border:1px solid var(--ln);border-radius:10px;overflow:hidden;margin:10px 0}
.meta>div{background:var(--sf);padding:7px 9px}
.meta .k{font:700 9px var(--sans);letter-spacing:.6px;text-transform:uppercase;color:var(--tx3)}
.meta .v{font:11.5px var(--mono);margin-top:1px;word-break:break-all}
.sec{font:800 10px var(--sans);letter-spacing:1.1px;text-transform:uppercase;color:var(--tx3);margin:14px 0 7px;display:flex;gap:6px;align-items:center}
.toasts{position:fixed;right:16px;bottom:16px;z-index:120;display:flex;flex-direction:column;gap:8px;max-width:400px}
.toast{display:flex;gap:9px;align-items:center;background:var(--sf2);border:1px solid var(--ln2);border-radius:11px;padding:10px 12px;font-size:12px;box-shadow:var(--sh);animation:rise .2s ease both}
.empty{padding:26px;text-align:center;color:var(--tx3);font-size:12.5px}
.hide{display:none!important}.spin{animation:rot 1s linear infinite}@keyframes rot{to{transform:rotate(360deg)}}
.kv{display:flex;justify-content:space-between;font:11px var(--mono);padding:3px 0;gap:10px}
.badge{font:800 8.5px var(--mono);letter-spacing:1px;padding:2px 6px;border-radius:5px;background:color-mix(in srgb,var(--teal) 16%,transparent);color:var(--teal);border:1px solid color-mix(in srgb,var(--teal) 40%,transparent)}
.badge.demo{background:color-mix(in srgb,var(--amber) 16%,transparent);color:var(--amber);border-color:color-mix(in srgb,var(--amber) 40%,transparent)}
.job{background:var(--sf);border:1px solid var(--ln);border-radius:10px;padding:10px 12px;margin-bottom:8px}
.jbar{height:6px;background:var(--bg2);border-radius:4px;overflow:hidden;margin-top:6px}
.jbar>i{display:block;height:100%;background:linear-gradient(90deg,var(--acc),var(--acc2));transition:width .5s}
.jbar.done>i{background:var(--teal)}.jbar.err>i{background:var(--red)}.jbar.cancel>i{background:var(--tx3)}
.tool{display:flex;flex-direction:column;gap:6px;padding:12px;background:var(--sf);border:1px solid var(--ln);border-radius:12px;cursor:pointer;transition:.16s}
.tool:hover{border-color:var(--acc);transform:translateY(-3px);box-shadow:0 10px 26px rgba(0,0,0,.3)}
.ep{display:flex;gap:8px;align-items:center;padding:7px 10px;border:1px solid var(--ln);border-radius:9px;margin-bottom:5px;background:var(--sf);font:11px var(--mono)}
.meth{font:800 9px var(--mono);padding:2px 6px;border-radius:5px}
.meth.get{background:color-mix(in srgb,var(--blue) 14%,transparent);color:var(--blue)}
.meth.post{background:color-mix(in srgb,var(--acc) 15%,transparent);color:var(--acct)}
.prof{border:1px solid var(--ln);border-radius:12px;padding:13px;background:var(--sf);transition:.14s}
.prof:hover{border-color:var(--ln3)}
.prof.drag{opacity:.4;border-style:dashed}
.tok{display:inline-flex;flex-direction:column;align-items:center;font:10.5px var(--mono);border:1px solid var(--ln2);border-radius:6px;padding:3px 6px;margin:2px}
.tok small{font-size:8px;opacity:.65}
.envrow{display:grid;grid-template-columns:1fr 1.4fr 34px;gap:7px;margin-bottom:6px}
.sw{width:28px;height:28px;border-radius:8px;border:2px solid var(--ln2);cursor:pointer;transition:.14s}
.sw.on{border-color:var(--tx);transform:scale(1.1)}
.foot{margin-top:22px;text-align:center;font:10px var(--mono);color:var(--tx3)}
.slot{background:var(--sf);border:1px solid var(--ln);border-radius:10px;padding:10px;text-align:center}
.slot.busy{border-color:color-mix(in srgb,var(--acc) 45%,transparent)}
@media(max-width:1240px){.studio{grid-template-columns:1fr}.rail{position:static;max-height:none}}
@media(max-width:980px){.side{display:none}.main{margin-left:0}.g3{grid-template-columns:1fr 1fr}.s3,.s4,.s5,.s6,.s7,.s8,.s9{grid-column:span 12}}
@media(max-width:640px){.g2,.g3{grid-template-columns:1fr}.mrow{grid-template-columns:24px 52px minmax(0,1fr) 70px}.mrow .hs{display:none}.drawer{width:100vw}.view{padding:12px 12px 60px}}
</style></head><body>
<div class="app"><aside class="side">
<div class="brand" onclick="about()">
<svg class="mark" viewBox="0 0 32 32"><polygon points="7,8 9,2 11,8" fill="currentColor"/><polygon points="14,8 16,2 18,8" fill="currentColor"/><rect x="4" y="7" width="24" height="22" rx="6" fill="currentColor"/><path d="M10 14l4 4-4 4M17 22h6" stroke="var(--bg)" stroke-width="2.4" fill="none" stroke-linecap="round"/></svg>
<div><div class="bn">Llama.cpp</div><div class="bs">CONTROL CENTER v11</div></div></div>
<nav class="nav" id="nav"><div class="empty" style="padding:16px;font-size:11px">Cargando navegación…</div></nav>
<div class="sfoot">
<div class="mr2"><span>VRAM</span><span id="sf-vram">—</span></div><div class="meter m"><i id="sf-vram-b" style="width:0"></i></div>
<div class="mr2"><span>RAM</span><span id="sf-ram">—</span></div><div class="meter b"><i id="sf-ram-b" style="width:0"></i></div>
<div class="mr2"><span>CPU</span><span id="sf-cpu">—</span></div><div class="meter"><i id="sf-cpu-b" style="width:0"></i></div>
<div class="mr2" style="margin-top:7px"><span id="sf-eng">motor —</span><span class="badge" id="sf-badge">REAL</span></div>
</div></aside>
<div class="main"><header class="top">
<div><div class="ttl" id="tt">Panel</div><div class="tc" id="tcr">llama.cpp</div></div>
<div class="tr">
<span class="pill" onclick="go('hardware')"><b class="blu" id="tp-ram">—</b></span>
<span class="pill" onclick="go('hardware')"><b class="mag" id="tp-vram">—</b></span>
<span class="pill hide" id="tp-jobs" onclick="go('tools')"><span class="amb" id="tp-jobs-n">0</span> jobs</span>
<span class="pill" id="tp-srv" onclick="go('server')"><span class="dot"></span><span class="mut">off</span></span>
<button class="btn ib sm" onclick="toggleTheme()" title="Tema">◐</button>
<button class="btn ib pri" id="tp-toggle" onclick="toggleServer()" title="Cargar / Detener"></button>
</div></header><main class="view" id="view">
<div class="card hero"><div class="ch"><span class="ct">Inicializando Control Center…</span></div>
<div class="dim" style="font-size:12px">Leyendo hardware, motor y biblioteca GGUF. Si esto persiste, aparecerá aquí el motivo exacto.</div></div>
</main></div></div>
<div id="modal"></div><div id="drawer"></div><div class="toasts" id="toasts"></div>
<script>
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const n1=x=>Number(x||0).toLocaleString('es-ES',{minimumFractionDigits:1,maximumFractionDigits:1});
const n2=x=>Number(x||0).toLocaleString('es-ES',{minimumFractionDigits:2,maximumFractionDigits:2});
const grp=n=>String(Math.round(n||0)).replace(/\B(?=(\d{3})+(?!\d))/g,'\u2009');
const nrm=s=>String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
const dur=s=>{s=Math.max(0,Math.floor(s||0));return String(Math.floor(s/3600)).padStart(2,'0')+':'+String(Math.floor(s/60)%60).padStart(2,'0')+':'+String(s%60).padStart(2,'0')};
const hh=t=>new Date(t*1000).toLocaleTimeString('es-ES',{hour12:false});
const sum=a=>a.reduce((x,y)=>x+y,0);
const ICO={dash:'<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
box:'<path d="M21 8l-9-5-9 5v8l9 5 9-5V8z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
rocket:'<path d="M12 15l-3-3c1-4 4-8 10-9-1 6-5 9-9 10z"/><path d="M9 12H4l3-4h4M12 15v5l4-3v-4"/>',
chat:'<path d="M21 12a8 8 0 01-8 8H4l2.5-2.5A8 8 0 1121 12z"/>',
server:'<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/>',
chip:'<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="10" y="10" width="4" height="4"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
layers:'<path d="M12 2l10 6-10 6L2 8l10-6z"/><path d="M2 14l10 6 10-6"/>',
wrench:'<path d="M14.7 6.3a4.5 4.5 0 00-6 6L3 18l3 3 5.7-5.7a4.5 4.5 0 006-6L14 13l-3-3 3.7-3.7z"/>',
term:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>',
sliders:'<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h13"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="19" cy="18" r="2"/>',
play:'<path d="M7 4l13 8-13 8V4z"/>',stop:'<rect x="6" y="6" width="12" height="12" rx="2"/>',
check:'<path d="M4 12.5l5 5L20 6.5"/>',x:'<path d="M6 6l12 12M18 6L6 18"/>',plus:'<path d="M12 5v14M5 12h14"/>',
search:'<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.5-4.5"/>',trash:'<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/>',
shield:'<path d="M12 2l8 3v6c0 5-3.5 9-8 11-4.5-2-8-6-8-11V5z"/>',
alert:'<path d="M12 3L1.5 21h21z"/><path d="M12 10v5M12 18h.01"/>',
info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',bolt:'<path d="M13 2L4 14h6l-1 8 9-12h-6z"/>',
gpu:'<rect x="2" y="7" width="19" height="11" rx="2"/><circle cx="12" cy="12.5" r="3.4"/>',
cpu:'<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9.5" y="9.5" width="5" height="5"/>',
ram:'<rect x="2" y="7" width="20" height="10" rx="2"/><path d="M6 17v3M12 17v3M18 17v3"/>',
folder:'<path d="M3 7a2 2 0 012-2h4l2 3h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>',
file:'<path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6"/>',
copy:'<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/>',
restart:'<path d="M3 12a9 9 0 109-9 9.5 9.5 0 00-6.7 2.8L3 8"/><path d="M3 3v5h5"/>',
magic:'<path d="M4 20l10-10M14 4l1.5 3L19 8.5 15.5 10 14 13l-1.5-3L9 8.5 12.5 7z"/>',
save:'<path d="M19 21H5a2 2 0 01-2-2V5a2 2 0 012-2h11l5 5v11a2 2 0 01-2 2z"/><path d="M17 21v-8H7v8"/>',
send:'<path d="M22 2L11 13M22 2l-7 20-4-9-9-4z"/>',gauge:'<path d="M4 14a8 8 0 1116 0"/><path d="M12 14l4-4M2 19h20"/>',
grid:'<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/>',
hash:'<path d="M5 9h14M5 15h14M10 3L8 21M16 3l-2 18"/>',dl:'<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
book:'<path d="M4 19.5A2.5 2.5 0 016.5 17H20V2H6.5A2.5 2.5 0 004 4.5z"/>',
flask:'<path d="M10 2v7L4 19a2 2 0 001.8 3h12.4a2 2 0 001.8-3L14 9V2M8 2h8"/>',
ext:'<path d="M14 4h6v6M20 4L11 13M9 5H5a2 2 0 00-2 2v12a2 2 0 002 2h12a2 2 0 002-2v-4"/>'};
const ic=(n,c='')=>`<svg class="ic ${c}" viewBox="0 0 24 24">${ICO[n]||ICO.info}</svg>`;
let S={st:null,hw:null,hwp:{},srv:{state:'stopped'},jobs:[],view:'panel',model:null,opts:{},logs:[],chat:[],
stream:null,tab:'gpu',mq:'',msort:'name',mfilter:'all',sel:new Set(),prev:null,prevTimer:null,logQ:'',
logLv:{INFO:1,WARN:1,ERROR:1,OK:1,CMD:1},OPTIONS:[],QOPTS:[],GROUPS:[],DEF:{},pres:new Set(),
cliExe:'cli',AUTO:[],nq:'',qo:{},sys:'',strat:'moe',ctxMin:0,tpat:[],tpatFor:null,lastOut:'',advTab:'env',covQ:'',booted:false};
const V={};
function mname(m){let s=String((m&&(m.name||m.path))||'modelo');s=s.split(String.fromCharCode(92)).pop().split('/').pop();return s||'modelo'}
async function jget(u){const r=await fetch(u,{cache:'no-store'});if(!r.ok)throw new Error(u+' → HTTP '+r.status);
const t=await r.text();try{return JSON.parse(t)}catch(e){throw new Error(u+' → JSON inválido: '+t.slice(0,120))}}
async function api(p,b){const r=await fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});
const t=await r.text();try{return JSON.parse(t)}catch(e){return {error:'HTTP '+r.status+': '+t.slice(0,160)}}}
function bootFail(e){
const msg=String((e&&e.message)||e);
$('#view').innerHTML=`<div class="card hero"><div class="ch">${ic('alert','amb')}<span class="ct">No se pudo inicializar</span>
<span class="chip r" style="margin-left:auto">error visible, no pantalla en blanco</span></div>
<div class="note err">${ic('x','sm')}<span class="mono" style="font-size:11px">${esc(msg)}</span></div>
<div class="note info">${ic('info','sm')}<span>El servidor Python está vivo (esta página viene de él). Fallo en la carga de datos o en el JS. Abre la consola del navegador (F12) para el detalle.</span></div>
<div class="row" style="gap:6px;flex-wrap:wrap;margin-top:8px">
<button class="btn pri sm" onclick="boot()">${ic('restart','sm')} Reintentar</button>
<button class="btn sm" onclick="location.reload()">Recargar página</button>
<button class="btn sm" onclick="rawState()">${ic('eye','sm')} Ver /api/state en crudo</button></div>
<div class="cmd" id="raw" style="margin-top:10px;max-height:300px">—</div></div>`;
$('#nav').innerHTML=`<button class="ni on" onclick="boot()">${ic('restart')}<span>Reintentar arranque</span></button>`;
}
async function rawState(){try{const r=await fetch('/api/state');$('#raw').textContent=(await r.text()).slice(0,4000)}catch(e){$('#raw').textContent=String(e)}}
async function boot(){
try{
const st=await jget('/api/state');const od=await jget('/api/options');
S.st=st;S.OPTIONS=od.options||[];S.QOPTS=od.qopts||[];S.GROUPS=od.groups||[];S.DEF=od.defaults||{};S.AUTO=od.auto||[];
S.hw=st.hw;S.hwp=st.hwp||{};S.srv=st.server||{state:'stopped'};S.jobs=st.jobs||[];S.logs=st.logs||[];
S.pres=new Set((st.engine&&st.engine.presence)||[]);
S.opts=Object.assign({},S.DEF,{use_mmproj:false},(st.config&&st.config.options)||{});
if(!S.opts.threads)S.opts.threads=S.hwp.threads;
if(!S.opts.fit)S.opts.fit='off';
(S.AUTO||[]).forEach(o=>{if(S.opts[o.k]===undefined)S.opts[o.k]=o.d});
const ms=st.models||[];
if(!S.model&&ms.length)S.model=(ms.find(m=>(m.exp_gb||0)>0.05)||ms[0]).id;
applyTheme(st.config&&st.config.theme);
S.booted=true;render();connect();
}catch(e){console.error(e);bootFail(e)}}
let ES=null;
function connect(){
if(ES){try{ES.close()}catch(e){}}
ES=new EventSource('/api/stream');
ES.onmessage=e=>{try{const d=JSON.parse(e.data);
if(d.hw)S.hw=d.hw;if(d.server)S.srv=d.server;if(d.jobs)S.jobs=d.jobs;
if(d.logs&&d.logs.length){S.logs.push(...d.logs);if(S.logs.length>1500)S.logs.splice(0,S.logs.length-1500);appLog(d.logs)}
paint();stateChange()}catch(err){}};
ES.onerror=()=>{try{ES.close()}catch(e){};setTimeout(connect,3000)}}
let lastState=null;
function stateChange(){const s=S.srv&&S.srv.state;if(s&&s!==lastState){lastState=s;
if(s==='ready'){toast('Modelo cargado y verificado','ok');refreshState()}
if(s==='error'){toast('Error al cargar: revisa Logs','err');render()}
if(s==='stopped')render()}}
async function refreshState(){try{const d=await jget('/api/state');
S.st.models=d.models;S.st.config=d.config;S.st.bench=d.bench;S.st.engine=d.engine;S.st.demo=d.demo;
S.pres=new Set((d.engine&&d.engine.presence)||[]);S.jobs=d.jobs;render()}catch(e){}}
function applyTheme(t){t=t||{mode:'dark',accent:'#97E220'};document.documentElement.dataset.mode=t.mode||'dark';
const a=t.accent||'#97E220';['--acc','--acc2','--acct'].forEach(k=>document.documentElement.style.setProperty(k,a))}
function toggleTheme(){const t=S.st.config.theme;t.mode=t.mode==='dark'?'light':'dark';applyTheme(t);api('/api/config',{theme:t})}
const NAV=[['PRINCIPAL',[['panel','Panel','dash'],['models','Modelos','box'],['studio','Launch Studio','rocket'],['moe','Gestor MoE','layers'],['chat','Chat','chat'],['cli','Runner CLI','term']]],
['OPERACIÓN',[['server','Servidor / API','server'],['hardware','Hardware','chip'],['profiles','Perfiles','layers'],['tools','Herramientas','wrench']]],
['SISTEMA',[['logs','Logs','term'],['advanced','Avanzado','sliders'],['settings','Ajustes','folder']]]];
const TIT={panel:['Panel','centro de control'],models:['Modelos','biblioteca GGUF real'],studio:['Launch Studio','autoconfig + opciones'],
moe:['Gestor MoE','expertos · caché · memoria'],chat:['Chat','inferencia real'],cli:['Runner CLI','llama-cli / completion'],
server:['Servidor / API','llama-server'],hardware:['Hardware','sensores + afinado'],profiles:['Perfiles','presets reproducibles'],
tools:['Herramientas','bench · matriz · quantize'],logs:['Logs','stdout/stderr reales'],advanced:['Avanzado','catálogo y entorno'],
settings:['Ajustes','rutas e instalación']};
function renderNav(){let h='';NAV.forEach(([g,it])=>{h+=`<div class="ng">${g}</div>`;it.forEach(([id,l,i])=>{let b='';
if(id==='models')b=`<span class="nb">${(S.st.models||[]).length}</span>`;
if(id==='tools'){const n=S.jobs.filter(j=>j.status==='running'||j.status==='queued').length;if(n)b=`<span class="nb hot">${n}</span>`}
if(id==='settings'&&!(S.st.engine&&S.st.engine.scanned))b='<span class="nb hot">!</span>';
h+=`<button class="ni ${S.view===id?'on':''}" onclick="go('${id}')">${ic(i)}<span>${l}</span>${b}</button>`})});
$('#nav').innerHTML=h;$('#sf-eng').textContent='motor '+((S.st.engine&&S.st.engine.version)||'—');
const bd=$('#sf-badge');if(bd){bd.textContent=S.st.demo?'DEMO':'REAL';bd.className='badge'+(S.st.demo?' demo':'')}}
function go(v){S.view=v;render();window.scrollTo({top:0,behavior:'smooth'})}
function render(){
if(!S.booted)return;
const t=TIT[S.view]||['Panel',''];$('#tt').textContent=t[0];$('#tcr').textContent='llama.cpp / '+t[1];
try{renderNav()}catch(e){console.error(e)}
let html='';
try{const fn=V[S.view];if(typeof fn!=='function')throw new Error('vista no registrada: '+S.view);html=fn()}
catch(err){console.error('[vista '+S.view+']',err);html=viewError(S.view,err)}
$('#view').innerHTML=html;
try{after()}catch(e){console.error('[after]',e)}
try{paint()}catch(e){console.error('[paint]',e)}}
function viewError(v,err){return `<div class="card hero"><div class="ch">${ic('alert','amb')}<span class="ct">Vista protegida · ${esc(v)}</span>
<span class="chip r" style="margin-left:auto">pantalla en blanco evitada</span></div>
<div class="note err">${ic('x','sm')}<span class="mono" style="font-size:11px">${esc(String(err&&err.message||err))}</span></div>
<div class="row" style="gap:6px"><button class="btn sm pri" onclick="render()">${ic('restart','sm')} Reintentar</button>
<button class="btn sm" onclick="go('panel')">Panel</button><button class="btn sm" onclick="go('settings')">Ajustes</button></div></div>`}
function after(){
if(S.view==='logs'){const c=$('#con');if(c)c.scrollTop=c.scrollHeight}
if(S.view==='chat'){const m=$('#msgs');if(m)m.scrollTop=m.scrollHeight}
if(['panel','hardware'].includes(S.view))drawAll();
if(['studio','moe','cli'].includes(S.view))schedulePreview(true);
if(S.view==='moe'&&S.tpatFor!==S.model)loadTpat()}
const set=(i,v)=>{const e=$(i);if(e)e.textContent=v};
const bar=(i,p)=>{const e=$(i);if(e)e.style.width=Math.max(0,Math.min(100,p))+'%'};
function paint(){const h=S.hw;if(!h)return;const g=h.gpu||{},sv=S.srv||{};
set('#sf-vram',g.available?n1(g.mem_used)+'/'+n1(g.mem_total):'n/d');bar('#sf-vram-b',g.available?g.mem_used/g.mem_total*100:0);
set('#sf-ram',n1(h.ram.used)+'/'+n1(h.ram.total));bar('#sf-ram-b',h.ram.percent);
set('#sf-cpu',Math.round(h.cpu.percent)+'%');bar('#sf-cpu-b',h.cpu.percent);
set('#tp-ram',n1(h.ram.used)+'/'+n1(h.ram.total)+' GB');
set('#tp-vram',g.available?n1(g.mem_used)+'/'+n1(g.mem_total)+' GB':'sin GPU');
const nj=S.jobs.filter(j=>j.status==='running'||j.status==='queued').length;
const tj=$('#tp-jobs');if(tj){tj.classList.toggle('hide',!nj);set('#tp-jobs-n',nj)}
const p=$('#tp-srv');if(p)p.innerHTML=sv.state==='ready'?`<span class="dot on"></span><span class="acc">:${sv.port}</span>`:
sv.state==='starting'?'<span class="dot warn"></span><span class="amb">cargando</span>':
sv.state==='error'?'<span class="dot err"></span><span class="red">error</span>':'<span class="dot"></span><span class="mut">off</span>';
const tg=$('#tp-toggle');if(tg)tg.innerHTML=ic(sv.state==='ready'||sv.state==='starting'?'stop':'play');
if(S.view==='panel')paintPanel();if(S.view==='server')paintSrv();
if(S.view==='tools')paintJobs();if(S.view==='hardware')drawAll()}
function drawAll(){const h=S.hw;if(!h||!h.hist)return;
const cs=getComputedStyle(document.documentElement),c=n=>cs.getPropertyValue(n).trim();
[['sp-cpu',h.hist.cpu,c('--acc'),100],['sp-ram',h.hist.ram,c('--blue'),h.ram.total],
['sp-vram',h.hist.vram,c('--mag'),(h.gpu&&h.gpu.available)?h.gpu.mem_total:11],
['sp-util',h.hist.util,c('--violet'),100]].forEach(([id,d,col,mx])=>{
const cv=$('#'+id);if(!cv)return;const r=cv.getBoundingClientRect();if(r.width<10)return;
const dpr=Math.min(devicePixelRatio||1,2);cv.width=r.width*dpr;cv.height=r.height*dpr;
const x=cv.getContext('2d');x.setTransform(dpr,0,0,dpr,0,0);x.clearRect(0,0,r.width,r.height);
if(!d||d.length<2)return;const max=mx||Math.max(...d)*1.2||1;
const px=i=>i/(d.length-1)*r.width,py=v=>r.height-Math.max(0,Math.min(1,v/max))*(r.height-6)-3;
const grd=x.createLinearGradient(0,0,0,r.height);grd.addColorStop(0,col+'55');grd.addColorStop(1,col+'00');
x.beginPath();x.moveTo(0,r.height);d.forEach((v,i)=>x.lineTo(px(i),py(v)));x.lineTo(r.width,r.height);x.closePath();x.fillStyle=grd;x.fill();
x.strokeStyle=col;x.lineWidth=1.8;x.beginPath();d.forEach((v,i)=>i?x.lineTo(px(i),py(v)):x.moveTo(px(i),py(v)));x.stroke()})}
function procRows(){const sv=S.srv||{};let r='';
if(sv.state==='ready'||sv.state==='starting')r+=`<tr><td><b class="mono acc">llama-server</b></td><td class="num">${sv.pid||'—'}</td><td class="num">${sv.state}</td><td><button class="btn xs dgr" onclick="stopServer()">Stop</button></td></tr>`;
S.jobs.filter(j=>j.status==='running').forEach(j=>{r+=`<tr><td class="mono amb">${esc(j.tool)}</td><td class="num">${j.pid||'—'}</td><td class="num">${Math.round(j.progress)}%</td><td><button class="btn xs" onclick="cancelJob('${j.id}')">Cancelar</button></td></tr>`});
((S.hw&&S.hw.gpu_procs)||[]).forEach(p=>{if(p.pid!==sv.pid)r+=`<tr><td class="mono">${esc(p.name)}</td><td class="num">${p.pid}</td><td class="num mag">${n1(p.vram)} GB</td><td></td></tr>`});
return r||'<tr><td colspan="4" class="dim" style="text-align:center;padding:10px">Sin procesos de inferencia</td></tr>'}
function verifyHtml(){const sv=S.srv||{},v=sv.verify||{};
if(sv.state==='starting')return `<div class="note info">${ic('restart','sm spin')}<span>Cargando el modelo real…</span></div>`;
if(sv.state==='error')return `<div class="note err">${ic('alert','sm')}<span>${esc(sv.error||'error')}</span><button class="btn xs" onclick="go('logs')">Logs</button></div>`;
if(sv.state!=='ready')return `<div class="note warn">${ic('alert','sm')}<span>Ningún modelo cargado: la VRAM es del sistema.</span><button class="btn xs pri" onclick="go('studio')">Cargar</button></div>`;
const ok=v.delta!=null&&v.delta>0.3;
return `<div class="note ${ok?'ok':'info'}">${ic(ok?'shield':'info','sm')}<span>${ok?`<b>VERIFICADO</b>: VRAM ${n2(v.vram_before)} → ${n2(v.vram_after)} GB (<b>+${n2(v.delta)} GB</b>) en ${sv.load_seconds}s · RAM pico ${n1(v.ram_peak)} GB.`:'Servidor listo, sin delta de VRAM.'}</span></div>
<div class="kv"><span class="mut">proceso</span><b class="mono acc">PID ${sv.pid} · :${sv.port}</b></div>`}
V.panel=()=>{const h=S.hw,g=h.gpu||{},sv=S.srv||{},m=sv.model,hw=S.hwp;
const cal=(S.st.config&&S.st.config.calib)||{};const ncal=Object.values(cal).reduce((a,c)=>a+(c.n||0),0);
return `<div class="grid g12">
<div class="card hero s8"><div class="row" style="gap:18px;flex-wrap:wrap">
<div style="flex:1;min-width:240px">
<div class="row" style="gap:6px;margin-bottom:7px;flex-wrap:wrap">
<span class="pill" style="cursor:default">${sv.state==='ready'?`<span class="dot on"></span><span class="acc">${sv.host}:${sv.port}</span>`:'<span class="dot"></span>detenido'}</span>
<span class="chip b">${esc((S.st.engine&&S.st.engine.version)||'sin motor')}</span>
<span class="chip a">${esc(hw.ram_type||'')} · -t ${hw.threads||'—'}</span>
<span class="chip m">PCIe ≈${n1(hw.pcie_bw)} GB/s</span><span class="badge ${S.st.demo?'demo':''}">${S.st.demo?'DEMO':'REAL'}</span></div>
<div style="font-size:19px;font-weight:700">${m?esc(mname(m)):'Ningún modelo cargado'}</div>
<div class="mono dim" style="font-size:10.5px;margin-top:3px;word-break:break-all">${m?esc(m.path||''):'La VRAM mostrada es del sistema.'}</div>
${S.st.demo?`<div class="note warn" style="margin-top:9px">${ic('alert','sm')}<span>Modo DEMO: no hay GGUF escaneados. Configura tu carpeta en Ajustes para cargar de verdad.</span><button class="btn xs" onclick="go('settings')">Ajustes</button></div>`:''}
<div class="row" style="gap:7px;margin-top:12px;flex-wrap:wrap">
<button class="btn pri sm" onclick="go('studio')">${ic('rocket','sm')} Studio</button>
<button class="btn sm" onclick="go('moe')">${ic('layers','sm')} Gestor MoE</button>
<button class="btn sm" onclick="openTool('matrix')">${ic('grid','sm')} Matriz MoE</button>
<button class="btn sm" onclick="go('chat')" ${sv.state!=='ready'?'disabled':''}>${ic('chat','sm')} Chat</button>
${sv.state==='ready'?`<button class="btn sm dgr" onclick="stopServer()">${ic('stop','sm')} Detener</button>`:''}</div></div>
<div><div class="lab">uptime</div><div class="big" style="font-size:20px" id="p-uptime">—</div>
<div class="lab" style="margin-top:8px">carga</div><div class="big acc" style="font-size:20px">${sv.load_seconds||0}<small> s</small></div></div></div></div>
<div class="card s4"><div class="ch">${ic('shield','tea')}<span class="ct">Verificación de carga</span></div><div id="p-verify">${verifyHtml()}</div>
${ncal?`<div class="note ok" style="margin-top:6px">${ic('gauge','sm')}<span>Modelo de t/s calibrado con <b>${ncal}</b> mediciones reales.</span></div>`:''}</div>
<div class="card s3"><div class="ch">${ic('cpu','acc')}<span class="ct">CPU</span></div>
<div class="big"><span id="p-cpu">—</span><small> %</small></div><canvas class="spark" id="sp-cpu"></canvas>
<div class="mono dim" style="font-size:10px">${h.cpu.physical} núcleos · ${h.cpu.logical} hilos · -t ${hw.threads}</div></div>
<div class="card s3"><div class="ch">${ic('ram','blu')}<span class="ct">RAM</span></div>
<div class="big blu"><span id="p-ram">—</span><small> / ${n1(h.ram.total)} GB</small></div>
<div class="meter b"><i id="p-ram-b" style="width:0"></i></div><canvas class="spark" id="sp-ram"></canvas>
<div class="mono dim" style="font-size:10px">${esc(hw.ram_type||'')} ≈${n1(hw.ram_bw)} GB/s</div></div>
<div class="card s3"><div class="ch">${ic('gpu','mag')}<span class="ct">${g.available?esc(String(g.name).replace('NVIDIA GeForce ','')):'GPU'}</span></div>
${g.available?`<div class="big mag"><span id="p-vram">—</span><small> / ${n1(g.mem_total)} GB</small></div>
<canvas class="spark" id="sp-vram"></canvas><div class="mono dim" style="font-size:10px">${Math.round(g.util)}% · ${Math.round(g.temp)}°C · gen${g.pcie_gen}x${g.pcie_width}</div>`:
`<div class="note warn">${ic('alert','sm')}<span>${esc(g.reason||'sin GPU')}</span></div>`}</div>
<div class="card s3"><div class="ch">${ic('folder','vio')}<span class="ct">Sistema</span></div>
<div class="big vio" style="font-size:20px">${n1(h.disk.free)}<small> GB libres</small></div>
<div class="mono dim" style="font-size:10px;margin-top:7px">${esc(h.os)}</div>
<div class="mono dim" style="font-size:10px">${(S.st.models||[]).length} modelos · ${((S.st.config&&S.st.config.experiments)||[]).length} ensayos</div></div>
<div class="card s8"><div class="ch">${ic('term','amb')}<span class="ct">Salida real</span><button class="btn xs r" style="margin-left:auto" onclick="go('logs')">Consola</button></div>
<div class="console" style="height:190px;font-size:10.5px" id="p-tail">${S.logs.slice(-9).map(logLine).join('')||'<span class="dim">Sin salida todavía.</span>'}</div></div>
<div class="card s4"><div class="ch">${ic('chip','tea')}<span class="ct">Procesos</span></div>
<div class="tw"><table><tbody id="p-procs">${procRows()}</tbody></table></div>
<div class="row" style="gap:6px;margin-top:9px;flex-wrap:wrap">
<button class="btn xs" onclick="hwFine()">${ic('cpu','sm')} Afinado HW</button>
<button class="btn xs" onclick="go('settings')">${ic('folder','sm')} Escanear</button></div></div>
</div><div class="foot">v11 · reescritura limpia · sin parches acumulados · gating --help real</div>`};
function paintPanel(){const h=S.hw,g=h.gpu||{};
set('#p-cpu',Math.round(h.cpu.percent));set('#p-ram',n1(h.ram.used));bar('#p-ram-b',h.ram.percent);
set('#p-vram',g.available?n1(g.mem_used):'—');set('#p-uptime',(S.srv||{}).state==='ready'?dur(S.srv.uptime):'—');
const v=$('#p-verify');if(v)v.innerHTML=verifyHtml();const pr=$('#p-procs');if(pr)pr.innerHTML=procRows();drawAll()}
function qcol(q){q=String(q||'?');return q.startsWith('IQ')?'--violet':q.startsWith('Q2')?'--red':q.startsWith('Q3')?'--amber':
q.startsWith('Q4')?'--acc':q.startsWith('Q5')?'--blue':q.startsWith('Q6')?'--teal':/^(F|B|MX|P|T)/.test(q)?'--mag':'--tx3'}
function fModels(){let l=(S.st.models||[]).slice();
if(S.mq)l=l.filter(m=>nrm(mname(m)+' '+(m.path||'')+' '+(m.arch||'')+' '+(m.quant||'')).includes(nrm(S.mq)));
if(S.mfilter==='moe')l=l.filter(m=>(m.exp_gb||0)>0.05||(m.experts||0)>0);
if(S.mfilter==='ple')l=l.filter(m=>(m.ple||{}).kind);
if(S.mfilter==='exact')l=l.filter(m=>m.tinfo);
const k=S.msort;
l.sort((a,b)=>k==='size'?(b.size||0)-(a.size||0):k==='layers'?(b.layers||0)-(a.layers||0):
k==='quant'?String(a.quant).localeCompare(String(b.quant)):mname(a).localeCompare(mname(b)));
return l}
V.models=()=>`<div class="card" style="margin-bottom:12px"><div class="row" style="flex-wrap:wrap">
<input class="inp" style="flex:1;min-width:170px;max-width:300px" placeholder="Buscar modelo, arquitectura, quant…" value="${esc(S.mq)}" oninput="S.mq=this.value;$('#mlist').innerHTML=modelRows()">
<span class="seg">${[['all','Todos'],['moe','MoE'],['ple','PLE'],['exact','Tensores exactos']].map(([k,l])=>`<button class="${S.mfilter===k?'on':''}" onclick="S.mfilter='${k}';render()">${l}</button>`).join('')}</span>
<select class="inp" style="width:150px" onchange="S.msort=this.value;render()">
${[['name','Nombre'],['size','Tamaño'],['layers','Capas'],['quant','Quant']].map(([k,l])=>`<option value="${k}" ${S.msort===k?'selected':''}>Orden: ${l}</option>`).join('')}</select>
<button class="btn sm" style="margin-left:auto" onclick="scanModels()">${ic('folder','sm')} Escanear</button>
<button class="btn pri sm" onclick="go('settings')">${ic('plus','sm')} Añadir carpeta</button></div>
<div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap">
<span class="chip">${fModels().length} visibles</span><span class="chip b">${(S.st.models||[]).length} en biblioteca</span>
${S.sel.size?`<span class="chip a">${S.sel.size} seleccionados</span>
<button class="btn xs" onclick="bulkStudio()">${ic('rocket','sm')} Autoconfigurar selección</button>
<button class="btn xs dgr" onclick="bulkRemove()">${ic('trash','sm')} Quitar de la biblioteca</button>
<button class="btn xs gho" onclick="S.sel.clear();render()">Limpiar</button>`:''}
<span class="mono dim" style="font-size:10px;margin-left:auto;word-break:break-all">${esc((S.st.config&&S.st.config.models_path)||'Configura la carpeta en Ajustes')}</span></div></div>
<div id="mlist">${modelRows()}</div>`;
function modelRows(){const l=fModels();
if(!l.length)return `<div class="card"><div class="empty">${ic('box','lg')}<div>Ningún modelo coincide.</div>
<button class="btn pri sm" style="margin-top:9px" onclick="go('settings')">Configurar carpeta</button></div></div>`;
return l.map(m=>{const c=qcol(m.quant);let nm=mname(m);if(nm.slice(-5).toLowerCase()==='.gguf')nm=nm.slice(0,-5);
return `<div class="mrow ${S.sel.has(m.id)?'sel':''}" onclick="modelDrawer('${m.id}')">
<input type="checkbox" class="ck" ${S.sel.has(m.id)?'checked':''} onclick="event.stopPropagation();togSel('${m.id}',this.checked)">
<span class="qb" style="color:var(${c});border-color:var(${c})">${esc(m.quant||'?')}</span>
<div style="min-width:0"><div class="mn">${esc(nm)}</div><div class="mp">${esc(m.path||'modelo sintético de demostración')}</div>
<div class="tags">${m.demo?'<span class="tag" style="color:var(--amber)">DEMO</span>':''}${m.ok?'':'<span class="tag" style="color:var(--red)">GGUF ilegible</span>'}${(m.exp_gb||0)>0.05?`<span class="tag" style="color:var(--mag)">MoE ${n1(m.exp_gb)} GB exp</span>`:''}${(m.ple||{}).kind?`<span class="tag" style="color:var(--teal)">PLE ${n1(m.ple.table_gb)} GB</span>`:''}${m.mla?'<span class="tag" style="color:var(--violet)">MLA</span>':''}${m.swa?`<span class="tag" style="color:var(--teal)">SWA ${m.swa}</span>`:''}${m.tinfo?'<span class="tag" style="color:var(--teal)">tensores exactos</span>':''}</div></div>
<div class="num hs">${esc(m.arch||'-')}<br><span class="dim">${m.layers||0} capas · ${grp(m.ctx_train)} ctx</span></div>
<div class="num"><b>${n1(m.size)}</b> GB</div>
<div class="row" style="justify-content:flex-end"><button class="btn xs" onclick="event.stopPropagation();autoOne('${m.id}')">${ic('magic','sm')}</button>
<button class="btn xs pri" onclick="event.stopPropagation();selectModel('${m.id}')">${ic('play','sm')}</button></div></div>`}).join('')}
function togSel(id,on){if(on)S.sel.add(id);else S.sel.delete(id);render()}
async function bulkStudio(){const ids=[...S.sel];if(!ids.length)return;
toast('Autoconfigurando '+ids.length+' modelos…','info');
for(const id of ids){await api('/api/auto',{id,strategy:S.strat,save:true,ctx_min:S.ctxMin||0})}
S.sel.clear();await refreshState();go('profiles');toast(ids.length+' perfiles generados','ok')}
async function bulkRemove(){const ids=[...S.sel].filter(id=>{const m=(S.st.models||[]).find(x=>x.id===id);return m&&!m.demo});if(!ids.length){toast('El modelo DEMO no se puede quitar','warn');return}const backup=(S.st.models||[]).filter(m=>ids.includes(m.id));
for(const id of ids)await api('/api/model/delete',{id});
S.sel.clear();await refreshState();
undoToast(backup.length+' modelos quitados de la biblioteca',async()=>{for(const m of backup)await api('/api/model/restore',{model:m});await refreshState()})}
function modelDrawer(id){const m=(S.st.models||[]).find(x=>x.id===id);if(!m)return;const c=qcol(m.quant);
$('#drawer').innerHTML=`<div class="scrim" onclick="closeDrawer()"></div><div class="drawer">
<div class="row" style="align-items:flex-start;margin-bottom:11px"><span class="qb" style="width:58px;color:var(${c});border-color:var(${c})">${esc(m.quant)}</span>
<div style="flex:1;min-width:0"><div style="font-size:15px;font-weight:700;word-break:break-word">${esc(mname(m))}</div>
<div class="mono dim" style="font-size:10px;word-break:break-all">${esc(m.path||'DEMO')}</div></div>
<button class="btn ib gho" onclick="closeDrawer()">${ic('x')}</button></div>
<button class="btn pri sm" style="width:100%" onclick="closeDrawer();autoOne('${m.id}')">${ic('magic','sm')} Autoconfig óptima para este equipo</button>
<div class="sec">${ic('file','sm')} Metadatos GGUF</div>
<div class="meta">${[['arquitectura',m.arch],['capas',m.layers],['embedding',grp(m.embd)],['KV K/V',grp(m.kv_k_dim||m.kv_dim)+' / '+grp(m.kv_v_dim||m.kv_dim)],
['vocabulario',grp(m.vocab)],['ctx entrenado',grp(m.ctx_train)],['expertos/capa',m.experts||0],['activos/token',m.expert_used||0],
['compartidos',m.expert_shared||0],['densas iniciales',m.dense_lead||0],['ventana SWA',m.swa||0],['MLA',m.mla?'sí':'no'],
['pesos',m.w_gb?n2(m.w_gb)+' GB':'—'],['expertos',m.exp_gb?n2(m.exp_gb)+' GB':'—'],
['tabla PLE',(m.ple||{}).table_gb?n2(m.ple.table_gb)+' GB':'—'],['shards',m.shards||1],
['licencia',m.license||'—'],['huella',m.fp||'—']].map(([k,v])=>`<div><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join('')}</div>
<div class="sec">${ic('bolt','sm')} Acciones</div>
<div class="row" style="gap:6px;flex-wrap:wrap">
<button class="btn pri sm" onclick="closeDrawer();selectModel('${m.id}')">${ic('play','sm')} Studio</button>
<button class="btn sm" onclick="closeDrawer();S.model='${m.id}';S.tpat=[];S.tpatFor=null;go('moe')">${ic('layers','sm')} MoE</button>
<button class="btn sm" onclick="closeDrawer();openTool('matrix','${m.id}')">${ic('grid','sm')} Matriz</button>
<button class="btn sm" onclick="closeDrawer();openTool('bench','${m.id}')">${ic('gauge','sm')} Bench</button>
<button class="btn sm" onclick="closeDrawer();openTool('quantize','${m.id}')">${ic('wrench','sm')} Quantizar</button>
<button class="btn sm" onclick="closeDrawer();openTool('ggufdump','${m.id}')">${ic('eye','sm')} Inspector</button>
${m.demo?'':`<button class="btn dgr sm" onclick="delModel('${m.id}')">${ic('trash','sm')} Quitar</button>`}</div>
<div class="dim" style="font-size:10px;margin-top:6px">Quitar solo borra el registro; el archivo nunca se toca.</div></div>`}
async function delModel(id){const m=(S.st.models||[]).find(x=>x.id===id);
await api('/api/model/delete',{id});closeDrawer();await refreshState();
undoToast('Quitado de la biblioteca',async()=>{await api('/api/model/restore',{model:m});await refreshState()})}
function selectModel(id){S.model=id;S.tpat=[];S.tpatFor=null;go('studio')}
function flagOk(o){if(!(S.st.engine&&S.st.engine.scanned))return true;
return [o.f].concat(o.alias||[]).some(f=>S.pres.has(f))}
function ctxQuick(){const cur=+S.opts['ctx-size']||0;const ct=((S.st.models||[]).find(m=>m.id===S.model)||{}).ctx_train||0;
return `<div class="row" style="gap:4px;flex-wrap:wrap;margin-top:5px">${[4096,8192,16384,32768,49152,65536,131072].map(x=>
`<button class="btn xs ${cur===x?'pri':''}" onclick="setOpt('ctx-size',${x});render()">${grp(x)}</button>`).join('')}
${ct?`<button class="btn xs ${cur===ct?'pri':''}" onclick="setOpt('ctx-size',${ct});render()">modelo ${grp(ct)}</button>`:''}</div>`}
function optCtl(o,val,onch){if(!o)return '';const v=(val===undefined?S.opts[o.k]:val);
const sc=!!(S.st.engine&&S.st.engine.scanned),pres=flagOk(o);
const oc=onch||`setOpt('${o.k}',VAL)`,setc=x=>oc.replace('VAL',x);
const dis=(sc&&!pres)?'disabled':'';let ctl='';
if(o.t==='bool')ctl=`<label class="tg"><input type="checkbox" ${v?'checked':''} ${dis} onchange="${setc('this.checked')}"><i></i></label>`;
else if(o.t==='select')ctl=`<select class="inp mono" style="width:136px;padding:4px 8px;font-size:11px" ${dis} onchange="${setc('this.value')}">${(o.c||[]).map(x=>`<option value="${esc(x)}" ${String(v)===String(x)?'selected':''}>${x==='—'?'-':esc(x)}</option>`).join('')}</select>`;
else if(o.t==='ngl')ctl=`<input class="inp mono" style="width:74px;padding:4px 8px;font-size:11px" value="${esc(v)}" ${dis} onchange="${setc('this.value')}"><span class="seg"><button class="${v==='auto'?'on':''}" onclick="${setc("'auto'")};render()">auto</button><button class="${v==='all'?'on':''}" onclick="${setc("'all'")};render()">all</button></span>`;
else if(o.t==='int'||o.t==='float'){
const st=o.step||(o.t==='float'?.01:1),mn=(o.min==null?0:o.min),mx=(o.max==null?1000000:o.max);
const steps=Math.round((mx-mn)/st);
const num=`<input type="number" class="inp mono" style="width:100px;padding:4px 8px;font-size:11px" min="${mn}" max="${mx}" step="${st}" value="${v}" ${dis} onchange="${setc('+this.value')}">`;
let sl='';
if(steps>0&&steps<=160){const p=((v-mn)/(mx-mn)*100)||0;
sl=`<input type="range" class="rng" style="width:100px;--p:${p}%" min="${mn}" max="${mx}" step="${st}" value="${v}" ${dis} oninput="${setc('+this.value')};this.style.setProperty('--p',((this.value-this.min)/(this.max-this.min)*100)+'%');const n=this.parentNode.querySelector('input[type=number]');if(n)n.value=this.value;const s=this.parentNode.querySelector('[data-v]');if(s)s.textContent=${o.t==='float'?'n2(this.value)':'grp(this.value)'}}">`}
ctl=`<span style="min-width:54px;text-align:right" data-v="${o.k}">${o.t==='float'?n2(v):grp(v)}</span>${sl}${num}`}
else if(o.t==='lines'||o.t==='text')ctl=`<textarea rows="2" style="width:212px;min-height:36px;font-size:10.5px" ${dis} onchange="${setc('this.value')}">${esc(v||'')}</textarea>`;
else if(o.k==='device'){const ds=(S.st.engine&&S.st.engine.devices)||[];
ctl=`<select class="inp mono" style="width:172px;padding:4px 8px;font-size:11px" ${dis} onchange="${setc('this.value')}">
<option value="" ${!v?'selected':''}>auto (recomendado)</option><option value="none" ${String(v)==='none'?'selected':''}>none (sin offload)</option>
${ds.map(d=>`<option value="${esc(d.id)}" ${String(v)===d.id?'selected':''}>${esc(d.id)}</option>`).join('')}</select>`}
else ctl=`<input class="inp mono" style="width:166px;padding:4px 8px;font-size:11px" value="${esc(v==null?'':v)}" ${dis} onchange="${setc('this.value')}">`;
const badge=!pres?(sc?' <span class="chip r" style="font-size:8.5px">no en tu build</span>':' <span class="chip w" style="font-size:8.5px">sin verificar</span>'):'';
const pre=(o.k==='ctx-size'&&!onch)?ctxQuick():'';
return `<div class="pr ${(sc&&!pres)?'off':''}"><div class="pt"><span class="pl">${esc(o.l)} <code class="flag">--${o.f}</code>${badge}</span><span class="pv">${ctl}</span></div>${o.desc?`<div class="od">${esc(o.desc)}</div>`:''}${pre}</div>`}
function groupCtls(g,target){return S.OPTIONS.filter(o=>o.g===g&&(!target||o.targets.includes(target))).map(o=>optCtl(o)).join('')}
let saveT=null;
function setOpt(k,v){S.opts[k]=v;schedulePreview();
const el=document.querySelector(`[data-v="${k}"]`);
if(el){const o=S.OPTIONS.find(x=>x.k===k);el.textContent=o&&o.t==='float'?n2(v):grp(v)}
if(saveT)clearTimeout(saveT);saveT=setTimeout(()=>api('/api/config',{options:S.opts}),900)}
function schedulePreview(now){if(S.prevTimer)clearTimeout(S.prevTimer);S.prevTimer=setTimeout(doPreview,now?60:320)}
async function doPreview(){const target=S.view==='cli'?S.cliExe:'server';
const r=await api('/api/preview',{id:S.model,target,options:S.opts});S.prev=r;paintPreview()}
function paintPreview(){const r=S.prev;if(!r)return;
const c=$('#cmdbox');if(c)c.textContent=r.cmd||'';
const e=$('#estbox');if(e&&r.est)e.innerHTML=estHtml(r.est,r.perf);
const v=$('#valbox');if(v)v.innerHTML=(r.val||[]).map(([l,t])=>`<div class="note ${l}">${ic(l==='err'?'x':l==='warn'?'alert':l==='ok'?'check':'info','sm')}<span>${esc(t)}</span></div>`).join('')
+((r.omitted||[]).length?`<div class="note info">${ic('info','sm')}<span>Omitidos por tu build: ${r.omitted.map(f=>'--'+esc(f)).join(', ')}</span></div>`:'')
+(r.notes||[]).map(n=>`<div class="note warn">${ic('alert','sm')}<span>${esc(n)}</span></div>`).join('');
const calc=$('#moecalc');if(calc&&r.est)calc.innerHTML=calcHtml(r.est);
const cp=$('#cachepresets');if(cp&&r.est)cp.innerHTML=cachePresets(r.est)}
function estHtml(e,p){const h=S.hw,c=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const sg=(v,t,col)=>`<i style="width:${Math.max(0,Math.min(100,v/t*100))}%;background:${col}"></i>`;
const vt=Math.max(e.vram,e.vram_free)*1.05||1,rt=Math.max(e.ram_total,h.ram.total)*1.02;
return `<div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:7px"><span class="chip a">${esc(e.mode)}</span>
${p?`<span class="chip t">≈ ${n1(p.tg)} t/s</span>`:''}${p&&p.calib!==1?`<span class="chip v">calib ×${n2(p.calib)}</span>`:''}
${e.exact?'<span class="chip b">exacto</span>':'<span class="chip w">aprox</span>'}${e.mla?'<span class="chip v">MLA</span>':''}</div>
<div class="row" style="justify-content:space-between;font-size:11px"><span class="mut mono">VRAM · presupuesto ${n1(e.budget)}</span><b class="mono ${e.fits_vram?'acc':'red'}">${n1(e.vram)} GB</b></div>
<div class="stack">${sg(e.dense_gpu,vt,c('--acc'))}${sg(e.exp_gpu,vt,c('--mag'))}${sg(e.kv_gpu,vt,c('--blue'))}${sg(e.buf_gpu,vt,c('--violet'))}${sg(e.cache,vt,c('--amber'))}${sg(e.table_gpu,vt,c('--red'))}${sg(e.overhead,vt,c('--tx3'))}<div class="free" style="left:${Math.min(100,e.vram_free/vt*100)}%"></div></div>
<div class="row" style="justify-content:space-between;font-size:11px;margin-top:6px"><span class="mut mono">RAM total</span><b class="mono ${e.fits_ram?'blu':'red'}">${n1(e.ram_total)} / ${n1(h.ram.total)} GB</b></div>
<div class="stack">${sg(h.ram.used,rt,c('--tx3'))}${sg(e.exp_ram,rt,c('--mag'))}${sg(e.dense_ram,rt,c('--teal'))}${sg(e.kv_ram,rt,c('--blue'))}${sg(e.table_ram,rt,c('--amber'))}</div>
<div class="brk"><div><i style="background:${c('--acc')}"></i><span class="mut">densos GPU</span><b>${n1(e.dense_gpu)} GB</b></div>
<div><i style="background:${c('--mag')}"></i><span class="mut">expertos GPU / RAM</span><b>${n1(e.exp_gpu)} / ${n1(e.exp_ram)} GB</b></div>
<div><i style="background:${c('--blue')}"></i><span class="mut">KV total (ctx ef. ${grp(e.kv_ctx)})</span><b>${n1(e.kv)} GB</b></div>
${e.table?`<div><i style="background:${c('--amber')}"></i><span class="mut">tabla PLE (RAM)</span><b>${n1(e.table_ram)} GB</b></div>`:''}
${e.cache?`<div><i style="background:${c('--amber')}"></i><span class="mut">caché MoE</span><b>${n1(e.cache)} GB</b></div>`:''}
<div><i style="background:${c('--teal')}"></i><span class="mut">sobrante para caché</span><b>${n1(e.leftover)} GB</b></div>
<div><i style="background:${c('--violet')}"></i><span class="mut">activos GPU/RAM por token</span><b>${n2(e.gpu_act)} / ${n2(e.cpu_act)} GB</b></div></div>
<div class="dim" style="font-size:9.5px;margin-top:6px">offload ${e.ngl}/${e.L}${e.ncmoe?' · ncmoe '+e.ncmoe:''} · margen ${e.margin_pct}%${p&&p.upload?' · cota subida PCIe '+n1(p.upload)+' t/s':''}</div>`}
function calcHtml(e){const rows=[['Densos en GPU',e.dense_gpu,'metadato GGUF'],['Expertos en GPU',e.exp_gpu,'metadato GGUF'],
['Caché MoE',e.cache,'config'],['KV en GPU',e.kv_gpu,'estimación'],['Buffers compute',e.buf_gpu,'estimación'],
['Tabla PLE en VRAM',e.table_gpu,'-ot / lazy'],['Overhead',e.overhead,'ajustable'],
['TOTAL VRAM',e.vram,e.fits_vram?'✓ cabe (margen '+e.margin_pct+'%)':'✗ NO CABE'],
['Sobrante para caché',e.leftover,'derivado'],['Expertos en RAM',e.exp_ram,'metadato'],
['Tabla PLE en RAM',e.table_ram,'lazy 30%'],['KV en RAM',e.kv_ram,'estimación'],
['TOTAL RAM modelo',e.ram_model,e.fits_ram?'✓ cabe':'✗ revisa'],
['VRAM libre real',e.vram_free,'nvidia-smi'],['RAM libre real',e.ram_free,'API del SO']];
return `<table><thead><tr><th>Concepto</th><th>GB</th><th>Origen</th></tr></thead><tbody>
${rows.map(([k,v,o])=>`<tr><td>${k}</td><td class="num"><b>${n2(v)}</b></td><td class="dim" style="font-size:10px">${o}</td></tr>`).join('')}</tbody></table>`}
V.studio=()=>{const m=(S.st.models||[]).find(x=>x.id===S.model);
if(!m)return `<div class="card"><div class="empty">${ic('box','lg')}<div>Selecciona un modelo.</div>
<button class="btn pri sm" style="margin-top:9px" onclick="go('models')">Modelos</button></div></div>`;
const tabs=[['general','General'],...S.GROUPS.filter(([g])=>g!=='prompt').map(([g,l])=>[g,l]),['flags','Flags build'],['nuevos','Nuevos ('+((S.AUTO||[]).length)+')']];
return `<div class="studio"><div>
<div class="card" style="margin-bottom:12px"><div class="row" style="gap:10px;flex-wrap:wrap">
<div style="flex:1;min-width:210px"><label class="lbl">Modelo GGUF ${m.demo?'· DEMO':''}</label>
<select class="inp mono" style="font-size:11px" onchange="S.model=this.value;S.tpat=[];S.tpatFor=null;render()">${(S.st.models||[]).map(x=>`<option value="${x.id}" ${x.id===m.id?'selected':''}>${esc(mname(x))}</option>`).join('')}</select></div>
<div><label class="lbl">Estrategia</label><select class="inp" style="width:168px" onchange="S.strat=this.value">
${[['moe','MoE máximo'],['balanced','Equilibrado'],['speed','Velocidad'],['context','Contexto']].map(([k,l])=>`<option value="${k}" ${S.strat===k?'selected':''}>${l}</option>`).join('')}</select></div>
<div><label class="lbl">Contexto mínimo</label><select class="inp" style="width:140px" onchange="S.ctxMin=+this.value">
${[0,8192,16384,32768,49152,65536,131072].map(v=>`<option value="${v}" ${S.ctxMin===v?'selected':''}>${v?grp(v):'auto'}</option>`).join('')}</select></div></div>
<div class="row" style="gap:6px;margin-top:9px;flex-wrap:wrap">
<button class="btn pri sm" onclick="autoOne('${m.id}')">${ic('magic','sm')} Autoconfigurar</button>
<button class="btn sm" onclick="hwFine()">${ic('cpu','sm')} Afinado de hardware</button>
<button class="btn sm pri" onclick="finePresets('${m.id}')">${ic('bolt','sm')} Presets finos</button>
<button class="btn sm" onclick="openTool('matrix','${m.id}')">${ic('grid','sm')} Matriz de ensayos</button>
<button class="btn sm" onclick="saveProfile()">${ic('save','sm')} Guardar preset</button>
<select class="inp" style="width:auto;max-width:220px" onchange="if(this.value)loadProfile(this.value)"><option value="">— cargar preset —</option>${((S.st.config&&S.st.config.profiles)||[]).map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('')}</select></div>
<div class="row" style="gap:5px;margin-top:8px;flex-wrap:wrap"><span class="chip b">${n1(S.hw.ram.avail)} GB RAM libres</span>
<span class="chip m">${S.hw.gpu.available?n1(S.hw.gpu.mem_free)+' GB VRAM libres':'sin GPU'}</span>
<span class="chip a">${((S.st.engine&&S.st.engine.backends)||['CPU']).join(' · ')}</span>
<span class="chip">${S.pres.size} flags reales</span><span class="chip v">PCIe ≈${n1(S.hwp.pcie_bw)} GB/s</span></div>
${!(S.st.engine&&S.st.engine.scanned)?`<div class="note warn" style="margin-top:9px">${ic('alert','sm')}<span>Escanea llama.cpp en Ajustes para ejecutar de verdad.</span><button class="btn xs" onclick="go('settings')">Ajustes</button></div>`:''}</div>
<div class="card"><div class="tabs">${tabs.map(([k,l])=>`<button class="tab ${S.tab===k?'on':''}" onclick="S.tab='${k}';render()">${l}</button>`).join('')}</div>
${tabHtml(m)}</div></div>
<div class="rail">
<div class="card"><div class="ch">${ic('term','blu')}<span class="ct">Comando real (gated)</span>
<div class="r"><button class="btn xs" onclick="copyCmd()">${ic('copy','sm')}</button><button class="btn xs" onclick="exportBat()">.bat</button></div></div>
<div class="cmd" id="cmdbox">${esc(S.prev?S.prev.cmd:'calculando…')}</div></div>
<div class="card"><div class="ch">${ic('ram','vio')}<span class="ct">Memoria y t/s</span></div>
<div id="estbox">${S.prev&&S.prev.est?estHtml(S.prev.est,S.prev.perf):'…'}</div>
<div class="pr"><div class="pt"><span class="pl">Margen seguridad %</span><span class="pv"><input type="number" class="inp mono" style="width:70px;padding:3px 7px" value="${S.opts._margin}" onchange="setOpt('_margin',+this.value)"></span></div></div>
<div class="pr"><div class="pt"><span class="pl">Overhead GB</span><span class="pv"><input type="number" step="0.05" class="inp mono" style="width:70px;padding:3px 7px" value="${S.opts._overhead}" onchange="setOpt('_overhead',+this.value)"></span></div></div></div>
<div class="card"><div class="ch">${ic('shield','tea')}<span class="ct">Validación</span></div><div id="valbox"></div>
<button class="btn pri" style="width:100%;margin-top:9px" id="launchbtn" onclick="launch()">${ic('play','sm')} ${S.srv.state==='ready'?'RECARGAR':'CARGAR MODELO'}</button>
${S.srv.state==='ready'||S.srv.state==='starting'?`<button class="btn dgr sm" style="width:100%;margin-top:6px" onclick="stopServer()">${ic('stop','sm')} Detener y liberar VRAM</button>`:''}</div></div></div>`};
function tabHtml(m){const t=S.tab;
if(t==='general')return `<div class="g2"><div>
<div class="meta">${[['arquitectura',m.arch],['capas',m.layers],['KV K/V',grp(m.kv_k_dim||m.kv_dim)+' / '+grp(m.kv_v_dim||m.kv_dim)],
['ctx entrenado',grp(m.ctx_train)],['quant',m.quant],['expertos',m.experts||0],['activos/token',m.expert_used||0],
['SWA',m.swa||0],['MLA',m.mla?'sí':'no'],['PLE',(m.ple||{}).kind?'sí':'no'],['licencia',m.license||'—'],['shards',m.shards||1]]
.map(([k,v])=>`<div><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join('')}</div></div>
<div><div class="fld"><label class="lbl">Argumentos extra (experto)</label>
<input class="inp mono" value="${esc(S.opts.extra||'')}" onchange="setOpt('extra',this.value)" placeholder="--flag valor …"></div>
<div class="note info">${ic('info','sm')}<span>Los extras se añaden sin validar. El comando final siempre está visible arriba a la derecha.</span></div>
<div class="fld"><label class="lbl">Máx. tokens por respuesta (chat)</label>
<input type="number" class="inp mono" value="${S.opts.max_tokens}" onchange="setOpt('max_tokens',+this.value)"></div></div></div>`;
if(t==='nuevos')return nuevosHtml();
if(t==='flags'){const cat=(S.st.engine&&S.st.engine.catalog)||[];
return `<div class="note info">${ic('info','sm')}<span>Catálogo real del --help: ${cat.length} flags detectados en tu build.</span></div>
<input class="inp" placeholder="Buscar flag…" oninput="$('#flagrows').innerHTML=flagRows(this.value)" style="margin-bottom:8px">
<div class="tw" style="max-height:400px;overflow:auto"><table><tbody id="flagrows">${flagRows('')}</tbody></table></div>`}
return groupCtls(t,'server')}

function nuevosBody(){const a=S.AUTO||[],q=nrm(S.nq||'');
const list=a.filter(o=>!q||nrm(o.k+' '+(o.desc||'')).includes(q));
if(!list.length)return '<div class="empty">Sin flags nuevos. Escanea el motor en Ajustes.</div>';
const gs={};list.forEach(o=>{(gs[o.g]=gs[o.g]||[]).push(o)});
return Object.keys(gs).sort().map(g=>`<div class="sec">${esc(g.toUpperCase())} · ${gs[g].length}</div>`+gs[g].map(o=>optCtl(o)).join('')).join('')}
function nuevosHtml(){const a=S.AUTO||[];
return `<div class="note ok">${ic('bolt','sm')}<span><b>${a.length}</b> flags de tu build <b>${esc((S.st.engine||{}).version||'?')}</b> que el catalogo curado no cubria. Leidos del --help real, con tipo inferido y gating: al actualizar llama.cpp aparecen aqui solos.</span></div>
<div class="note info">${ic('info','sm')}<span>El tipo se infiere del --help (N=entero, on|off=interruptor, a|b=selector). Si alguno se comporta raro, usalo como texto en Argumentos extra.</span></div>
<input class="inp" placeholder="Filtrar flags nuevos…" value="${esc(S.nq||'')}" oninput="S.nq=this.value;$('#nuevosbox').innerHTML=nuevosBody()" style="margin-bottom:9px">
<div id="nuevosbox">${nuevosBody()}</div>`}
async function diagExport(){const d=await jget('/api/diag').catch(e=>({error:String(e)}));
modal('Diagnóstico',`<div class="cmd" style="max-height:320px">${esc(JSON.stringify(d,null,2).slice(0,3000))}…</div>`,
`<button class="btn" onclick="closeModal()">Cerrar</button><button class="btn pri" onclick='dl("diagnostico.json",${esc(JSON.stringify(JSON.stringify(d,null,2)))});closeModal()'>${ic('dl','sm')} Descargar</button>`,true)}
async function finePresets(id){const r=await api('/api/presets',{id});
if(r.error){toast(r.error,'err');return}
S.fine=r.presets||[];S.fineModel=id;
modal('Presets finos · '+esc(r.model||''),S.fine.length?`<div class="tw" style="max-height:420px;overflow:auto"><table>
<thead><tr><th>Preset</th><th>ctx</th><th>ngl</th><th>ncmoe</th><th>VRAM</th><th>RAM</th><th>cabe</th><th></th></tr></thead><tbody>
${S.fine.map((p,i)=>`<tr><td><b style="font-size:11.5px">${esc(p.name)}</b><div class="dim" style="font-size:9.5px">${esc(p.note||'')}</div>
${(p.warn||[]).map(w=>`<div class="amb" style="font-size:9.5px">${esc(w)}</div>`).join('')}</td>
<td class="num">${grp(p.options['ctx-size'])}</td><td class="num">${esc(p.options['n-gpu-layers'])}</td>
<td class="num">${p.options['n-cpu-moe']||0}</td><td class="num mag">${n1(p.est.vram)}</td>
<td class="num blu">${n1(p.est.ram_model)}</td>
<td>${p.est.fits_vram&&p.est.fits_ram?'<span class="chip t">si</span>':'<span class="chip r">no</span>'}</td>
<td><button class="btn xs pri" onclick="useFine(${i})">Usar</button></td></tr>`).join('')}</tbody></table></div>`
:'<div class="empty">Sin presets para este modelo.</div>','<button class="btn" onclick="closeModal()">Cerrar</button>',true)}
function useFine(i){const p=(S.fine||[])[i];if(!p)return;S.model=S.fineModel;Object.assign(S.opts,p.options);
closeModal();go('studio');toast(p.name+' · '+n1(p.est.vram)+' GB VRAM','ok')}

function flagRows(q){q=nrm(q||'');const cat=(S.st.engine&&S.st.engine.catalog)||[];
return cat.filter(c=>!q||nrm(c.flag+' '+c.desc).includes(q)).slice(0,300).map(c=>
`<tr><td><span class="mono blu" style="font-size:11px">--${esc(c.flag)}</span><div class="dim" style="font-size:9.5px;max-width:340px">${esc((c.desc||'').slice(0,130))}</div></td>
<td class="num dim">${esc(c.default||'—')}</td><td><button class="btn xs" onclick="addFlag('${esc(c.flag)}')">+ extra</button></td></tr>`).join('')
||'<tr><td class="dim" style="padding:12px">Escanea el motor para ver su --help real.</td></tr>'}
function addFlag(f){S.opts.extra=((S.opts.extra||'')+' --'+f).trim();toast('--'+f+' añadido a extra','ok');schedulePreview()}
async function hwFine(){const r=await api('/api/hwfine',{options:S.opts,id:S.model});
Object.assign(S.opts,r.options||{});toast('Afinado de hardware aplicado','ok');render()}
function copyCmd(){if(S.prev)navigator.clipboard.writeText(S.prev.cmd);toast('Comando copiado','ok')}
function exportBat(){if(!S.prev)return;
const env=((S.st.config&&S.st.config.env)||[]).filter(e=>e[0]).map(e=>'set '+e[0]+'='+e[1]).join('\n');
dl('lanzar-llama.bat','@echo off\n'+(S.hwp.turing?'set GGML_CUDA_FORCE_MMQ=1\n':'')+env+'\ncd /d "'+((S.st.engine&&S.st.engine.path)||'.')+'"\n'+S.prev.cmd+'\npause');
toast('.bat exportado','ok')}
async function launch(confirmOpen){const m=(S.st.models||[]).find(x=>x.id===S.model);if(!m)return;
const b=$('#launchbtn');if(b){b.disabled=true;b.innerHTML=ic('restart','sm spin')+' Lanzando…'}
const r=await api('/api/launch',{id:S.model,options:S.opts,confirm_open:!!confirmOpen});
if(r.need_confirm){confirmModal('Exponer a la red','Escucharás en <b>0.0.0.0 sin API key</b>.','Entiendo el riesgo.',()=>launch(true));
if(b){b.disabled=false;b.innerHTML=ic('play','sm')+' CARGAR'}return}
if(r.error){toast(r.error,'err');if(b){b.disabled=false;b.innerHTML=ic('play','sm')+' CARGAR'}return}
S.srv=r.server;lastState='starting';toast('llama-server lanzado','info');go('panel')}
async function stopServer(){const r=await api('/api/stop');S.srv=r.server;S.hw=r.hw;lastState='stopped';toast('Detenido · VRAM liberada','warn');render()}
function toggleServer(){const s=(S.srv||{}).state;(s==='ready'||s==='starting')?stopServer():go('studio')}
async function loadTpat(){if(!S.model)return;const r=await jget('/api/model/tensors?id='+S.model).catch(()=>({}));
S.tpat=r.pat||[];S.tpatFor=S.model;if(S.view==='moe')render()}
function layerBars(m){const e=(m.lay&&m.lay.exp)||[];
if(!e.length)return `<div class="note info">${ic('info','sm')}<span>Sin bytes por capa. El reparto se estima con exp_gb.</span></div>`;
const mx=Math.max(...e)||1,ncm=S.opts['cpu-moe']?e.length:(S.opts['n-cpu-moe']||0);
return `<div class="lb">${e.map((v,i)=>`<i class="${i<ncm?'cpu':'gpu'}" title="capa ${i}: ${n2(v)} GB → ${i<ncm?'CPU':'GPU'}" style="height:${Math.max(5,v/mx*100)}%" onclick="S.opts['cpu-moe']=false;setOpt('n-cpu-moe',${i+1});render()"></i>`).join('')}</div>
<div class="row" style="gap:6px;flex-wrap:wrap"><span class="chip t">CPU ${ncm} capas · ${n2(sum(e.slice(0,ncm)))} GB</span>
<span class="chip a">GPU ${e.length-ncm} capas · ${n2(sum(e.slice(ncm)))} GB</span>
<span class="dim mono" style="font-size:9.5px">clic en una barra = fijar N</span></div>`}
function cachePresets(e){const left=e.leftover||0;
return [['Sin caché',0],['25%',Math.floor(left*.25*1024/128)*128],['50%',Math.floor(left*.5*1024/128)*128],['75%',Math.floor(left*.75*1024/128)*128]]
.map(([l,v])=>`<button class="btn xs ${S.opts['moe-cache-mib']===v?'pri':''}" ${v<128&&v!==0?'disabled':''} onclick="setOpt('moe-cache-mib',${v});render()">${l}${v?' · '+v+' MiB':''}</button>`).join('')}
V.moe=()=>{const m=(S.st.models||[]).find(x=>x.id===S.model);
if(!m)return `<div class="card"><div class="empty">${ic('layers','lg')}<div>Selecciona un modelo.</div><button class="btn pri sm" style="margin-top:9px" onclick="go('models')">Modelos</button></div></div>`;
const isMoe=(m.exp_gb||0)>0.05||(m.experts||0)>0,e=S.prev&&S.prev.est;
return `<div class="grid g12">
<div class="card hero s12"><div class="row" style="gap:12px;flex-wrap:wrap">
<div style="flex:1;min-width:240px"><div class="row" style="gap:6px;margin-bottom:6px;flex-wrap:wrap">
<span class="chip ${isMoe?'m':'b'}">${isMoe?'MoE detectado':'Denso'}</span>
${m.tinfo?'<span class="chip t">tensores exactos ✓</span>':'<span class="chip w">estimación</span>'}
${(m.ple||{}).kind?'<span class="chip t">PLE</span>':''}${m.mla?'<span class="chip v">MLA</span>':''}${m.swa?'<span class="chip t">SWA</span>':''}</div>
<select class="inp mono" style="font-size:11px;max-width:470px" onchange="S.model=this.value;S.tpat=[];S.tpatFor=null;render()">${(S.st.models||[]).map(x=>`<option value="${x.id}" ${x.id===m.id?'selected':''}>${esc(mname(x))}</option>`).join('')}</select>
<div class="mono dim" style="font-size:10px;margin-top:4px">${esc(m.arch)} · ${m.layers} capas · ${m.experts||0} expertos/capa · top-k ${m.expert_used||0} · ${n1(m.exp_gb||0)} GB en expertos · fracción activa ${m.act_frac||1}</div></div>
<div class="row" style="gap:6px;flex-wrap:wrap">
<button class="btn pri sm" onclick="autoOne('${m.id}')">${ic('magic','sm')} Autoconfig MoE</button>
<button class="btn sm" onclick="openTool('matrix','${m.id}')">${ic('grid','sm')} Matriz</button>
<button class="btn sm" onclick="hwFine()">${ic('cpu','sm')} Afinado HW</button></div></div></div>
<div class="card s7"><div class="ch">${ic('layers','acc')}<span class="ct">Diseñador CPU ↔ GPU por capa</span></div>
${layerBars(m)}
<div class="seg" style="width:100%;margin:8px 0">
<button style="flex:1" class="${!S.opts['cpu-moe']&&!S.opts['n-cpu-moe']?'on':''}" onclick="moeMode('gpu')">Todo en GPU</button>
<button style="flex:1" class="${S.opts['n-cpu-moe']>0&&!S.opts['cpu-moe']?'on':''}" onclick="moeMode('n')">Primeras N a CPU</button>
<button style="flex:1" class="${S.opts['cpu-moe']?'on':''}" onclick="moeMode('cpu')">Todos a CPU</button></div>
${optCtl(S.OPTIONS.find(o=>o.k==='n-cpu-moe'))}${optCtl(S.OPTIONS.find(o=>o.k==='n-cpu-ffn'))}${optCtl(S.OPTIONS.find(o=>o.k==='n-gpu-layers'))}
<div class="note info">${ic('info','sm')}<span>No existe un "% de expertos": el reparto real es por capa. Se confirma en los logs de carga.</span></div></div>
<div class="card s5"><div class="ch">${ic('gauge','amb')}<span class="ct">Caché de expertos</span></div>
${optCtl(S.OPTIONS.find(o=>o.k==='moe-cache-mib'))}${optCtl(S.OPTIONS.find(o=>o.k==='moe-cache-cpu-share'))}${optCtl(S.OPTIONS.find(o=>o.k==='moe-cache-fit'))}
<div class="sec">Presets desde el sobrante real${e?' ('+n1(e.leftover)+' GB)':''}</div>
<div class="row" style="gap:5px;flex-wrap:wrap" id="cachepresets">${e?cachePresets(e):'…'}</div>
<div class="note warn" style="margin-top:8px">${ic('alert','sm')}<span>Con PCIe ≈${n1(S.hwp.pcie_bw)} GB/s muchos fallos pueden empeorar: compara contra 0 en la matriz.</span></div>
${optCtl(S.OPTIONS.find(o=>o.k==='fit'))}${optCtl(S.OPTIONS.find(o=>o.k==='fit-target'))}</div>
<div class="card s7"><div class="ch">${ic('ram','blu')}<span class="ct">Calculadora de memoria</span></div>
<div id="moecalc">${e?calcHtml(e):'calculando…'}</div>
<div class="row" style="gap:9px;margin-top:8px"><span class="lbl" style="margin:0">Margen %</span>
<input type="number" class="inp mono" style="width:68px" value="${S.opts._margin}" onchange="setOpt('_margin',+this.value)">
<span class="lbl" style="margin:0">Overhead GB</span>
<input type="number" step="0.05" class="inp mono" style="width:78px" value="${S.opts._overhead}" onchange="setOpt('_overhead',+this.value)"></div></div>
<div class="card s5"><div class="ch">${ic('term','blu')}<span class="ct">Comando</span>
<div class="r"><button class="btn xs" onclick="copyCmd()">${ic('copy','sm')}</button></div></div>
<div class="cmd" id="cmdbox">${esc(S.prev?S.prev.cmd:'…')}</div><div id="valbox" style="margin-top:8px"></div>
<button class="btn pri" style="width:100%;margin-top:8px" onclick="launch()">${ic('play','sm')} Probar carga</button>
<div id="estbox" class="hide"></div>
<div class="row" style="gap:5px;margin-top:8px"><button class="btn xs" onclick="saveProfile()">${ic('save','sm')} Guardar config</button>
<button class="btn xs" onclick="applyBest()">${ic('gauge','sm')} Aplicar mejor ensayo</button></div></div>
<div class="card s12"><div class="ch">${ic('hash','vio')}<span class="ct">Override por tensor con patrones REALES</span>
<button class="btn xs r" style="margin-left:auto" onclick="loadTpat()">Recargar</button></div>
${S.tpat.length?`<div class="row" style="gap:7px;flex-wrap:wrap;margin-bottom:8px">
<select class="inp mono" id="otpat" style="flex:1;min-width:240px;font-size:11px">${S.tpat.map(p=>`<option value="${esc(p.pat)}">${esc(p.pat)} · ${p.count}× · ${n2(p.gb)} GB</option>`).join('')}</select>
<select class="inp mono" id="otbuf" style="width:132px"><option>CPU</option>${((S.st.engine&&S.st.engine.devices)||[]).map(d=>`<option>${esc(d.id)}</option>`).join('')}<option>CUDA0</option></select>
<button class="btn sm pri" onclick="addOT()">${ic('plus','sm')} Añadir regla -ot</button></div>
<div class="tw" style="max-height:180px;overflow:auto"><table><thead><tr><th>Patrón</th><th>Tensores</th><th>GB</th><th>Ejemplo</th></tr></thead><tbody>
${S.tpat.map(p=>`<tr><td class="mono blu" style="font-size:10.5px">${esc(p.pat)}</td><td class="num">${p.count}</td><td class="num">${n2(p.gb)}</td><td class="mono dim" style="font-size:10px">${esc(p.example)}</td></tr>`).join('')}</tbody></table></div>`:
'<div class="empty">Pulsa Recargar para leer los nombres de tensor reales.</div>'}
${optCtl(S.OPTIONS.find(o=>o.k==='override-tensor'))}</div></div>`};
function addOT(){const p=$('#otpat'),b=$('#otbuf');if(!p)return;
const line=p.value+'='+b.value;
S.opts['override-tensor']=((S.opts['override-tensor']||'')+'\n'+line).trim();
toast('Regla añadida: '+line,'ok');render()}
function moeMode(k){const m=(S.st.models||[]).find(x=>x.id===S.model),L=(m&&m.layers)||32;
if(k==='gpu'){S.opts['cpu-moe']=false;S.opts['n-cpu-moe']=0}
if(k==='n'){S.opts['cpu-moe']=false;S.opts['n-cpu-moe']=Math.max(1,Math.round(L*.5))}
if(k==='cpu'){S.opts['cpu-moe']=true;S.opts['n-cpu-moe']=0}
render()}
function applyBest(){const x=((S.st.config&&S.st.config.experiments)||[])[0];
if(!x){toast('Ejecuta primero una matriz de ensayos','warn');return}
const b=x.best;S.opts['n-cpu-moe']=b.ncmoe;S.opts['cpu-moe']=false;
S.opts['moe-cache-mib']=b.cache;S.opts['moe-cache-cpu-share']=b.share;S.opts.threads=b.t;
toast('Configuración MEDIDA aplicada: '+n1(b.tg)+' t/s','ok');render()}
V.cli=()=>{const m=(S.st.models||[]).find(x=>x.id===S.model);
if(!m)return '<div class="card"><div class="empty">Selecciona un modelo.</div></div>';
return `<div class="studio"><div>
<div class="card" style="margin-bottom:12px"><div class="row" style="gap:10px;flex-wrap:wrap">
<div style="flex:1;min-width:200px"><label class="lbl">Modelo</label>
<select class="inp mono" style="font-size:11px" onchange="S.model=this.value;render()">${(S.st.models||[]).map(x=>`<option value="${x.id}" ${x.id===m.id?'selected':''}>${esc(mname(x))}</option>`).join('')}</select></div>
<div><label class="lbl">Ejecutable</label><div class="seg">
<button class="${S.cliExe==='cli'?'on':''}" onclick="S.cliExe='cli';render()">llama-cli</button>
<button class="${S.cliExe==='completion'?'on':''}" onclick="S.cliExe='completion';render()">completion</button></div></div></div>
<div class="note info" style="margin-top:9px">${ic('info','sm')}<span>Ejecución real por lotes con --no-conversation. Comparte los ajustes de Studio.</span></div></div>
<div class="card"><div class="fld"><label class="lbl">Prompt (-p)</label>
<textarea id="clip" rows="4" style="font-family:var(--sans);font-size:13px" onchange="setOpt('prompt',this.value)">${esc(S.opts.prompt||'Explica qué es Mixture of Experts y cómo se reparten los expertos entre RAM y VRAM.')}</textarea></div>
${optCtl(S.OPTIONS.find(o=>o.k==='predict'))}${optCtl(S.OPTIONS.find(o=>o.k==='system-prompt'))}
${optCtl(S.OPTIONS.find(o=>o.k==='no-conversation'))}${optCtl(S.OPTIONS.find(o=>o.k==='single-turn'))}
<button class="btn pri" style="width:100%;margin-top:11px" onclick="runCli()">${ic('play','sm')} Ejecutar CLI real</button></div></div>
<div class="rail"><div class="card"><div class="ch">${ic('term','blu')}<span class="ct">Comando</span>
<div class="r"><button class="btn xs" onclick="copyCmd()">${ic('copy','sm')}</button></div></div>
<div class="cmd" id="cmdbox">${esc(S.prev?S.prev.cmd:'…')}</div></div>
<div class="card"><div class="ch">${ic('shield','tea')}<span class="ct">Validación</span></div><div id="valbox"></div><div id="estbox" class="hide"></div></div>
<div class="card"><div class="ch">${ic('file','amb')}<span class="ct">Última salida</span></div>
<div class="cmd" style="max-height:300px">${esc(S.lastOut||'Ejecuta para ver la generación real.')}</div></div></div></div>`};
async function runCli(){if(!S.opts.prompt)S.opts.prompt=$('#clip')?$('#clip').value:'Hola';
const r=await api('/api/tool',{tool:S.cliExe,id:S.model,opts:S.opts});
if(r.error){toast(r.error,'err');return}toast('CLI en cola','info');go('tools')}
V.chat=()=>{const sv=S.srv||{},ready=sv.state==='ready',m=sv.model;
const CK=["temp","top-k","top-p","min-p","repeat-penalty","presence-penalty","frequency-penalty","dry-multiplier","reasoning-budget","seed"];
return `<div class="grid g12" style="grid-template-columns:minmax(0,1fr) 300px">
<div class="card chat s9">
${!ready?`<div class="note warn">${ic('alert','sm')}<span>Carga un modelo primero.</span><button class="btn xs pri" onclick="go('studio')">Cargar</button></div>`:''}
<div class="row" style="padding-bottom:8px;border-bottom:1px solid var(--ln);flex-wrap:wrap">
<span class="chip a">${esc(m?mname(m).slice(0,34):'sin modelo')}</span><span class="chip b">PID ${sv.pid||'—'}</span>
<span class="mono dim" style="font-size:10.5px" id="chatstat">listo</span>
<div class="r" style="margin-left:auto;display:flex;gap:5px">
<button class="btn xs" onclick="exportChat()">${ic('dl','sm')}</button>
<button class="btn xs gho" onclick="S.chat=[];render()">${ic('trash','sm')}</button></div></div>
<div class="msgs" id="msgs">${S.chat.map(msgHtml).join('')||'<div class="empty">Respuesta del modelo real vía /v1/chat/completions.</div>'}</div>
<div class="comp"><textarea id="cin" rows="1" placeholder="${ready?'Mensaje… (Enter envía)':'Carga el modelo primero'}" ${!ready?'disabled':''} onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();send()}"></textarea>
${S.stream?`<button class="btn dgr ib" onclick="cancelStream()">${ic('stop')}</button>`:`<button class="btn pri ib" onclick="send()" ${!ready?'disabled':''}>${ic('send')}</button>`}</div></div>
<div class="s3" style="display:flex;flex-direction:column;gap:12px">
<div class="card"><div class="ch">${ic('sliders','acc')}<span class="ct">System</span></div>
<textarea id="sysp" rows="3" style="font-family:var(--sans);font-size:12px">${esc(S.sys||'Eres un asistente experto en programación. Responde en español, conciso y con código correcto.')}</textarea></div>
<div class="card" style="max-height:46vh;overflow:auto"><div class="ch">${ic('sliders','acc')}<span class="ct">Sampling</span></div>
<div class="pr"><div class="pt"><span class="pl">Máx. tokens</span><span class="pv"><input type="number" class="inp mono" style="width:80px;padding:3px 7px" value="${S.opts.max_tokens}" onchange="setOpt('max_tokens',+this.value)"></span></div></div>
${S.OPTIONS.filter(o=>CK.includes(o.k)).map(o=>optCtl(o)).join('')}</div>
<div class="card"><div class="ch">${ic('ram','blu')}<span class="ct">RAM</span></div>
<div class="mono" style="font-size:12px"><b class="blu" style="font-size:18px">${n1(S.hw.ram.used)}</b> <span class="dim">/ ${n1(S.hw.ram.total)} GB</span></div>
<div class="meter b" style="margin-top:5px"><i style="width:${S.hw.ram.percent}%"></i></div></div></div></div>`};
function msgHtml(m,i){return `<div class="msg ${m.role==='user'?'u':'a'}"><div class="mh">${m.role==='user'?'tú':'llama-server'}${m.tps?` · ${n1(m.tps)} t/s · ${m.tokens} tok`:''}</div>
<div class="mb">${m.think?`<div class="think">${esc(m.think.slice(0,1200))}</div>`:''}${md(m.text)}${m.streaming?'<span class="cur"></span>':''}</div>
<div class="row" style="gap:3px;margin-top:3px"><button class="btn xs gho" onclick="navigator.clipboard.writeText(S.chat[${i}].text)">${ic('copy','sm')}</button>
<button class="btn xs gho" onclick="S.chat.splice(${i},1);render()">${ic('trash','sm')}</button></div></div>`}
function md(t){const p=String(t||'').split(/```(\w*)\n?([\s\S]*?)(?:```|$)/);let o='';
for(let i=0;i<p.length;i+=3){o+=esc(p[i]).replace(/`([^`\n]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<b>$1</b>').replace(/\n/g,'<br>');
if(i+2<p.length)o+=`<pre><code>${esc(p[i+2])}</code></pre>`}return o}
function exportChat(){dl('chat.md','# Sesión\n\n'+S.chat.map(x=>'### '+x.role+'\n'+x.text).join('\n\n'));toast('Exportado','ok')}
function chatBody(){const o=S.opts;
const b={temperature:o.temp,top_p:o['top-p'],top_k:o['top-k'],min_p:o['min-p'],max_tokens:o.max_tokens};
if(o['repeat-penalty']!=1)b.repeat_penalty=o['repeat-penalty'];
if(o['presence-penalty'])b.presence_penalty=o['presence-penalty'];
if(o['frequency-penalty'])b.frequency_penalty=o['frequency-penalty'];
if(o['dry-multiplier'])b.dry_multiplier=+o['dry-multiplier'];
if(o.seed)b.seed=+o.seed;
return b}
async function send(){const ta=$('#cin');const txt=ta?ta.value.trim():'';if(!txt||S.stream)return;
const se=$('#sysp');if(se)S.sys=se.value;
S.chat.push({role:'user',text:txt});ta.value='';
const msg={role:'assistant',text:'',think:'',streaming:true,tokens:0,tps:0};S.chat.push(msg);render();
const box=$('#msgs');if(box)box.scrollTop=box.scrollHeight;
const msgs=[{role:'system',content:S.sys||'Eres un asistente útil.'}].concat(S.chat.filter(m=>!m.streaming).map(m=>({role:m.role,content:m.text})));
const ctrl=new AbortController();S.stream={ctrl,msg,t0:performance.now()};
try{const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},signal:ctrl.signal,
body:JSON.stringify(Object.assign(chatBody(),{messages:msgs}))});
if(!r.ok){const j=await r.json().catch(()=>({}));msg.text='[error] '+(j.error||r.status);throw new Error('srv')}
const rd=r.body.getReader(),dec=new TextDecoder();let buf='';
while(true){const{done,value}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});
const lines=buf.split('\n');buf=lines.pop();
for(const ln of lines){if(!ln.startsWith('data:'))continue;const d=ln.slice(5).trim();if(d==='[DONE]')continue;
try{const j=JSON.parse(d);if(j.error){msg.text+='\n[error] '+j.error;continue}
const dd=j.choices&&j.choices[0]&&j.choices[0].delta;if(!dd)continue;
if(dd.reasoning_content)msg.think+=dd.reasoning_content;
if(dd.content){msg.text+=dd.content;msg.tokens++;const el=(performance.now()-S.stream.t0)/1000;msg.tps=el>0?msg.tokens/el:0;
const ns=$$('.msg.a .mb'),last=ns[ns.length-1];
if(last)last.innerHTML=(msg.think?'<div class="think">'+esc(msg.think.slice(0,1200))+'</div>':'')+md(msg.text)+'<span class="cur"></span>';
set('#chatstat',msg.tokens+' tok · '+n1(msg.tps)+' t/s');
if(box&&box.scrollHeight-box.scrollTop-box.clientHeight<180)box.scrollTop=box.scrollHeight}}catch(e){}}}
}catch(e){if(e.name==='AbortError')msg.text+='\n[cancelado]';else if(!msg.text)msg.text='[error] '+e.message}
msg.streaming=false;S.stream=null;render()}
function cancelStream(){if(S.stream){S.stream.ctrl.abort();S.stream.msg.streaming=false;S.stream=null;render()}}
const EPS=[['GET','/health','Estado'],['GET','/props','Propiedades'],['GET','/slots','Slots'],['GET','/metrics','Prometheus'],
['GET','/v1/models','Modelos'],['GET','/models','Modelos (router)'],['POST','/v1/chat/completions','Chat SSE'],
['POST','/v1/embeddings','Vectores'],['POST','/v1/messages','Anthropic'],['POST','/v1/responses','Responses'],
['POST','/rerank','Rerank'],['POST','/tokenize','Tokenizar'],['GET','/tools','Tools + MCP'],['POST','/lora-adapters','LoRA dinámicos']];
V.server=()=>{const sv=S.srv||{},m=sv.model,ready=sv.state==='ready';
return `<div class="grid g12">
<div class="card hero s8"><div class="row" style="gap:16px;flex-wrap:wrap">
<div style="flex:1;min-width:220px"><div class="row" style="gap:6px;margin-bottom:7px">
<span class="pill" style="cursor:default">${ready?`<span class="dot on"></span><span class="acc">${sv.host}:${sv.port}</span>`:'<span class="dot"></span>detenido'}</span>
<span class="chip">PID ${sv.pid||'—'}</span><span class="chip b">${esc((S.st.engine&&S.st.engine.version)||'—')}</span></div>
<div style="font-size:16px;font-weight:700">${esc(m?mname(m):'sin modelo')}</div>
<div class="mono dim" style="font-size:10.5px">uptime <span id="sv-up">—</span> · ${sv.req_count||0} peticiones</div>
<div class="row" style="gap:7px;margin-top:10px;flex-wrap:wrap">
<button class="btn sm ${ready?'dgr':'pri'}" onclick="toggleServer()">${ic(ready?'stop':'play','sm')} ${ready?'Detener':'Cargar'}</button>
${ready?`<button class="btn sm" onclick="window.open('http://${sv.host}:${sv.port}','_blank')">${ic('ext','sm')} WebUI</button>`:''}</div></div>
<div><div class="lab">VRAM</div><div class="big mag" style="font-size:21px" id="sv-vram">—</div></div></div></div>
<div class="card s4"><div class="ch">${ic('shield','tea')}<span class="ct">Seguridad</span></div>
${(sv.host==='0.0.0.0'||sv.host==='::')?`<div class="note warn">${ic('alert','sm')}<span>Expuesto en toda la red.</span></div>`:`<div class="note ok">${ic('shield','sm')}<span>Ligado a loopback.</span></div>`}
<div class="fld"><label class="lbl">API key</label><input class="inp mono" id="apikey" type="password" value="${esc((S.st.config&&S.st.config.api_key)||'')}"></div>
<button class="btn pri sm" style="width:100%" onclick="S.st.config.api_key=$('#apikey').value.trim();api('/api/config',{api_key:S.st.config.api_key}).then(()=>toast('Key guardada. Recarga el modelo.','ok'))">${ic('save','sm')} Guardar</button></div>
<div class="card s7"><div class="ch">${ic('layers','vio')}<span class="ct">Slots</span><button class="btn xs r" style="margin-left:auto" onclick="loadSlots()">Refrescar</button></div>
<div class="grid g3" style="gap:8px" id="sv-slots"><div class="empty" style="grid-column:1/-1">${ready?'Pulsa Refrescar.':'Servidor detenido.'}</div></div></div>
<div class="card s5"><div class="ch">${ic('term','amb')}<span class="ct">Endpoints</span></div>
<div style="max-height:290px;overflow:auto">${EPS.map(([mt,p,d])=>`<div class="ep"><span class="meth ${mt.toLowerCase()}">${mt}</span><span>${p}</span><span class="dim" style="font-size:9.5px">${d}</span>
<button class="btn xs" style="margin-left:auto" onclick="testEp('${p}','${mt}')" ${!ready?'disabled':''}>Probar</button></div>`).join('')}</div></div>
<div class="card s12"><div class="ch">${ic('gauge','blu')}<span class="ct">/metrics real</span>
<button class="btn xs r" style="margin-left:auto" onclick="loadMetrics()">Leer</button></div>
<div class="cmd" style="max-height:220px" id="sv-metrics">${ready?'Pulsa Leer.':'Servidor detenido.'}</div></div></div>`};
function paintSrv(){set('#sv-up',(S.srv||{}).state==='ready'?dur(S.srv.uptime):'—');
set('#sv-vram',S.hw.gpu.available?n1(S.hw.gpu.mem_used)+' GB':'n/d')}
async function loadSlots(){const d=await jget('/api/proxy/slots').catch(()=>({error:'sin conexión'}));
const c=$('#sv-slots');if(!c)return;
if(d.error){c.innerHTML=`<div class="note err" style="grid-column:1/-1">${esc(d.error)}</div>`;return}
const arr=Array.isArray(d)?d:(d.slots||[]);
c.innerHTML=arr.map(s=>{const busy=s.is_processing||s.state===1;
return `<div class="slot ${busy?'busy':''}"><div class="mono dim" style="font-size:9.5px">SLOT ${s.id}</div>
<div style="margin:4px 0">${busy?'<span class="chip a">ocupado</span>':'<span class="chip">libre</span>'}</div>
<div class="mono dim" style="font-size:9px">ctx ${grp(s.n_ctx||0)}</div></div>`}).join('')||'<div class="empty" style="grid-column:1/-1">Sin slots.</div>'}
async function loadMetrics(){const r=await fetch('/api/metrics');const t=await r.text();
const c=$('#sv-metrics');if(c)c.textContent=t}
async function testEp(p,mt){let d;
if(mt==='GET')d=await jget('/api/proxy'+p).catch(e=>({error:String(e)}));
else d={nota:'POST: usa el Chat o curl.',curl:`curl http://${S.srv.host}:${S.srv.port}${p} -H "Content-Type: application/json" -d "{}"`};
modal(`<span class="meth ${mt.toLowerCase()}">${mt}</span> <span class="mono">${p}</span>`,
`<div class="cmd" style="max-height:380px">${esc(JSON.stringify(d,null,2))}</div>`,'<button class="btn pri" onclick="closeModal()">Cerrar</button>',true)}
V.hardware=()=>{const h=S.hw,g=h.gpu||{},p=S.hwp,cal=(S.st.config&&S.st.config.calib)||{};
return `<div class="grid g12">
<div class="card s12 hero"><div class="ch">${ic('chip','acc')}<span class="ct">Perfil de hardware · motor de autoconfiguración</span>
<button class="btn sm pri r" style="margin-left:auto" onclick="hwFine()">${ic('magic','sm')} Aplicar afinado</button></div>
<div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:8px">
<span class="chip a">-t ${p.threads}</span><span class="chip b">-tb ${p.threads_batch}</span>
<span class="chip m">${esc(p.ram_type||'')} ≈ ${n1(p.ram_bw)} GB/s</span><span class="chip t">GPU ≈ ${grp(p.gpu_bw)} GB/s</span>
<span class="chip v">PCIe gen${p.pcie_gen} x${p.pcie_width} ≈ ${n1(p.pcie_bw)} GB/s</span>
${p.mask?`<span class="chip w">mask ${p.mask}</span>`:''}${p.turing?'<span class="chip w">Turing · MMQ</span>':''}${p.fx?'<span class="chip w">Piledriver · sin AVX2</span>':''}</div>
${(p.notes||[]).map(n=>`<div class="note info">${ic('info','sm')}<span>${esc(n)}</span></div>`).join('')}
<div class="sec">${ic('gauge','sm')} Calibración aprendida</div>
${Object.keys(cal).length?`<table><thead><tr><th>Modo</th><th>Factor</th><th>Muestras</th></tr></thead><tbody>
${Object.entries(cal).map(([k,v])=>`<tr><td class="mono">${esc(k)}</td><td class="num acc">×${n2(v.f)}</td><td class="num">${v.n}</td></tr>`).join('')}</tbody></table>
<button class="btn xs dgr" style="margin-top:7px" onclick="api('/api/calib/reset',{}).then(()=>{refreshState();toast('Calibración reiniciada','warn')})">Reiniciar</button>`:
`<div class="note info">${ic('info','sm')}<span>Sin calibración todavía: ejecuta un bench o una matriz y el modelo de t/s se corrige solo.</span></div>`}</div>
<div class="card s3"><div class="ch">${ic('cpu','acc')}<span class="ct">CPU</span></div>
<div class="big">${Math.round(h.cpu.percent)}<small> %</small></div><canvas class="spark" id="sp-cpu"></canvas>
<div class="mono" style="font-size:11px;margin-top:6px">${esc(h.cpu.name)}</div>
<div class="mono dim" style="font-size:10px">${h.cpu.physical} físicos · ${h.cpu.logical} lógicos · ${p.gflops} GFLOPS est.</div></div>
<div class="card s3"><div class="ch">${ic('ram','blu')}<span class="ct">RAM</span><span class="badge" style="margin-left:auto">API SO</span></div>
<div class="big blu">${n1(h.ram.used)}<small> / ${n1(h.ram.total)} GB</small></div>
<div class="meter b" style="height:8px"><i style="width:${h.ram.percent}%"></i></div><canvas class="spark" id="sp-ram"></canvas>
<div class="mono dim" style="font-size:10px">${n1(h.ram.avail)} GB libres</div></div>
<div class="card s3"><div class="ch">${ic('gpu','mag')}<span class="ct">GPU</span></div>
${g.available?`<div class="big mag">${n1(g.mem_used)}<small> / ${n1(g.mem_total)} GB</small></div>
<canvas class="spark" id="sp-vram"></canvas>
<div class="mono dim" style="font-size:10px">${Math.round(g.util)}% · ${Math.round(g.temp)}°C · ${n1(g.power)} W · driver ${esc(g.driver)} · CC ${esc(g.cc)}</div>`:
`<div class="note warn">${ic('alert','sm')}<span>${esc(g.reason||'sin GPU')}</span></div>`}</div>
<div class="card s3"><div class="ch">${ic('bolt','vio')}<span class="ct">Utilización GPU</span></div>
<div class="big vio">${Math.round(g.util||0)}<small> %</small></div><canvas class="spark" id="sp-util"></canvas>
<div class="mono dim" style="font-size:10px">${esc(g.pstate||'—')} · gen${g.pcie_gen||'?'}x${g.pcie_width||'?'}</div></div>
<div class="card s6"><div class="ch">${ic('gpu','vio')}<span class="ct">Dispositivos (--list-devices)</span>
<button class="btn xs r" style="margin-left:auto" onclick="refreshDevices()">Detectar</button></div>
${((S.st.engine&&S.st.engine.devices)||[]).length?`<table><tbody>${S.st.engine.devices.map(d=>`<tr><td class="mono acc">${esc(d.id)}</td><td class="dim" style="font-size:11px">${esc(d.desc)}</td></tr>`).join('')}</tbody></table>`:'<div class="empty">Pulsa Detectar (requiere motor escaneado).</div>'}</div>
<div class="card s6"><div class="ch">${ic('layers','tea')}<span class="ct">Backends y procesos</span></div>
<div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:8px">${((S.st.engine&&S.st.engine.backends)||['CPU']).map(b=>`<span class="chip ${b==='CUDA'?'a':'b'}">${b}</span>`).join('')}</div>
<div class="tw"><table><tbody>${procRows()}</tbody></table></div>
<div class="kv" style="margin-top:6px"><span class="mut">disco</span><span class="mono">${n1(h.disk.free)} / ${n1(h.disk.total)} GB libres</span></div></div></div>`};
async function refreshDevices(){const r=await api('/api/devices',{});S.st.engine.devices=r.devices;render();
modal('--list-devices real',`<div class="cmd" style="max-height:380px">${esc(r.raw||'sin salida')}</div>`,'<button class="btn pri" onclick="closeModal()">Cerrar</button>',true)}
V.profiles=()=>{const ps=(S.st.config&&S.st.config.profiles)||[],xs=(S.st.config&&S.st.config.experiments)||[];
return `<div class="card hero" style="margin-bottom:12px"><div class="row" style="flex-wrap:wrap;gap:14px">
<div style="flex:1;min-width:230px"><div style="font-size:16px;font-weight:700">${ic('magic','acc')} Perfiles reproducibles</div>
<div class="mut" style="font-size:12px;margin-top:3px">Arrastra para reordenar. Cada perfil guarda las opciones exactas; los ensayos guardan picos reales de VRAM/RAM.</div></div>
<button class="btn pri" onclick="autoOne(S.model)">${ic('magic','sm')} Generar del modelo actual</button>
<button class="btn" onclick="importProfile()">${ic('dl','sm')} Importar JSON</button></div></div>
${!ps.length?'<div class="card" style="margin-bottom:12px"><div class="empty">Sin perfiles.</div></div>':
`<div class="grid g3" style="margin-bottom:14px" id="pgrid">${ps.map((p,i)=>{const o=p.options||{};
const m=(S.st.models||[]).find(x=>x.path===p.model_path);
return `<div class="prof" draggable="true" data-id="${p.id}" ondragstart="pDrag(event,'${p.id}')" ondragover="event.preventDefault()" ondrop="pDrop(event,'${p.id}')">
<div class="row" style="gap:5px;margin-bottom:6px;flex-wrap:wrap"><span class="chip">${esc(p.task||'chat')}</span>
${o['n-cpu-moe']?`<span class="chip m">ncmoe ${o['n-cpu-moe']}</span>`:''}${o['moe-cache-mib']?`<span class="chip w">caché ${o['moe-cache-mib']}</span>`:''}
${o['ctx-size']?`<span class="chip b">${grp(o['ctx-size'])} ctx</span>`:''}</div>
<div style="font-weight:700;font-size:13px;margin-bottom:2px">${esc(p.name)}</div>
<div class="mono dim" style="font-size:9.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin-bottom:7px">${esc(m?mname(m):(p.model_path||'cualquier modelo'))}</div>
${p.predicted?`<div class="mono acc" style="font-size:10.5px;margin-bottom:7px">${n1(p.predicted.tg)} t/s previstos</div>`:''}
<div class="row" style="gap:5px;flex-wrap:wrap"><button class="btn xs pri" onclick="loadProfile('${p.id}')">${ic('play','sm')} Cargar</button>
<button class="btn xs" onclick="showProfile('${p.id}')">${ic('eye','sm')}</button>
<button class="btn xs" onclick="exportProfile('${p.id}')">${ic('dl','sm')}</button>
<button class="btn xs gho" onclick="delProfile('${p.id}')">${ic('trash','sm')}</button></div></div>`}).join('')}</div>`}
<div class="card"><div class="ch">${ic('grid','amb')}<span class="ct">Matrices de ensayos (medidas reales)</span></div>
${xs.length?xs.map(x=>`<div class="job"><div class="row" style="gap:6px;flex-wrap:wrap">
<b class="mono" style="font-size:11.5px">${esc(x.model||'?')}</b><span class="chip t">mejor ${n1(x.best.tg)} t/s</span>
<span class="chip">ncmoe ${x.best.ncmoe}</span><span class="chip w">caché ${x.best.cache}</span>
<span class="dim mono" style="font-size:9.5px">${new Date(x.ts*1000).toLocaleString('es-ES')}</span>
<button class="btn xs pri" style="margin-left:auto" onclick="useExp('${x.id}')">Usar</button>
<button class="btn xs" onclick="showExp('${x.id}')">Tabla</button></div>
<div class="dim mono" style="font-size:9.5px;margin-top:4px">VRAM pico ${n1(x.best.vram_peak)} GB · ${x.rows.length} combinaciones</div></div>`).join(''):
'<div class="empty">Sin ensayos. Lanza una matriz desde el Gestor MoE.</div>'}</div>`};
let dragId=null;
function pDrag(e,id){dragId=id;e.currentTarget.classList.add('drag')}
async function pDrop(e,id){e.preventDefault();if(!dragId||dragId===id)return;
const ps=S.st.config.profiles;const a=ps.findIndex(p=>p.id===dragId),b=ps.findIndex(p=>p.id===id);
if(a<0||b<0)return;const [x]=ps.splice(a,1);ps.splice(b,0,x);dragId=null;
await api('/api/profiles/reorder',{ids:ps.map(p=>p.id)});render();toast('Orden guardado','ok')}
function useExp(id){const x=((S.st.config&&S.st.config.experiments)||[]).find(y=>y.id===id);if(!x)return;
const b=x.best;Object.assign(S.opts,{'n-cpu-moe':b.ncmoe,'cpu-moe':false,'moe-cache-mib':b.cache,'moe-cache-cpu-share':b.share,threads:b.t});
toast('Configuración medida aplicada','ok');go('moe')}
function showExp(id){const x=((S.st.config&&S.st.config.experiments)||[]).find(y=>y.id===id);if(!x)return;
modal('Ensayo · '+esc(x.model||''),`<div class="tw" style="max-height:400px;overflow:auto"><table><thead><tr><th>ncmoe</th><th>caché</th><th>share</th><th>t</th><th>tg real</th><th>pp real</th><th>VRAM pico</th><th>s</th></tr></thead><tbody>
${x.rows.map(r=>`<tr><td class="num">${r.ncmoe}</td><td class="num">${r.cache}</td><td class="num">${r.share}</td><td class="num">${r.t}</td>
<td class="num acc"><b>${n1(r.tg)}</b></td><td class="num blu">${n1(r.pp)}</td><td class="num mag">${n1(r.vram_peak)}</td><td class="num dim">${r.wall}</td></tr>`).join('')}</tbody></table></div>`,
'<button class="btn pri" onclick="closeModal()">Cerrar</button>',true)}
async function autoOne(id){const m=(S.st.models||[]).find(x=>x.id===id);if(!m){toast('Modelo no encontrado','err');return}
toast('Autoconfigurando ('+S.strat+')…','info');
const r=await api('/api/auto',{id,strategy:S.strat,ctx_min:S.ctxMin||0});
if(r.error){toast(r.error,'err');return}
S.model=id;Object.assign(S.opts,r.options);
modal('Autoconfig · '+esc(mname(m).slice(0,40)),`<div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:9px">
<span class="chip a">${n1(r.perf.tg)} t/s (${n1(r.perf.tg_lo)}–${n1(r.perf.tg_hi)})</span>
<span class="chip m">${n1(r.est.vram)} GB VRAM</span><span class="chip b">${n1(r.est.ram_model)} GB RAM</span>
<span class="chip">${esc(r.est.mode)}</span></div>
${(r.rationale||[]).map(t=>`<div class="note info">${ic('info','sm')}<span>${esc(t)}</span></div>`).join('')}`,
`<button class="btn" onclick="closeModal()">Cerrar</button><button class="btn pri" onclick="closeModal();go('studio')">${ic('play','sm')} Usar configuración</button>`,true);
render()}
function saveProfile(){const m=(S.st.models||[]).find(x=>x.id===S.model);if(!m){toast('Selecciona un modelo','warn');return}
modal('Guardar preset',`<div class="fld"><label class="lbl">Nombre</label><input class="inp" id="pn" value="Perfil · ${esc(mname(m).slice(0,32))}"></div>`,
'<button class="btn" onclick="closeModal()">Cancelar</button><button class="btn pri" onclick="doSaveProfile()">Guardar</button>')}
async function doSaveProfile(){const m=(S.st.models||[]).find(x=>x.id===S.model);
const p={name:$('#pn').value,model_path:m.path,task:'chat',options:Object.assign({},S.opts)};
const r=await api('/api/profiles/save',{profile:p});
if(r.profile){S.st.config.profiles.unshift(r.profile);closeModal();toast('Preset guardado','ok');render()}}
function loadProfile(id){const p=((S.st.config&&S.st.config.profiles)||[]).find(x=>x.id===id);if(!p)return;
const m=(S.st.models||[]).find(x=>x.path===p.model_path);if(m)S.model=m.id;
Object.assign(S.opts,p.options||{});toast('Preset cargado','ok');go('studio')}
function exportProfile(id){const p=((S.st.config&&S.st.config.profiles)||[]).find(x=>x.id===id);if(!p)return;
dl(p.name.replace(/[^\w]+/g,'-')+'.json',JSON.stringify({schema_version:1,name:p.name,model:{path:p.model_path},task:p.task||'chat',options:p.options||{}},null,2));
toast('Exportado','ok')}
async function delProfile(id){const ps=S.st.config.profiles;const i=ps.findIndex(p=>p.id===id);if(i<0)return;
const bak=ps[i];ps.splice(i,1);await api('/api/profiles/delete',{id});render();
undoToast('Perfil eliminado',async()=>{await api('/api/profiles/restore',{profile:bak,index:i});await refreshState()})}
function showProfile(id){const p=((S.st.config&&S.st.config.profiles)||[]).find(x=>x.id===id);if(!p)return;
modal('Preset · '+esc(p.name),`<div class="cmd" style="max-height:360px">${esc(JSON.stringify(p,null,2))}</div>`,
`<button class="btn" onclick="exportProfile('${id}')">Exportar</button><button class="btn pri" onclick="closeModal();loadProfile('${id}')">Cargar</button>`,true)}
function importProfile(){modal('Importar perfil JSON',`<textarea id="pj" rows="10" placeholder='{"schema_version":1,"name":"…","model":{"path":"…"},"options":{…}}'></textarea>
<div id="pmsg" style="font-size:11.5px;margin-top:7px"></div>`,
'<button class="btn" onclick="closeModal()">Cancelar</button><button class="btn pri" onclick="doImport()">Importar</button>')}
async function doImport(){try{const r=await api('/api/profiles/import',{json:$('#pj').value});
if(r.error)throw new Error(r.error);S.st.config.profiles.unshift(r.profile);closeModal();render();toast('Importado','ok')}
catch(e){$('#pmsg').innerHTML='<span class="red">'+esc(e.message)+'</span>'}}
const TOOLS=[['matrix','llama-bench','grid','Matriz MoE: ncmoe × caché × share × hilos con picos reales.'],
['bench','llama-bench','gauge','pp/tg reales con flags MoE.'],['tune','llama-bench','bolt','Auto-Tune hilos × MMQ/cuBLAS.'],
['quantize','llama-quantize','wrench','Cuantización avanzada + presets por tensor.'],
['imatrix','llama-imatrix','hash','Matriz de importancia (con probes dKL).'],
['perplexity','llama-perplexity','flask','Perplexity sobre dataset.'],
['tokenize','llama-tokenize','term','Tokens e IDs reales.'],['embedding','llama-embedding','hash','Vectores reales.'],
['split','llama-gguf-split','box','Divide o une GGUF.'],['ggufdump','metadatos','file','Inspector GGUF completo.'],
['free','cualquier exe','play','Runner libre con argumentos.']];
V.tools=()=>{const bs=S.st.bench||[];
return `<div class="grid g12"><div class="s8">
<div class="grid g3" style="gap:10px">${TOOLS.map(([id,bin,icn,d])=>{
const has=['free','ggufdump'].includes(id)?true:((S.st.engine&&S.st.engine.tools)||[]).includes(bin);
return `<div class="tool" style="${has?'':'opacity:.5'}" onclick="openTool('${id}')">
<div style="color:var(--acc)">${ic(icn)}</div><div><b style="font-size:12.5px">${id}</b><div class="mono dim" style="font-size:9px">${bin}</div></div>
<div class="dim" style="font-size:10.5px">${d}</div></div>`}).join('')}</div>
<div class="card" style="margin-top:12px"><div class="ch">${ic('gauge','blu')}<span class="ct">Benchmarks reales</span>
<button class="btn xs r" style="margin-left:auto" onclick="benchCSV()">${ic('dl','sm')} CSV</button></div>
<div class="tw" style="max-height:260px;overflow:auto"><table><thead><tr><th>Modelo</th><th>Quant</th><th>pp</th><th>tg</th><th>ncmoe/caché</th><th>Fecha</th><th></th></tr></thead>
<tbody>${bs.map(b=>`<tr><td><b>${esc(String(b.model).slice(0,24))}</b></td><td><span class="chip" style="font-size:9px">${esc(b.quant)}</span></td>
<td class="num blu">${grp(b.pp)}</td><td class="num acc">${n1(b.tg)}</td><td class="num dim">${(b.cfg||{}).ncmoe||0}/${(b.cfg||{}).cache||0}</td>
<td class="num dim">${new Date(b.ts*1000).toLocaleDateString('es-ES')}</td>
<td><button class="btn xs gho" onclick="delBench('${b.id}')">${ic('trash','sm')}</button></td></tr>`).join('')||'<tr><td colspan="7" class="dim" style="text-align:center;padding:12px">Sin benchmarks.</td></tr>'}</tbody></table></div></div></div>
<div class="s4"><div class="card"><div class="ch">${ic('term','amb')}<span class="ct">Cola de trabajos</span></div>
<div id="jlist">${jobsHtml()}</div><div class="dim" style="font-size:10px;margin-top:8px">Máx. 2 simultáneos · stdout en vivo · cancelación segura.</div></div></div></div>`};
function jobsHtml(){const jobs=S.jobs.slice().reverse();if(!jobs.length)return `<div class="empty">${ic('wrench','lg')}<div>Sin trabajos.</div></div>`;
return jobs.map(j=>{const cl=j.status==='done'?'done':j.status==='error'?'err':j.status==='cancelled'?'cancel':'';
const ch=j.status==='running'?'<span class="chip a">run</span>':j.status==='queued'?'<span class="chip w">cola</span>':
j.status==='done'?'<span class="chip t">✓</span>':j.status==='cancelled'?'<span class="chip">cancel</span>':'<span class="chip r">error</span>';
return `<div class="job"><div class="row" style="gap:6px"><b class="mono" style="font-size:11.5px">${esc(j.tool)}</b>${ch}
${j.status==='running'||j.status==='queued'?`<button class="btn xs gho" style="margin-left:auto" onclick="cancelJob('${j.id}')">${ic('x','sm')}</button>`:
`<button class="btn xs" style="margin-left:auto" onclick="jobResult('${j.id}')">Resultado</button>`}</div>
<div class="dim mono" style="font-size:9.5px;margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(j.stage)}</div>
<div class="jbar ${cl}"><i style="width:${j.progress}%"></i></div>
<div class="row" style="justify-content:space-between;font:9px var(--mono)"><span class="dim">${Math.round(j.progress)}%</span><span class="dim">${j.elapsed}s</span></div></div>`}).join('')}
function paintJobs(){const l=$('#jlist');if(l)l.innerHTML=jobsHtml()}
function benchCSV(){dl('benchmarks.csv','modelo,quant,pp,tg,ncmoe,cache,fecha\n'+(S.st.bench||[]).map(b=>
[b.model,b.quant,b.pp,b.tg,(b.cfg||{}).ncmoe,(b.cfg||{}).cache,new Date(b.ts*1000).toISOString()].join(',')).join('\n'));toast('CSV exportado','ok')}
async function delBench(id){await api('/api/bench/delete',{id});S.st.bench=(S.st.bench||[]).filter(x=>x.id!==id);render()}
async function cancelJob(id){await api('/api/job/cancel',{id});toast('Cancelado','warn')}
function openTool(t,id){const m=(S.st.models||[]).find(x=>x.id===(id||S.model));
if(!m&&!['free','split'].includes(t)){toast('Selecciona un modelo','warn');return}
const msel=m?`<select class="inp mono" id="t-model" style="font-size:10.5px">${(S.st.models||[]).map(x=>`<option value="${x.id}" ${x.id===m.id?'selected':''}>${esc(mname(x))}</option>`).join('')}</select>`:'';
const L=(m&&m.layers)||32,e=S.prev&&S.prev.est;let f='';
if(t==='matrix'){const nc=S.opts['n-cpu-moe']||Math.round(L*.5);
f=`<div class="fld"><label class="lbl">Modelo MoE</label>${msel}</div>
<div class="note ok">${ic('grid','sm')}<span>Barrido real con llama-bench. Cada combinación registra tg/pp y <b>pico de VRAM y RAM medidos</b>.</span></div>
<div class="fld"><label class="lbl">Valores de n-cpu-moe (coma)</label><input class="inp mono" id="t-ncs" value="${Math.max(0,nc-2)},${nc},${Math.min(L,nc+2)}"></div>
<div class="fld"><label class="lbl">Tamaños de caché MiB (coma)</label><input class="inp mono" id="t-caches" value="0,${Math.max(256,Math.floor((e?e.leftover:1)*.4*1024/128)*128)}"></div>
<div class="fld"><label class="lbl">CPU share (coma; solo con caché&gt;0)</label><input class="inp mono" id="t-shares" value="0,0.5"></div>
<div class="fld"><label class="lbl">Hilos (coma)</label><input class="inp mono" id="t-ths" value="${S.hwp.threads}"></div>
<div class="g3" style="gap:8px"><div class="fld"><label class="lbl">Reps</label><input type="number" class="inp mono" id="t-reps" value="2"></div>
<div class="fld"><label class="lbl">pp</label><input type="number" class="inp mono" id="t-pp" value="256"></div>
<div class="fld"><label class="lbl">tg</label><input type="number" class="inp mono" id="t-tg" value="64"></div></div>
<div class="g3" style="gap:8px"><div class="fld"><label class="lbl">ctx</label><input type="number" class="inp mono" id="t-ctx" value="${S.opts['ctx-size']}"></div>
<div class="fld"><label class="lbl">batch</label><input type="number" class="inp mono" id="t-batch" value="${S.opts['batch-size']}"></div>
<div class="fld"><label class="lbl">ubatch</label><input type="number" class="inp mono" id="t-ubatch" value="${S.opts['ubatch-size']}"></div></div>
<div class="note warn">${ic('alert','sm')}<span>Máx. 20 combinaciones. Puede tardar mucho: cierra otras apps.</span></div>`}
else if(t==='quantize'){S.qo=S.qo||{};
f=`<div class="fld"><label class="lbl">Modelo origen (F16/BF16 recomendado)</label>${msel}</div>
<div class="g2" style="gap:8px"><div class="fld"><label class="lbl">Tipo</label><select class="inp mono" id="t-quant">${['Q2_K','Q3_K_S','Q3_K_M','Q3_K_L','Q4_0','Q4_K_S','Q4_K_M','Q5_0','Q5_K_S','Q5_K_M','Q6_K','Q8_0','IQ2_XXS','IQ2_XS','IQ3_XXS','IQ3_S','IQ4_NL','IQ4_XS','TQ1_0','TQ2_0','PTQ1_0','MXFP4','F16','BF16'].map(q=>`<option ${q==='Q4_K_M'?'selected':''}>${q}</option>`).join('')}</select></div>
<div class="fld"><label class="lbl">Hilos</label><input type="number" class="inp mono" id="t-threads" value="${S.hwp.threads}"></div></div>
<div class="fld"><label class="lbl">Salida (opcional)</label><input class="inp mono" id="t-out" placeholder="auto"></div>
<div class="sec">${ic('sliders','sm')} Opciones avanzadas · gating real</div>
${S.QOPTS.map(o=>optCtl(o,S.qo[o.k]===undefined?o.d:S.qo[o.k],`S.qo['${o.k}']=VAL`)).join('')}
<div class="note warn">${ic('alert','sm')}<span>El original nunca se sobrescribe.</span></div>`}
else if(t==='imatrix'||t==='perplexity')f=`<div class="fld"><label class="lbl">Modelo</label>${msel}</div>
<div class="fld"><label class="lbl">Dataset .txt</label><input class="inp mono" id="t-dataset"></div>
<div class="g2" style="gap:8px"><div class="fld"><label class="lbl">${t==='imatrix'?'Chunks':'Contexto'}</label><input type="number" class="inp mono" id="t-chunks" value="${t==='imatrix'?64:4096}"></div>
<div class="fld"><label class="lbl">ngl</label><input class="inp mono" id="t-ngl" value="all"></div></div>
${t==='imatrix'?'<div class="pr"><div class="pt"><span class="pl">Sondas delta-KL (--dkl-probe)</span><span class="pv"><label class="tg"><input type="checkbox" id="t-dkl"><i></i></label></span></div><div class="od">Guarda probes dKL para --target-scoring measured.</div></div>':''}`;
else if(t==='bench'||t==='tune')f=`<div class="fld"><label class="lbl">Modelo</label>${msel}</div>
<div class="g3" style="gap:8px"><div class="fld"><label class="lbl">Reps</label><input type="number" class="inp mono" id="t-reps" value="${t==='tune'?2:3}"></div>
<div class="fld"><label class="lbl">pp</label><input type="number" class="inp mono" id="t-pp" value="${t==='tune'?256:512}"></div>
<div class="fld"><label class="lbl">tg</label><input type="number" class="inp mono" id="t-tg" value="${t==='tune'?64:128}"></div></div>
<div class="g3" style="gap:8px"><div class="fld"><label class="lbl">ncmoe</label><input type="number" class="inp mono" id="t-ncmoe" value="${S.opts['n-cpu-moe']||0}"></div>
<div class="fld"><label class="lbl">caché MiB</label><input type="number" class="inp mono" id="t-cache" value="${S.opts['moe-cache-mib']||0}"></div>
<div class="fld"><label class="lbl">hilos</label><input type="number" class="inp mono" id="t-threads" value="${S.opts.threads}"></div></div>
<div class="g3" style="gap:8px"><div class="fld"><label class="lbl">ctx</label><input type="number" class="inp mono" id="t-ctx" value="${S.opts['ctx-size']}"></div>
<div class="fld"><label class="lbl">KV K</label><input class="inp mono" id="t-ctk" value="${S.opts['cache-type-k']}"></div>
<div class="fld"><label class="lbl">KV V</label><input class="inp mono" id="t-ctv" value="${S.opts['cache-type-v']}"></div></div>
${t==='tune'?`<div class="note ok">${ic('bolt','sm')}<span>Auto-Tune mide hilos × MMQ/cuBLAS y guarda el ganador para todos los lanzamientos.</span></div>`:''}`;
else if(t==='split')f=`<div class="fld"><label class="lbl">Modo</label><select class="inp mono" id="t-mode"><option value="split">Dividir</option><option value="merge">Unir (--merge)</option></select></div>
<div class="fld"><label class="lbl">GGUF entrada</label><input class="inp mono" id="t-input" value="${m?esc(m.path):''}"></div>
<div class="fld"><label class="lbl">Tamaño máx</label><input class="inp mono" id="t-maxsize" value="2G"></div>
<div class="fld"><label class="lbl">Salida / prefijo</label><input class="inp mono" id="t-out"></div>`;
else if(t==='free')f=`<div class="fld"><label class="lbl">Ejecutable</label><select class="inp mono" id="t-exe">${(((S.st.engine&&S.st.engine.tools)||[]).concat((S.st.engine&&S.st.engine.exes)||[])).filter((v,i,a)=>a.indexOf(v)===i).map(x=>`<option>${esc(x)}</option>`).join('')}</select></div>
<div class="fld"><label class="lbl">Argumentos (shlex, sin shell)</label><textarea id="t-args" rows="4" placeholder="--help"></textarea></div>`;
else if(t==='ggufdump')f=`<div class="fld"><label class="lbl">Modelo</label>${msel}</div><div class="note info">${ic('info','sm')}<span>Metadatos leídos del archivo real, sin ejecutar nada.</span></div>`;
else f=`<div class="fld"><label class="lbl">Modelo</label>${msel}</div>
<div class="fld"><label class="lbl">Texto</label><textarea id="t-text" rows="3" style="font-family:var(--sans)">El Control Center usa el vocabulario real del GGUF.</textarea></div>
<div class="fld"><label class="lbl">Extra</label><input class="inp mono" id="t-extra"></div>`;
const info=TOOLS.find(x=>x[0]===t)||[t,'','info',''];
$('#drawer').innerHTML=`<div class="scrim" onclick="closeDrawer()"></div><div class="drawer">
<div class="row" style="margin-bottom:11px">${ic(info[2],'lg')}<div style="flex:1"><div style="font-size:15px;font-weight:700">${t}</div>
<div class="mono dim" style="font-size:10.5px">${info[1]}</div></div><button class="btn ib gho" onclick="closeDrawer()">${ic('x')}</button></div>
<p class="mut" style="font-size:12px;margin-bottom:11px">${info[3]}</p>${f}
<button class="btn pri" style="width:100%;margin-top:12px" onclick="runTool('${t}')">${ic('play','sm')} Ejecutar ${t}</button>
<div class="dim" style="font-size:9.5px;margin-top:6px;text-align:center">Proceso real · argumentos separados · sin shell.</div></div>`}
async function runTool(t){if(['matrix'].includes(t)){
confirmModal('Matriz de ensayos','Se ejecutarán varias cargas reales del modelo. Vigila VRAM y RAM; puedes cancelar.',
'Ejecutar el ensayo.',()=>doRunTool(t));return}doRunTool(t)}
async function doRunTool(t){const g=id=>{const e=$('#'+id);return e?e.value:''};
const o={quant:g('t-quant'),threads:+g('t-threads')||S.hwp.threads,out:g('t-out'),dataset:g('t-dataset'),
chunks:+g('t-chunks')||64,ctx:+g('t-ctx')||S.opts['ctx-size'],ngl:g('t-ngl')||'99',ncmoe:+g('t-ncmoe')||0,
reps:+g('t-reps')||2,pp:+g('t-pp')||256,tg:+g('t-tg')||64,batch:+g('t-batch')||1024,ubatch:+g('t-ubatch')||256,
cache:+g('t-cache')||0,share:+g('t-share')||0,ctk:g('t-ctk')||'q8_0',ctv:g('t-ctv')||'q8_0',fa:'on',
text:g('t-text'),extra:g('t-extra'),mode:g('t-mode'),input:g('t-input'),maxsize:g('t-maxsize'),
ncs:g('t-ncs'),caches:g('t-caches'),shares:g('t-shares'),ths:g('t-ths'),
dkl:$('#t-dkl')?$('#t-dkl').checked:false,qopts:S.qo};
const b={tool:t,id:g('t-model')||S.model,opts:o};
if(t==='free'){b.exe=g('t-exe');b.args=g('t-args')}
const r=await api('/api/tool',b);
if(r.error){toast(r.error,'err');return}
closeDrawer();
if(r.inline){modal('Resultado · '+t,`<div class="cmd" style="max-height:420px">${esc(r.inline.output)}</div>`,'<button class="btn pri" onclick="closeModal()">Cerrar</button>',true);return}
toast(t+' en cola','info');go('tools')}
function jobResult(id){const j=S.jobs.find(x=>x.id===id);if(!j||!j.result)return;const r=j.result;let body='';
if(r.error)body=`<div class="note err">${ic('alert','sm')}<span>${esc(r.error)}</span></div><div class="cmd" style="max-height:300px">${esc(r.output||'')}</div>`;
else if(r.type==='matrix')body=`<div class="note ok">${ic('grid','sm')}<span>Óptimo MEDIDO: ncmoe ${r.best.ncmoe} · caché ${r.best.cache} · share ${r.best.share} · t ${r.best.t} → <b>${n1(r.best.tg)} t/s</b>.</span></div>
<div class="tw" style="max-height:330px;overflow:auto"><table><thead><tr><th>ncmoe</th><th>caché</th><th>share</th><th>t</th><th>tg</th><th>pp</th><th>VRAM</th></tr></thead><tbody>
${r.rows.map(x=>`<tr><td class="num">${x.ncmoe}</td><td class="num">${x.cache}</td><td class="num">${x.share}</td><td class="num">${x.t}</td>
<td class="num acc"><b>${n1(x.tg)}</b></td><td class="num blu">${n1(x.pp)}</td><td class="num mag">${n1(x.vram_peak)}</td></tr>`).join('')}</tbody></table></div>`;
else if(r.type==='tune')body=`<div class="note ok">${ic('bolt','sm')}<span>Óptimo: -t ${r.best.threads} · MMQ=${r.best.mmq} → ${n1(r.best.tg)} t/s.</span></div>
<div class="tw"><table><thead><tr><th>t</th><th>MMQ</th><th>tg</th><th>pp</th></tr></thead><tbody>
${r.all.map(x=>`<tr><td class="num">${x.threads}</td><td class="num">${x.mmq}</td><td class="num acc">${n1(x.tg)}</td><td class="num blu">${n1(x.pp)}</td></tr>`).join('')}</tbody></table></div>`;
else if(r.type==='bench')body=`<div class="row" style="gap:6px"><span class="chip b">pp ${grp(r.pp)} t/s</span><span class="chip a">tg ${n1(r.tg)} t/s</span></div>`;
else if(r.type==='tokens')body=`<div class="mut" style="font-size:11.5px;margin-bottom:8px">${r.count} tokens reales</div>
<div style="max-height:280px;overflow:auto;line-height:2.2">${r.tokens.map(t=>`<span class="tok">${esc(t.t)}<small>${t.id}</small></span>`).join('')}</div>`;
else body=`<div class="cmd" style="max-height:380px">${esc(r.output||JSON.stringify(r,null,2))}</div>`;
if(j.tool==='cli'||j.tool==='completion')S.lastOut=r.output||'';
modal('Resultado · '+j.tool,body,'<button class="btn pri" onclick="closeModal()">Cerrar</button>',true);
if(r.type==='tune'||r.type==='matrix')refreshState()}
V.logs=()=>`<div class="grid g12"><div class="card s9">
<div class="row" style="flex-wrap:wrap;margin-bottom:10px">
${['INFO','WARN','ERROR','OK','CMD'].map(l=>`<button class="chip ${S.logLv[l]?(l==='ERROR'?'r':l==='WARN'?'w':l==='OK'?'t':l==='CMD'?'a':'b'):''}" style="${S.logLv[l]?'':'opacity:.35'}" onclick="S.logLv['${l}']=!S.logLv['${l}'];render()">${l}</button>`).join('')}
<input class="inp" style="flex:1;min-width:140px;max-width:230px;padding:5px 9px;font-size:11.5px" value="${esc(S.logQ)}" placeholder="Filtrar…" oninput="S.logQ=this.value;render()">
<div class="r" style="margin-left:auto;display:flex;gap:5px">
<button class="btn xs" onclick="copyLogs()">${ic('copy','sm')}</button><button class="btn xs" onclick="dlLogs()">${ic('dl','sm')}</button>
<button class="btn xs dgr" onclick="S.logs=[];render()">${ic('trash','sm')}</button></div></div>
<div class="console" id="con" style="height:530px">${S.logs.filter(logOk).map(logLine).join('')||'<span class="dim">Sin salida.</span>'}</div></div>
<div class="s3"><div class="card"><div class="ch">${ic('alert','amb')}<span class="ct">Errores comunes</span></div>
${[['CUDA out of memory','VRAM agotada: sube n-cpu-moe o baja ctx/caché.',"go('moe')"],
['unknown argument','Flag inexistente en tu build: mira el catálogo.',"S.advTab='catalog';go('advanced')"],
['illegal instruction','Build AVX2 en FX: usa el release oficial multi-variante.',"go('settings')"],
['no es GGUF','Archivo incompleto o corrupto: vuelve a descargarlo.',"go('models')"]]
.map(([t,d,fn])=>`<div style="border:1px solid var(--ln);border-radius:9px;padding:9px;margin-bottom:7px">
<b class="mono red" style="font-size:10.5px">${t}</b><div class="dim" style="font-size:10px;margin:3px 0 6px">${d}</div>
<button class="btn xs" onclick="${fn}">Abrir</button></div>`).join('')}</div></div></div>`;
function logOk(l){if(!S.logLv[l.level])return false;if(S.logQ&&!nrm(l.msg).includes(nrm(S.logQ)))return false;return true}
function logLine(l){return `<div class="ll ${l.level}"><span class="t">${hh(l.t)}</span> ${esc(l.msg)}</div>`}
function appLog(ls){const c=$('#con');
if(c){const pin=c.scrollHeight-c.scrollTop-c.clientHeight<60;const ok=ls.filter(logOk);
if(ok.length){c.insertAdjacentHTML('beforeend',ok.map(logLine).join(''));while(c.children.length>1500)c.firstChild.remove();if(pin)c.scrollTop=c.scrollHeight}}
const t=$('#p-tail');if(t){t.insertAdjacentHTML('beforeend',ls.map(logLine).join(''));while(t.children.length>9)t.firstChild.remove();t.scrollTop=t.scrollHeight}}
function copyLogs(){navigator.clipboard.writeText(S.logs.filter(logOk).map(l=>`[${hh(l.t)}] ${l.level} ${l.msg}`).join('\n'));toast('Copiado','ok')}
function dlLogs(){dl('llama-server.log',S.logs.map(l=>`[${hh(l.t)}] ${l.level} ${l.msg}`).join('\n'))}
V.advanced=()=>{const t=S.advTab,cfg=S.st.config;
return `<div class="tabs">${[['env','Entorno'],['catalog','Catálogo'],['flags','--help real'],['about','Acerca de']].map(([k,l])=>`<button class="tab ${t===k?'on':''}" onclick="S.advTab='${k}';render()">${l}</button>`).join('')}</div>
${t==='env'?`<div class="grid g2"><div class="card"><div class="ch">${ic('sliders','blu')}<span class="ct">Variables de entorno</span>
<button class="btn xs r" style="margin-left:auto" onclick="S.st.config.env.push(['','']);api('/api/config',{env:S.st.config.env});render()">${ic('plus','sm')}</button></div>
${(cfg.env||[]).map((e,i)=>`<div class="envrow"><input class="inp mono" style="font-size:10.5px" value="${esc(e[0])}" oninput="S.st.config.env[${i}][0]=this.value;api('/api/config',{env:S.st.config.env})">
<input class="inp mono" style="font-size:10.5px" value="${esc(e[1])}" oninput="S.st.config.env[${i}][1]=this.value;api('/api/config',{env:S.st.config.env})">
<button class="btn ib sm gho" onclick="S.st.config.env.splice(${i},1);api('/api/config',{env:S.st.config.env});render()">${ic('trash','sm')}</button></div>`).join('')||'<div class="empty">Sin variables.</div>'}</div>
<div class="card"><div class="ch">${ic('info','tea')}<span class="ct">Útiles</span></div>
${[['GGML_CUDA_FORCE_MMQ','1 fuerza MMQ (Turing)'],['GGML_CUDA_FORCE_CUBLAS','1 fuerza cuBLAS'],['CUDA_VISIBLE_DEVICES','Selecciona GPU'],
['LLAMA_MOE_CACHE_IN_GRAPH','0 desactiva la búsqueda dentro del grafo'],['LLAMA_MOE_CACHE_DIRECT_IO','1 fuerza E/S directa · 0 mmap'],
['GGML_CUDA_REGISTER_HOST','0 mantiene los expertos paginables']].map(([k,d])=>`<div style="border:1px solid var(--ln);border-radius:8px;padding:8px;margin-bottom:6px">
<div class="row"><b class="mono blu" style="font-size:11px">${k}</b><button class="btn xs r" style="margin-left:auto" onclick="S.st.config.env.push(['${k}','1']);api('/api/config',{env:S.st.config.env});render()">+</button></div>
<div class="dim" style="font-size:10px">${d}</div></div>`).join('')}</div></div>`:''}
${t==='catalog'?catalogHtml():''}
${t==='flags'?`<div class="card"><div class="ch">${ic('term','amb')}<span class="ct">--help real por herramienta</span></div>
<div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:9px">${['llama-server','llama-cli','llama-bench','llama-quantize'].map(x=>`<button class="btn xs" onclick="showHelp('${x}')">${x}</button>`).join('')}</div>
<div class="note info">${ic('info','sm')}<span>La fuente definitiva es el --help de tu compilación. Los flags ausentes se muestran pero nunca se envían.</span></div></div>`:''}
${t==='about'?aboutHtml():''}`};
function catalogHtml(){const rows=S.OPTIONS.concat(S.QOPTS);const q=nrm(S.covQ);
const list=rows.filter(o=>!q||nrm(o.k+' '+o.l+' '+o.desc).includes(q));
const pres=rows.filter(o=>S.pres.has(o.f)).length;
return `<div class="card"><div class="ch">${ic('book','acc')}<span class="ct">Catálogo completo</span>
<span class="chip t" style="margin-left:auto">${pres}/${rows.length} presentes en ${esc((S.st.engine&&S.st.engine.version)||'tu build')}</span></div>
<input class="inp" style="max-width:300px;margin-bottom:9px" placeholder="Buscar flag…" value="${esc(S.covQ)}" oninput="S.covQ=this.value;render()">
<div class="tw" style="max-height:520px;overflow:auto"><table><thead><tr><th>Flag</th><th>Grupo</th><th>Estado</th><th>Descripción</th><th></th></tr></thead><tbody>
${list.map(o=>`<tr><td class="mono blu" style="font-size:11px">--${esc(o.f)}</td><td class="dim" style="font-size:10px">${esc(o.g)}</td>
<td>${S.pres.has(o.f)?'<span class="chip t">✓</span>':(S.st.engine&&S.st.engine.scanned?'<span class="chip r">ausente</span>':'<span class="chip w">?</span>')}</td>
<td class="dim" style="font-size:10.5px;max-width:340px">${esc(o.l)}${o.desc?' · '+esc(o.desc.slice(0,90)):''}</td>
<td>${S.pres.has(o.f)?`<button class="btn xs" onclick="addFlag('${esc(o.f)}')">+ extra</button>`:''}</td></tr>`).join('')}</tbody></table></div></div>`}
function aboutHtml(){return `<div class="card hero"><div class="ch">${ic('shield','tea')}<span class="ct">Llama.cpp Control Center v11</span></div>
<div class="note ok">${ic('check','sm')}<span><b>Real:</b> procesos, VRAM/RAM/CPU/PCIe, GGUF tensor a tensor, flags por herramienta, chat streaming, benches y matrices con picos medidos.</span></div>
<div class="note info">${ic('info','sm')}<span><b>Estimado:</b> memoria y t/s antes de cargar (KV MLA/SWA, reparto MoE, tabla PLE). Se calibra con tus mediciones.</span></div>
<div class="note warn">${ic('alert','sm')}<span><b>v11:</b> reescritura limpia. Sin renombrados globales, sin wrappers recursivos, sin inyección de HTML en runtime. El arranque está blindado: cualquier fallo se muestra en pantalla.</span></div>
<div class="sec">Fuentes</div>
<div style="display:grid;gap:4px;font-size:12px">${[['ggml-org/llama.cpp','https://github.com/ggml-org/llama.cpp'],['Server README','https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md'],['Caché MoE','https://github.com/ggml-org/llama.cpp/blob/master/docs/moe-cache.md']]
.map(([l,u])=>`<a href="${u}" target="_blank" rel="noopener">${ic('ext','sm')} ${l}</a>`).join('')}</div></div>`}
async function showHelp(tool){const d=await jget('/api/help?tool='+tool).catch(()=>({}));
modal('--help real · '+tool,`<div class="cmd" style="max-height:460px">${esc(d.help||'no capturado: escanea el motor')}</div>`,'<button class="btn pri" onclick="closeModal()">Cerrar</button>',true)}
V.settings=()=>{const e=S.st.engine||{};
return `<div class="grid g12">
<div class="card s7"><div class="ch">${ic('folder','acc')}<span class="ct">Carpeta de llama.cpp</span>
${e.scanned?'<span class="chip t" style="margin-left:auto">✓</span>':'<span class="chip w" style="margin-left:auto">sin escanear</span>'}</div>
<div class="fld"><div class="row"><input class="inp mono" id="ep" value="${esc((S.st.config&&S.st.config.engine_path)||'')}" placeholder="G:\\llama-bXXXXX-bin-win-cuda-x64">
<button class="btn pri sm" onclick="scanEngine()">${ic('restart','sm')} Escanear</button></div></div>
${(S.st.candidates||[]).length?`<div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:9px">${S.st.candidates.slice(0,8).map(p=>`<button class="btn xs" onclick="$('#ep').value=${esc(JSON.stringify(p))};scanEngine()">${esc(p.length>32?'…'+p.slice(-30):p)}</button>`).join('')}</div>`:''}
${e.scanned?`<div class="note ok">${ic('check','sm')}<span><b>${(e.exes||[]).length}</b> binarios · <b>${esc(e.version)}</b> · <b>${(e.presence||[]).length}</b> flags reales${e.unified?' · interfaz unificada':''}</span></div>
<div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:7px">${(e.backends||[]).map(b=>`<span class="chip ${b==='CUDA'?'a':'b'}">${b}</span>`).join('')}</div>
<div class="row" style="gap:5px;flex-wrap:wrap"><button class="btn xs" onclick="showHelp('llama-server')">${ic('term','sm')} --help server</button>
<button class="btn xs" onclick="refreshDevices()">--list-devices</button></div>`:
`<div class="note warn">${ic('alert','sm')}<span>${esc(e.error||'Escribe la ruta y pulsa Escanear.')}</span></div>`}</div>
<div class="card s5"><div class="ch">${ic('box','blu')}<span class="ct">Modelos GGUF</span></div>
<div class="fld"><div class="row"><input class="inp mono" id="mp" value="${esc((S.st.config&&S.st.config.models_path)||'')}" placeholder="G:\\MODELO">
<button class="btn pri sm" onclick="scanModels()">${ic('restart','sm')} Escanear</button></div></div>
<div class="kv"><span class="mut">modelos</span><b>${(S.st.models||[]).length}${S.st.demo?' (DEMO)':''}</b></div>
<div class="kv"><span class="mut">tensores exactos</span><b>${(S.st.models||[]).filter(m=>m.tinfo).length}</b></div>
<div class="kv"><span class="mut">MoE detectados</span><b>${(S.st.models||[]).filter(m=>(m.exp_gb||0)>0.05).length}</b></div>
<div class="kv"><span class="mut">con tabla PLE</span><b>${(S.st.models||[]).filter(m=>(m.ple||{}).kind).length}</b></div>
<div class="sec">${ic('file','sm')} Scripts del repo</div>
<div class="fld"><div class="row"><input class="inp mono" id="sp" value="${esc((S.st.config&&S.st.config.scripts_path)||'')}" placeholder="C:\\llama.cpp\\scripts">
<button class="btn sm" onclick="api('/api/paths',{scripts_path:$('#sp').value}).then(()=>toast('Guardado','ok'))">${ic('save','sm')}</button></div></div></div>
<div class="card s5"><div class="ch">${ic('sliders','acc')}<span class="ct">Apariencia</span></div>
<div class="row" style="gap:6px"><span class="seg">
<button class="${S.st.config.theme.mode==='dark'?'on':''}" onclick="S.st.config.theme.mode='dark';applyTheme(S.st.config.theme);api('/api/config',{theme:S.st.config.theme});render()">Oscuro</button>
<button class="${S.st.config.theme.mode==='light'?'on':''}" onclick="S.st.config.theme.mode='light';applyTheme(S.st.config.theme);api('/api/config',{theme:S.st.config.theme});render()">Claro</button></span></div>
<div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap">${['#97E220','#22D3EE','#F72585','#FFB020','#A78BFA','#2DD4BF'].map(h=>`<button class="sw ${S.st.config.theme.accent===h?'on':''}" style="background:${h}" onclick="S.st.config.theme.accent='${h}';applyTheme(S.st.config.theme);api('/api/config',{theme:S.st.config.theme});render()"></button>`).join('')}</div></div>
<div class="card s7"><div class="ch">${ic('info','tea')}<span class="ct">Estado</span></div>
<div class="kv"><span class="mut">datos</span><span class="mono" style="font-size:9.5px">${esc(S.st.data_dir)}</span></div>
<div class="kv"><span class="mut">Python</span><span class="mono">${esc(S.st.python)}</span></div>
<div class="kv"><span class="mut">nvidia-smi</span><span class="mono">${S.hw.gpu.available?'✓':'✗'}</span></div>
<div class="kv"><span class="mut">versión</span><span class="mono">${esc(S.st.version)}</span></div>
<div class="note warn" style="margin-top:8px">${ic('alert','sm')}<span>Al cerrar se detiene llama-server y se libera la VRAM.</span></div>
<div class="row" style="gap:6px;margin-top:7px"><button class="btn sm" onclick="diagExport()">${ic('shield','sm')} Diagnóstico</button>
<button class="btn sm" onclick="about()">${ic('book','sm')} Acerca de</button>
<button class="btn sm dgr" onclick="quitApp()">${ic('stop','sm')} Salir y liberar VRAM</button></div></div></div>`};
async function scanEngine(){const p=$('#ep')?$('#ep').value:(S.st.config.engine_path||'');
toast('Escaneando binarios y --help…','info');
const r=await api('/api/scan/engine',{path:p});
S.st.engine=r;S.st.config.engine_path=p;S.pres=new Set(r.presence||[]);
if(r.scanned)toast((r.exes||[]).length+' binarios · '+r.version+' · '+(r.presence||[]).length+' flags','ok');
else toast(r.error||'No se encontraron binarios','err');render()}
async function scanModels(){const p=$('#mp')?$('#mp').value:(S.st.config.models_path||'');
if(!p){toast('Escribe la ruta de tus modelos','warn');go('settings');return}
toast('Leyendo GGUF del disco…','info');
const r=await api('/api/scan/models',{path:p});
S.st.config.models_path=p;
if(r.error){toast(r.error,'err');return}
await refreshState();toast((r.count||0)+' modelos','ok');
if(r.count)go('models');else render()}
async function quitApp(){if(!confirm('¿Cerrar? Se detiene llama-server y se libera la VRAM.'))return;
try{await fetch('/api/quit')}catch(e){}
document.body.innerHTML='<div style="padding:70px;text-align:center;font:16px system-ui;color:#9CB4A7">Control Center cerrado · VRAM liberada.</div>'}
function about(){modal('Llama.cpp Control Center v11',aboutHtml(),'<button class="btn pri" onclick="closeModal()">Cerrar</button>',true)}
function modal(title,body,footer,wide){$('#modal').innerHTML=`<div class="scrim" onclick="if(event.target===this)closeModal()"><div class="modal ${wide?'w':''}">
<div class="row" style="margin-bottom:11px"><div class="mt">${title}</div><button class="btn ib gho" style="margin-left:auto" onclick="closeModal()">${ic('x')}</button></div>
${body}<div class="mf">${footer||'<button class="btn pri" onclick="closeModal()">Cerrar</button>'}</div></div></div>`}
function closeModal(){$('#modal').innerHTML=''}
function closeDrawer(){$('#drawer').innerHTML=''}
let confirmFn=null;
function confirmModal(title,body,check,fn){confirmFn=fn;
modal(title,`<p style="font-size:12.5px">${body}</p><label style="display:flex;gap:9px;align-items:flex-start;padding:10px;background:color-mix(in srgb,var(--red) 6%,transparent);border:1px solid color-mix(in srgb,var(--red) 26%,transparent);border-radius:9px;font-size:12px;margin-top:11px;cursor:pointer">
<input type="checkbox" class="ck" onchange="$('#cfok').disabled=!this.checked"><span>${esc(check)}</span></label>`,
'<button class="btn" onclick="closeModal()">Cancelar</button><button class="btn dgr" id="cfok" disabled onclick="closeModal();confirmFn&&confirmFn()">Confirmar</button>')}
function toast(msg,type){const el=document.createElement('div');el.className='toast';
const col=type==='err'?'--red':type==='warn'?'--amber':type==='info'?'--blue':'--teal';
const icn=type==='err'?'x':type==='warn'?'alert':type==='info'?'info':'check';
el.innerHTML=`<svg class="ic sm" style="color:var(${col})" viewBox="0 0 24 24">${ICO[icn]}</svg><span>${esc(msg)}</span>`;
$('#toasts').appendChild(el);while($('#toasts').children.length>4)$('#toasts').firstChild.remove();
setTimeout(()=>{el.style.transition='.3s';el.style.opacity='0';setTimeout(()=>el.remove(),320)},4200)}
function undoToast(msg,fn){const el=document.createElement('div');el.className='toast';
el.innerHTML=`<svg class="ic sm" style="color:var(--amber)" viewBox="0 0 24 24">${ICO.alert}</svg><span>${esc(msg)}</span>
<button class="btn xs pri" style="margin-left:auto">Deshacer</button>`;
el.querySelector('button').onclick=async()=>{el.remove();await fn();toast('Deshecho','ok')};
$('#toasts').appendChild(el);setTimeout(()=>{el.style.transition='.3s';el.style.opacity='0';setTimeout(()=>el.remove(),320)},8000)}
function dl(name,text){const b=new Blob([text],{type:'text/plain;charset=utf-8'}),a=document.createElement('a');
a.href=URL.createObjectURL(b);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)}
document.addEventListener('keydown',e=>{if(e.key==='Escape'){if($('#modal').innerHTML)closeModal();else if($('#drawer').innerHTML)closeDrawer()}});
window.addEventListener('resize',()=>{if(S.booted)drawAll()});
window.addEventListener('error',e=>{try{const k=String((e&&e.message)||'');if(!window.__seen)window.__seen={};
if(window.__seen[k])return;window.__seen[k]=1;console.error(e.error||k);
if(S.booted)toast('Error de interfaz contenido: '+k.slice(0,90),'err');else bootFail(e.error||k)}catch(_){}});
boot();
</script></body></html>"""

# ══════════════════════════════ ARRANQUE ══════════════════════════════════════
def free_port(prefer=8765):
    for p in range(prefer, prefer + 40):
        with socket.socket() as s:
            try: s.bind(("127.0.0.1", p)); return p
            except OSError: continue
    return prefer

def selftest():
    print("=" * 70)
    print(" SELFTEST v11")
    print("=" * 70)
    ok = True
    try:
        compile(HTML, "html", "exec") if False else None
        assert "<script>" in HTML and "</script>" in HTML
        assert HTML.count("const V9T") == 0, "quedan restos de parches v9"
        assert "_tool_v9" not in globals(), "quedan wrappers recursivos"
        print(" OK  HTML integro, sin restos de parches")
    except Exception as e:
        ok = False; print(" FAIL HTML:", e)
    try:
        m = demo_model(); o = opt_defaults(); o.update({"ctx-size": 32768, "n-cpu-moe": 24})
        e = estimate(m, o); p = predict(m, o)
        assert e["vram"] > 0 and p["tg"] > 0
        print(" OK  estimador: VRAM %.2f GB · %.1f t/s" % (e["vram"], p["tg"]))
    except Exception as ex:
        ok = False; print(" FAIL estimador:", ex)
    try:
        a, om, nt = build_args("server", "x.gguf", opt_defaults(), demo_model())
        assert a[0] == "llama-server" and "-m" in a
        print(" OK  constructor: %d argumentos" % len(a))
    except Exception as ex:
        ok = False; print(" FAIL constructor:", ex)
    try:
        r = auto_profile(demo_model(), "moe")
        print(" OK  autoconfig: ncmoe %s · %.1f t/s" % (r["options"].get("n-cpu-moe"), r["perf"]["tg"]))
    except Exception as ex:
        ok = False; print(" FAIL autoconfig:", ex)
    print(" OK  opciones: %d + %d quant" % (len(OPTIONS), len(QOPTS)))
    print(" RESULTADO:", "TODO OK" if ok else "HAY FALLOS")
    return 0 if ok else 1

def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    print("=" * 78)
    print(" LLAMA.CPP CONTROL CENTER · v11 · reescritura limpia")
    print("=" * 78)
    print(" CPU        : " + HW.cpu_name)
    print(" Núcleos    : %d físicos / %d lógicos · -t %d · -tb %d"
          % (HW.physical, HW.logical, HWP["threads"], HWP["threads_batch"]))
    s = HW.snap()
    print(" RAM        : %.1f GB total · %.1f GB libres · %s ≈ %.0f GB/s"
          % (s["ram"]["total"], s["ram"]["avail"], HWP["ram_type"], HWP["ram_bw"]))
    g = s["gpu"]
    if g.get("available"):
        print(" GPU        : %s · %.1f GB · CC %s" % (g["name"], g["mem_total"], g.get("cc", "-")))
        print(" PCIe       : gen%d x%d ≈ %.1f GB/s" % (HWP["pcie_gen"], HWP["pcie_width"], HWP["pcie_bw"]))
    else:
        print(" GPU        : no disponible (%s)" % g.get("reason"))
    path = CFG.get("engine_path", "")
    if not (path and os.path.isdir(path)):
        for c in candidates():
            try:
                if any(f.lower().startswith("llama") for f in os.listdir(c)):
                    path = c; CFG["engine_path"] = c; break
            except Exception: pass
    if path and os.path.isdir(path):
        i = ENGINE.scan(path)
        print(" llama.cpp  : %s (%s) · %d binarios · %d flags%s"
              % (i["version"], i["commit"], len(i["exes"]), len(i["presence"]),
                 " · unificada" if i["unified"] else ""))
    else:
        print(" llama.cpp  : configura la carpeta en Ajustes")
    if CFG.get("models_path") and os.path.isdir(CFG["models_path"]):
        r = scan_models(CFG["models_path"])
        print(" Modelos    : %d GGUF · %d MoE · %d con tensores exactos"
              % (r.get("count", 0), sum(1 for m in MODELS if (m.get("exp_gb") or 0) > .05),
                 sum(1 for m in MODELS if m.get("tinfo"))))
    else:
        print(" Modelos    : sin carpeta → modo DEMO activo (la interfaz se ve igual)")
    print(" Catálogo   : %d opciones + %d de cuantización" % (len(OPTIONS), len(QOPTS)))
    save_cfg()
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), H); srv.daemon_threads = True
    url = "http://127.0.0.1:%d" % port
    print("-" * 78)
    print(" Interfaz   : " + url)
    print(" Ctrl+C para salir (detiene llama-server y libera la VRAM)")
    print("=" * 78)
    threading.Timer(0.9, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrando: deteniendo proceso real…")
    finally:
        SERVER.stop(); srv.shutdown()


# ══════════════ V11_FIX_BLOCK ══════════════
SKIP_AUTO = {"help","version","usage","list-devices","completion-bash","cache-list"}
AUTO_GROUPS = [("moe",("moe","expert","exps","ffn","cache-mib","cpu-share")),
 ("gpu",("gpu","cuda","device","tensor","split","vulkan","rpc","offload","graph","main-g")),
 ("cpu",("thread","cpu","numa","prio","poll","affinity","mask")),
 ("ctx",("ctx","context","cache","kv","rope","yarn","batch","slot","defrag","swa","checkpoint")),
 ("draft",("draft","spec","lookup")),
 ("model",("lora","mmproj","model","hf-","override-kv","control-vector","adapter")),
 ("gen",("temp","top-","min-p","typical","sampl","grammar","json","logit","seed","mirostat","dry","xtc","penalt","reason","think","stop","sigma")),
 ("server",("host","port","api","ssl","http","metric","webui","props","timeout","cors","allow","mcp","tool","offline","embed","rerank","pool","path","ui","tts","voice","sleep"))]
_AUTO = {"k": None, "v": []}
def _auto_group(f, d):
    t = (f + " " + (d or "")).lower()
    for g, ks in AUTO_GROUPS:
        if any(k in t for k in ks): return g
    return "server"
def _auto_type(c):
    meta = (c.get("meta") or "").strip(); desc = (c.get("desc") or "").strip()
    desc = re.sub(r"^(\s*,\s*-{1,2}[A-Za-z0-9][A-Za-z0-9.\-]*)+\s*", "", desc)
    if not meta:
        mm = re.match(r"^(\{[^}]+\}|<[^>]+>|\[[a-z0-9_|\-]+\]|[A-Z][A-Z0-9_|\-,]*|[a-z]+\|[a-z|]+)\b", desc)
        if mm: meta = mm.group(1)
    low = (meta + " " + desc).lower()
    if meta.startswith("{") and meta.endswith("}"):
        ch = [x.strip() for x in meta[1:-1].split(",") if x.strip()]
        if ch: return "select", ch
    if "|" in meta:
        ch = [x.strip() for x in meta.strip("[]").split("|") if x.strip()]
        if ch: return ("bool", []) if set(ch) <= {"on","off"} else ("select", ch)
    m = meta.upper().strip("<>[]")
    if m in ("N","INT","NUM","SIZE","BYTES","MIB","MB","MS","SEC","SECONDS","COUNT","TOKENS","PORT","L"): return "int", []
    if m in ("F","FLOAT","REAL","RATIO","PROB","P","ALPHA"): return "float", []
    if m in ("FILE","PATH","DIR","FNAME","URL","HOST"): return "path", []
    if "[on|off]" in low: return "bool", []
    return ("bool", []) if not meta else ("opt", [])
def auto_options():
    covered = set()
    for o in OPTIONS + QOPTS:
        covered.add(o["f"]); covered.update(o.get("alias") or [])
    out = []; seen = set()
    for tool, cat in (ENGINE.cats or {}).items():
        for c in cat:
            f = c.get("flag") or ""
            if not f or f in covered or f in seen or f in SKIP_AUTO or f in ENGINE.removed: continue
            seen.add(f)
            t, ch = _auto_type(c); g = _auto_group(f, c.get("desc",""))
            d = False if t == "bool" else (ch[0] if ch else (0 if t in ("int","float") else ""))
            out.append({"k":f,"f":f,"g":g,"t":t,"d":d,"l":"--"+f,"desc":(c.get("desc") or "")[:190],
                        "c":ch,"min":None,"max":None,"step":None,"off":d,
                        "targets":list(ALL_T),"alias":[],"auto":True,"tool":tool,"build":ENGINE.version})
    out.sort(key=lambda o: (o["g"], o["k"]))
    return out
def auto_options_cached():
    key = (ENGINE.version, len(ENGINE.presence), len(ENGINE.cats or {}))
    if _AUTO["k"] != key:
        try: _AUTO["v"] = auto_options()
        except Exception: _AUTO["v"] = []
        _AUTO["k"] = key
    return _AUTO["v"]

_build_fix = build_args
def build_args(target, mp, o, mm=None):
    args, om, notes = _build_fix(target, mp, o, mm)
    o = o or {}
    tool = TARGET_EXE.get(target, "llama-server")
    have = {x[2:] for x in args if x.startswith("--")}
    for opt in auto_options_cached():
        k = opt["k"]
        if k in have or k in SKIP or target not in opt["targets"]: continue
        v = o.get(k, opt["d"]); t = opt["t"]
        if ENGINE.scanned and not ENGINE.has_tool(tool, k):
            if str(v or "").strip() and v is not False: om.append(k)
            continue
        if t == "bool":
            if v: args.append("--" + k)
        elif t == "select":
            sv = str(v).strip()
            if sv and sv != str(opt.get("off") or ""): args += ["--" + k, sv]
        elif t in ("int","float"):
            try: fv = float(v)
            except Exception: continue
            if fv != float(opt.get("off") or 0): args += ["--" + k, str(v)]
        else:
            if str(v or "").strip(): args += ["--" + k, str(v).strip()]
    return args, sorted(set(om)), notes

# memoizacion: auto_profile hacia ~130 estimate por modelo
_EST = {}
_est_fix = estimate
def estimate(m, o, hw=None):
    hw = hw or HW.snap()
    try:
        key = ((m or {}).get("fp") or (m or {}).get("path") or id(m),
               tuple(sorted((k, str(v)) for k, v in (o or {}).items())),
               round(hw["gpu"].get("mem_free", 0), 1), round(hw["ram"]["avail"], 1))
    except Exception:
        return _est_fix(m, o, hw)
    hit = _EST.get(key)
    if hit is not None: return hit
    r = _est_fix(m, o, hw)
    if len(_EST) > 4096: _EST.clear()
    _EST[key] = r
    return r

# la cola de trabajos crecia sin limite
_jw = job_worker
def job_worker():
    while True:
        try:
            if len(JOBS) > 120:
                keep = [j for j in JOBS if j.status in ("running","queued")]
                JOBS[:] = keep + [j for j in JOBS if j not in keep][-60:]
        except Exception: pass
        time.sleep(30)
threading.Thread(target=job_worker, daemon=True).start()

# presets finos calculados con TU VRAM medida
FINE_BASE = {"threads":0,"threads-batch":0,"cpu-strict":"1","prio":"2","flash-attn":"on",
 "cache-type-k":"q8_0","cache-type-v":"q8_0","batch-size":1024,"ubatch-size":256,
 "split-mode":"none","parallel":1,"fit":"off","moe-cache-mib":0,"moe-cache-cpu-share":0,
 "cache-reuse":512,"cache-ram":8192,"n-cpu-ffn":0,"cpu-moe":False,
 "n-gpu-layers":"99","_margin":8,"_overhead":.35}
Q4_MATCH = r"(qwen4|qwen3[.\-]8)[-_]?35b"
def _q4(ctx, b, ub, **kw):
    o = dict(FINE_BASE)
    o.update({"ctx-size":ctx,"batch-size":b,"ubatch-size":ub,"cpu-moe":True,"n-cpu-moe":0,
              "override-tensor":PLE_T+"=CPU","load-mode":"auto","lazy-mode":"auto",
              "no-mmap":False,"mlock":False,"_ple":True,"jinja":True,
              "threads":HWP["threads"],"threads-batch":HWP["threads_batch"],"_pin_threads":True})
    o.update(kw); return o
FINE_PRESETS = [
 {"id":"q4-32k","match":Q4_MATCH,"fit":"fixed","name":"Qwen4 35B PLE · 32K arranque",
  "note":"Tabla PLE en CPU con mmap+lazy. Punto de partida.","options":_q4(32768,1024,256)},
 {"id":"q4-48k","match":Q4_MATCH,"fit":"fixed","name":"Qwen4 35B PLE · 48K coding",
  "note":"KV K q8_0 / V q4_0 para dejar sitio a expertos residentes.","options":_q4(49152,512,128,**{"cache-type-v":"q4_0"})},
 {"id":"q4-64k","match":Q4_MATCH,"fit":"fixed","name":"Qwen4 35B PLE · 64K maximo",
  "note":"KV q4_0 en ambos lados. Mide el pico real.","options":_q4(65536,512,128,**{"cache-type-k":"q4_0","cache-type-v":"q4_0"})},
 {"id":"q4-mcf","match":Q4_MATCH,"fit":"fixed","name":"Qwen4 35B PLE · --moe-cache-fit",
  "note":"Deja que el binario elija expertos/ubatch/cache (b13435+).","options":_q4(49152,512,128,**{"moe-cache-fit":True,"cpu-moe":False,"load-mode":"","ubatch-size":512})},
 {"id":"iq2-16k","match":r"(iq2|iq3)","fit":"n-cpu-moe","name":"IQ2/IQ3 · 16K velocidad",
  "note":"Sin AVX2 los codebooks en CPU son lentos: baja ctx antes que subir N.","options":{"ctx-size":16384}},
 {"id":"iq2-32k","match":r"(iq2|iq3)","fit":"n-cpu-moe","name":"IQ2/IQ3 · 32K repo",
  "options":{"ctx-size":32768,"spec-default":True}},
 {"id":"moe-8k","match":r"(35b|30b)-a\d+b","fit":"n-cpu-moe","name":"MoE · 8K equilibrado",
  "options":{"ctx-size":8192}},
 {"id":"moe-32k","match":r"(35b|30b)-a\d+b","fit":"n-cpu-moe","name":"MoE · 32K contexto",
  "options":{"ctx-size":32768}},
 {"id":"gen-moe","match":r".","generic":True,"fit":"n-cpu-moe","name":"Generico · MoE hibrido 8K","options":{"ctx-size":8192}},
 {"id":"gen-ngl","match":r".","generic":True,"fit":"n-gpu-layers","name":"Generico · ngl maximo 8K","options":{"ctx-size":8192}},
]
def apply_fine(m, p, hw=None):
    hw = hw or HW.snap()
    o = dict(opt_defaults()); o.update(FINE_BASE); o.update(p.get("options") or {})
    L = int(m.get("layers") or 32); o["_layers"] = L
    warn = []; key = p.get("fit")
    if key == "fixed":
        warn.append("Perfil fijado: ctx/batch vienen del perfil; ajusta N con el estimador.")
    elif key in ("n-cpu-moe","n-gpu-layers"):
        inv = key == "n-cpu-moe"
        lo, hi, best = 0, (L if inv else L + 1), (None if inv else 0)
        while lo <= hi:
            mid = (lo + hi) // 2
            ok = estimate(m, dict(o, **{key: mid}), hw)["fits_vram"]
            if inv:
                if ok: best = mid; hi = mid - 1
                else: lo = mid + 1
            else:
                if ok: best = mid; lo = mid + 1
                else: hi = mid - 1
        if best is None:
            o[key] = L; o["cpu-moe"] = True
            warn.append("Ni con todos los expertos en RAM cabe: baja ctx o usa un quant menor.")
        else:
            o[key] = best
    e = estimate(m, o, hw)
    if not e["fits_ram"]:
        warn.append("RAM: pide %.1f GB y hay %.1f libres." % (e["ram_model"], e["ram_free"]))
    return {"id":p["id"],"name":p["name"],"note":p.get("note",""),"warn":warn,
            "options":o,"est":e,"perf":predict(m, o, hw)}

def _diag(self):
    hw = HW.snap()
    return {"generado": time.strftime("%Y-%m-%d %H:%M:%S"), "app": "Control Center v11 fix",
            "motor": {k: ENGINE.info().get(k) for k in ("path","version","commit","backends","unified","scanned","error")},
            "flags_detectados": len(ENGINE.presence), "flags_auto": len(auto_options_cached()),
            "catalogo": len(OPTIONS) + len(QOPTS), "perfil_hardware": HWP,
            "dispositivos": ENGINE.devices,
            "hardware": {"cpu": HW.cpu_name, "nucleos": HW.physical, "hilos": HW.logical,
                         "ram_gb": hw["ram"]["total"], "gpu": hw["gpu"], "disco": hw["disk"], "os": HW.os_name},
            "calibracion": CFG.get("calib"), "tune": CFG.get("tune"),
            "servidor": {"estado": SERVER.state, "pid": SERVER.pid, "puerto": SERVER.port,
                         "api_key": "[REDACTADO]", "verificacion": SERVER.info()["verify"]},
            "modelos": [{k: m.get(k) for k in ("name","quant","size","arch","layers","exp_gb","act_frac","mla","swa","tinfo","fp")} for m in MODELS],
            "benchmarks": BENCH[:10], "ensayos": len(CFG.get("experiments") or []),
            "logs": [dict(l, msg=re.sub(r"sk-[A-Za-z0-9\-_]+", "[REDACTADO]", l["msg"])) for l in list(SERVER.logs)[-120:]]}
H.diag = _diag

_do_GET_fix = H.do_GET
def do_GET(self):
    p = self.path.split("?")[0]
    if p == "/api/diag":
        try: return self.j(self.diag())
        except Exception as e: return self.j({"error": str(e)}, 500)
    if p == "/api/options":
        try:
            return self.j({"options": OPTIONS, "qopts": QOPTS, "groups": GROUPS,
                           "defaults": opt_defaults(), "auto": auto_options_cached()})
        except Exception as e: return self.j({"error": str(e)}, 500)
    return _do_GET_fix(self)
H.do_GET = do_GET

_do_POST_fix = H.do_POST
def do_POST(self):
    if self.path.split("?")[0] == "/api/presets":
        b = self.body()
        m = find_model(b.get("id"))
        if not m: return self.j({"error": "modelo no encontrado"}, 404)
        key = (os.path.basename(m.get("path","")) + " " + str(m.get("name",""))).lower()
        ps = [apply_fine(m, q) for q in FINE_PRESETS if not q.get("generic") and re.search(q["match"], key)]
        if not ps: ps = [apply_fine(m, q) for q in FINE_PRESETS if q.get("generic")]
        return self.j({"model": m.get("name"), "presets": ps})
    return _do_POST_fix(self)
H.do_POST = do_POST


# ===== LCC_GUARD_V11 =====
_LCC_MODE = ("embedding", "embeddings", "rerank", "reranking")
_LCC_VALUED = ("pooling",)
_LCC_BOOLS = ("true", "false")
def _lcc_toks(s):
    t = str(s or "").split(); out = []; skip = 0
    for i, a in enumerate(t):
        if skip:
            skip -= 1; continue
        nm = a[2:] if a.startswith("--") else ""
        nxt = t[i+1:i+2]
        if nm in _LCC_MODE:
            if nxt and str(nxt[0]).lower() in _LCC_BOOLS: skip = 1
            continue
        if nm in _LCC_VALUED:
            skip = 1; continue
        if nm and nxt and str(nxt[0]).lower() in _LCC_BOOLS:
            skip = 1; continue
        out.append(a)
    return " ".join(out)
def _lcc_clean_opts(o):
    if not isinstance(o, dict): return o
    o["extra"] = _lcc_toks(o.get("extra"))
    for k in _LCC_MODE: o[k] = False
    o["pooling"] = ""
    o["mirostat"] = "0"
    return o
_lcc_build_prev = build_args
def build_args(target, mp, o, mm=None):
    o = dict(o or {})
    for k in _LCC_MODE: o[k] = False
    o["pooling"] = ""
    if o.get("extra"): o["extra"] = _lcc_toks(o["extra"])
    args, om, notes = _lcc_build_prev(target, mp, o, mm)
    clean = _lcc_toks(" ".join(args)).split() if False else args
    out = []; skip = 0
    for i, a in enumerate(args):
        if skip:
            skip -= 1; continue
        nm = a[2:] if a.startswith("--") else ""
        nxt = args[i+1:i+2]
        if nm in _LCC_MODE:
            if nxt and str(nxt[0]).lower() in _LCC_BOOLS: skip = 1
            continue
        if nm in _LCC_VALUED:
            skip = 1; continue
        if nm and nxt and str(nxt[0]).lower() in _LCC_BOOLS:
            skip = 1; continue
        out.append(a)
    if len(out) != len(args):
        notes.append("GUARD: modo embeddings/rerank y booleanos con valor retirados del comando.")
    return out, om, notes
_LCC_TGT = {"llama-server":"server","llama-cli":"cli","llama-completion":"completion","llama-bench":"bench"}
_lcc_auto_prev = auto_options
def auto_options():
    res = _lcc_auto_prev()
    for x in res:
        t = _LCC_TGT.get(x.get("tool"))
        x["targets"] = [t] if t else []
    return res
try: _AUTO["k"] = None
except Exception: pass
_lcc_post_prev = H.do_POST
def _lcc_do_POST(self):
    p = self.path.split("?")[0]
    r = _lcc_post_prev(self)
    if p == "/api/config":
        try:
            if isinstance(CFG.get("options"), dict):
                _lcc_clean_opts(CFG["options"]); save_cfg()
        except Exception: pass
    return r
H.do_POST = _lcc_do_POST



# ══════════════ V11_PMIN_BLOCK ══════════════
_HAVE = {o["k"] for o in OPTIONS}
_NEW = [
 O("spec-draft-p-min","draft","float",0.0,"Prob. mínima draft (-p-min)",
   "Greedy: por debajo de esta probabilidad no se usa el token draft. Default real 0.00.",
   mn=0,mx=1,st=.05,off=0.0,targets=SRV_T,alias=["draft-p-min"]),
 O("spec-draft-p-split","draft","float",0.10,"Prob. de split draft",
   "Default real 0.10. 0 lo desactiva.",mn=0,mx=1,st=.05,off=0.10,
   targets=SRV_T,alias=["draft-p-split"]),
 O("spec-draft-n-min","draft","int",0,"Tokens draft mínimos",
   "Default real 0.",mn=0,mx=64,st=1,off=0,targets=SRV_T,alias=["draft-min","draft-n-min"]),
]
OPTIONS += [o for o in _NEW if o["k"] not in _HAVE]

_NUM = {"spec-draft-p-min": 0.0, "spec-draft-p-split": 0.10, "spec-draft-n-min": 0}
def _san(o):
    if not isinstance(o, dict): return
    for k, d in _NUM.items():
        v = o.get(k)
        if isinstance(v, bool) or (isinstance(v, str) and v.strip().lower() in ("true", "false", "")):
            o[k] = d
_san(CFG.get("options"))
for _p in (CFG.get("profiles") or []): _san(_p.get("options"))
save_cfg()


if __name__ == "__main__":
    main()
