#!/usr/bin/env python3
"""Build hidden tests for one problem directory.

usage: build.py <problem_dir> [--n 300] [--no-brute]

Inputs expected in the problem dir:
  problem.md   statement with '## Sample Input k' / '## Sample Output k' fenced blocks
  meta.json    id/lang/difficulty/title/memory_mb/checker (time_limit_ms is filled in here)
  solution.*   reference (cpp/py) ; for csharp the outputs come from ref_port.py
  gen.py       small(rng)->str (random small input), tests(rng)->list[str] (edge + max tests)
  brute.py     independent brute force (required for medium/hard)

Steps: verify samples against the reference, cross-check reference vs brute on
--n random small inputs (and on every small hidden test), then write tests/NN.in/.out
from the reference and set time_limit_ms.
"""
import sys, os, re, json, subprocess, time, random, importlib.util, math, shutil, hashlib
from concurrent.futures import ThreadPoolExecutor

import tempfile
SCRATCH = os.path.join(tempfile.gettempdir(), "llm-eval-build")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import csbuild

def norm(s):
    lines = [l.rstrip() for l in s.replace("\r\n", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return lines

def same(a, b, checker="exact"):
    if checker == "exact":
        return norm(a) == norm(b)
    tol = float(checker.split(":")[1])
    ta, tb = a.split(), b.split()
    if len(ta) != len(tb):
        return False
    for x, y in zip(ta, tb):
        if x == y:
            continue
        try:
            fx, fy = float(x), float(y)
        except ValueError:
            return False
        if abs(fx - fy) > tol * max(1.0, abs(fy)):
            return False
    return True

def run(cmd, inp, timeout=120):
    t = time.perf_counter()
    p = subprocess.run(cmd, input=inp.encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    dt = time.perf_counter() - t
    if p.returncode != 0:
        raise RuntimeError(f"{cmd} exited {p.returncode}: {p.stderr.decode()[-2000:]}")
    return p.stdout.decode(), dt

def samples(md):
    ins = re.findall(r"## Sample Input (\d+)\s*\n```[^\n]*\n(.*?)```", md, re.S)
    outs = re.findall(r"## Sample Output (\d+)\s*\n```[^\n]*\n(.*?)```", md, re.S)
    assert len(ins) == len(outs) and len(ins) >= 2, f"need >=2 samples, got {len(ins)}/{len(outs)}"
    return [(i[1], o[1]) for i, o in zip(ins, outs)]

def ref_cmd(d, lang):
    if lang == "cpp":
        os.makedirs(SCRATCH + "/bin", exist_ok=True)
        exe = f"{SCRATCH}/bin/{os.path.basename(d)}"
        subprocess.run(["clang++", "-std=c++20", "-O2", "-o", exe, f"{d}/solution.cpp"], check=True)
        return [exe]
    if lang == "python":
        return ["python3", f"{d}/solution.py"]
    return ["python3", f"{d}/ref_port.py"]

def main():
    d = os.path.abspath(sys.argv[1])
    n = 300
    if "--n" in sys.argv:
        n = int(sys.argv[sys.argv.index("--n") + 1])
    meta = json.load(open(f"{d}/meta.json"))
    lang, checker, diff = meta["lang"], meta["checker"], meta["difficulty"]
    md = open(f"{d}/problem.md").read()
    ref = ref_cmd(d, lang)
    seed = int(hashlib.md5(meta["id"].encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    spec = importlib.util.spec_from_file_location("gen", f"{d}/gen.py")
    gen = importlib.util.module_from_spec(spec); spec.loader.exec_module(gen)

    cs = None
    if lang == "csharp":
        assert csbuild.available(), "dotnet not found"
        cs = csbuild.build(f"{d}/solution.cs", f"{SCRATCH}/cs/{meta['id']}")

    smp = samples(md)
    for k, (i, o) in enumerate(smp, 1):
        got, _ = run(ref, i)
        if not same(got, o, checker):
            print(f"SAMPLE {k} MISMATCH\n--- statement:\n{o}--- reference:\n{got}")
            sys.exit(1)
    tests = [i for i, _ in smp] + [t if t.endswith("\n") else t + "\n" for t in gen.tests(rng)]
    assert len(tests) >= 12, f"only {len(tests)} tests"
    for t in tests:
        assert len(t) < 5_000_000, "test too large"

    brute = f"{d}/brute.py"
    has_brute = os.path.exists(brute) and "--no-brute" not in sys.argv
    if diff != "easy":
        assert os.path.exists(brute), "medium/hard need brute.py"
    if has_brute:
        bcmd = ["python3", brute]
        smalls = [gen.small(rng) for _ in range(n)]
        smalls = [s if s.endswith("\n") else s + "\n" for s in smalls]
        extra = [t for t in tests if len(t) <= 400]
        def chk(inp):
            a, _ = run(ref, inp)
            try:
                b, _ = run(bcmd, inp, timeout=20)
            except subprocess.TimeoutExpired:
                return "timeout"
            if not same(a, b, checker):
                return (inp, a, b)
            if cs:
                c, _ = run(cs, inp)
                if not same(c, a, checker):
                    return (inp, "C# solution.cs: " + c, "ref_port: " + a)
            return None
        with ThreadPoolExecutor(12) as ex:
            res = list(ex.map(chk, smalls + extra))
        to = sum(1 for r in res if r == "timeout")
        bad = [r for r in res if r and r != "timeout"]
        if bad:
            inp, a, b = min(bad, key=lambda r: len(r[0]))
            print(f"BRUTE MISMATCH ({len(bad)} of {len(res)})\n--- input:\n{inp}--- ref:\n{a}--- brute:\n{b}")
            sys.exit(1)
        distinct = len(set(smalls))
        print(f"brute ok: {len(res)-to} compared ({distinct} distinct random), {to} brute timeouts")
        assert to <= len(extra), "brute timed out on random smalls"
        assert distinct >= min(200, n) * 0.6, "small() generator has too few distinct inputs"

    td = f"{d}/tests"
    shutil.rmtree(td, ignore_errors=True); os.makedirs(td)
    mx = 0.0
    for k, t in enumerate(tests, 1):
        out, dt = run(ref, t)
        if len(t) > 100000:   # re-time big ones, take min of 2
            _, dt2 = run(ref, t); dt = min(dt, dt2)
        if cs:   # outputs come from ref_port.py; solution.cs must agree, and is the one that is timed
            c, dt = run(cs, t)
            if not same(c, out, checker):
                print(f"C# MISMATCH on test {k} (solution.cs vs ref_port.py)"); 
                if len(t) < 600: print(f"--- input:\n{t}--- C#:\n{c}--- port:\n{out}")
                sys.exit(1)
            if len(t) > 100000:
                _, dt2 = run(cs, t); dt = min(dt, dt2)
        mx = max(mx, dt)
        open(f"{td}/{k:02d}.in", "w").write(t)
        open(f"{td}/{k:02d}.out", "w").write(out)
        assert out.strip() != "" , f"empty output on test {k}"
    ms = mx * 1000
    if lang == "cpp":
        tl = max(1000, math.ceil(4 * ms / 500) * 500)
    elif lang == "python":
        tl = max(2000, math.ceil(4 * ms / 500) * 500)
    else:  # csharp: timed on the built solution.cs (dotnet prog.dll), includes runtime start-up/JIT
        tl = max(1000, math.ceil(4 * ms / 500) * 500)
    meta["time_limit_ms"] = tl
    json.dump(meta, open(f"{d}/meta.json", "w"), indent=2); open(f"{d}/meta.json", "a").write("\n")
    big = max(len(t) for t in tests)
    print(f"{meta['id']}: {len(tests)} tests, ref max {ms:.0f} ms, limit {tl} ms, largest input {big} bytes")

main()
