#!/usr/bin/env python3
"""Re-run every reference solution against every hidden test and print a pass/fail table.

usage: python3 verify_refs.py [id-prefix ...] [-j N]

cpp     : solution.cpp built with `clang++ -std=c++20 -O2`
python  : solution.py run with python3
csharp  : solution.cs built once with dotnet (if available) and run as `dotnet prog.dll`;
          ref_port.py (the Python port that generated the .out files) is also re-checked.
A problem passes if every test matches under its checker and the reference runs within time_limit_ms
(the time limit is only enforced for the real reference, not for the C# Python ports).
Exit status is non-zero if anything fails.
"""
import sys, os, json, subprocess, time, tempfile, shutil
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT + "/tools")
import csbuild

def norm(s):
    lines = [l.rstrip() for l in s.replace("\r\n", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return lines

def same(a, b, checker):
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

def run_all(cmd, d, meta, enforce_tl):
    """returns (passed, total, max_ms, first_failure)"""
    td = d + "/tests"
    names = sorted(f[:-3] for f in os.listdir(td) if f.endswith(".in"))
    ok, mx, fail = 0, 0.0, None
    if names:   # warm-up (first exec of a fresh macOS binary / dotnet start-up cache), not timed
        subprocess.run(cmd, input=open(f"{td}/{names[0]}.in", "rb").read(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    for nm in names:
        inp = open(f"{td}/{nm}.in", "rb").read()
        exp = open(f"{td}/{nm}.out").read()
        t = time.perf_counter()
        try:
            p = subprocess.run(cmd, input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        except subprocess.TimeoutExpired:
            fail = fail or f"{nm}: timeout"; continue
        ms = (time.perf_counter() - t) * 1000
        if enforce_tl and ms > meta["time_limit_ms"]:   # retry once: machine noise
            t = time.perf_counter()
            p = subprocess.run(cmd, input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
            ms = (time.perf_counter() - t) * 1000
        mx = max(mx, ms)
        if p.returncode != 0:
            fail = fail or f"{nm}: exit {p.returncode}"
        elif not same(p.stdout.decode(errors="replace"), exp, meta["checker"]):
            fail = fail or f"{nm}: wrong answer"
        elif enforce_tl and ms > meta["time_limit_ms"]:
            fail = fail or f"{nm}: {ms:.0f} ms > limit"
        else:
            ok += 1
    return ok, len(names), mx, fail

def check(item, tmp):
    d = f"{ROOT}/{item['path']}"
    meta = json.load(open(d + "/meta.json"))
    rows = []
    def row(kind, res):
        ok, tot, mx, fail = res
        rows.append((meta["id"], meta["difficulty"], kind, f"{ok}/{tot}", f"{mx:.0f}", str(meta["time_limit_ms"]),
                     "PASS" if ok == tot and tot >= 12 else "FAIL", fail or ("" if tot >= 12 else "fewer than 12 tests")))
    try:
        if meta["lang"] == "cpp":
            exe = f"{tmp}/{meta['id']}"
            p = subprocess.run(["clang++", "-std=c++20", "-O2", "-o", exe, d + "/solution.cpp"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if p.returncode != 0:
                rows.append((meta["id"], meta["difficulty"], "solution.cpp", "-", "-", "-", "FAIL", "compile error"))
            else:
                row("solution.cpp", run_all([exe], d, meta, True))
        elif meta["lang"] == "python":
            row("solution.py", run_all(["python3", d + "/solution.py"], d, meta, True))
        else:
            if csbuild.available():
                try:
                    cmd = csbuild.build(d + "/solution.cs", f"{tmp}/cs-{meta['id']}")
                    row("solution.cs", run_all(cmd, d, meta, True))
                except RuntimeError as e:
                    rows.append((meta["id"], meta["difficulty"], "solution.cs", "-", "-", "-", "FAIL", "compile error"))
            else:
                rows.append((meta["id"], meta["difficulty"], "solution.cs", "-", "-", "-", "SKIP", "dotnet not found"))
            row("ref_port.py", run_all(["python3", d + "/ref_port.py"], d, meta, False))
    except Exception as e:
        rows.append((meta["id"], meta["difficulty"], "?", "-", "-", "-", "FAIL", repr(e)[:80]))
    return rows

def main():
    args = sys.argv[1:]
    jobs = 4
    if "-j" in args:
        i = args.index("-j"); jobs = int(args[i + 1]); del args[i:i + 2]
    items = json.load(open(ROOT + "/manifest.json"))
    if args:
        items = [it for it in items if any(it["id"].startswith(a) for a in args)]
    tmp = tempfile.mkdtemp(prefix="verify_refs_")
    try:
        with ThreadPoolExecutor(jobs) as ex:
            allrows = [r for rows in ex.map(lambda it: check(it, tmp), items) for r in rows]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    hdr = ("id", "difficulty", "reference", "tests", "max_ms", "limit_ms", "status", "note")
    w = [max(len(str(r[i])) for r in allrows + [hdr]) for i in range(8)]
    for r in [hdr] + allrows:
        print("  ".join(str(r[i]).ljust(w[i]) for i in range(8)).rstrip())
    n_pass = sum(r[6] == "PASS" for r in allrows); n_fail = sum(r[6] == "FAIL" for r in allrows); n_skip = sum(r[6] == "SKIP" for r in allrows)
    print(f"\n{len(items)} problems, {len(allrows)} reference runs: {n_pass} PASS, {n_fail} FAIL, {n_skip} SKIP")
    sys.exit(1 if n_fail else 0)

main()
