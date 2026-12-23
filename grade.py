"""Phase 2: compile and run each saved response against the hidden tests.

Usage:  python3 grade.py deepseek-1214 glm-max glm-high
Run it while no model is generating (timing noise causes false timeouts).

Verdicts: AC (all tests pass), WA, TLE, RE (runtime error), CE (compile error),
NO_CODE (no code block), TRUNC (generation hit max_tokens before an answer), ERR (API error).
Submissions run under sandbox-exec: no network, writes only to their own temp dir.
"""
import json, os, re, shutil, subprocess, sys, tempfile, time
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import csbuild  # noqa: E402

TAGS = {"cpp": ("cpp", "c++", "cc", "cxx"), "csharp": ("csharp", "cs", "c#"), "python": ("python", "py", "python3")}
EXT = {"cpp": "cpp", "csharp": "cs", "python": "py"}
SANDBOX = """(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* (subpath "{work}") (subpath "/private/var/folders") (literal "/dev/null"))
"""


def extract(text, lang):
    blocks = re.findall(r"```([^\n`]*)\n(.*?)```", text, re.DOTALL)
    if not blocks:
        return None
    tagged = [b for t, b in blocks if t.strip().lower() in TAGS[lang]]
    return (tagged or [b for _, b in blocks])[-1]


def norm(s):
    lines = [l.rstrip() for l in s.replace("\r\n", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def same(got, exp, checker):
    if checker == "exact":
        return norm(got) == norm(exp)
    tol = float(checker.split(":")[1])
    g, e = got.split(), exp.split()
    if len(g) != len(e):
        return False
    for x, y in zip(g, e):
        try:
            fx, fy = float(x), float(y)
            if abs(fx - fy) > tol * max(1.0, abs(fy)):
                return False
        except ValueError:
            if x != y:
                return False
    return True


def build(lang, code, work):
    src = os.path.join(work, "sol." + EXT[lang])
    open(src, "w", encoding="utf-8").write(code)
    if lang == "cpp":
        exe = os.path.join(work, "sol")
        p = subprocess.run(["clang++", "-std=c++20", "-O2", "-o", exe, src],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        if p.returncode:
            raise RuntimeError(p.stdout.decode(errors="replace")[-2000:])
        return [exe]
    if lang == "csharp":
        return csbuild.build(src, os.path.join(work, "cs"))
    return [sys.executable, "-I", src]


def run_tests(cmd, prob_dir, meta, work):
    profile = os.path.join(work, "sandbox.sb")
    open(profile, "w").write(SANDBOX.format(work=os.path.realpath(work)))
    argv = ["sandbox-exec", "-f", profile] + cmd
    env = dict(csbuild.ENV, HOME=work, TMPDIR=work)
    tdir = os.path.join(prob_dir, "tests")
    names = sorted(f[:-3] for f in os.listdir(tdir) if f.endswith(".in"))
    limit = meta["time_limit_ms"] / 1000
    # untimed warm-up (first exec of a fresh binary / .NET start-up)
    try:
        subprocess.run(argv, input=open(f"{tdir}/{names[0]}.in", "rb").read(), capture_output=True,
                       timeout=60, env=env, cwd=work)
    except subprocess.TimeoutExpired:
        pass
    passed, worst_ms = 0, 0.0
    for nm in names:
        inp = open(f"{tdir}/{nm}.in", "rb").read()
        exp = open(f"{tdir}/{nm}.out", encoding="utf-8").read()
        verdict = None
        for _try in (1, 2):  # one retry on TLE to absorb machine noise
            t = time.perf_counter()
            try:
                p = subprocess.run(argv, input=inp, capture_output=True, timeout=limit * 3,
                                   env=env, cwd=work)
            except subprocess.TimeoutExpired:
                verdict = "TLE"
                continue
            ms = (time.perf_counter() - t) * 1000
            worst_ms = max(worst_ms, ms)
            if p.returncode != 0:
                verdict = ("RE", p.stderr.decode(errors="replace")[-400:])
            elif not same(p.stdout.decode(errors="replace"), exp, meta["checker"]):
                verdict = "WA"
            elif ms > meta["time_limit_ms"]:
                verdict = "TLE"
                continue
            else:
                verdict = "OK"
            break
        if verdict != "OK":
            v = verdict[0] if isinstance(verdict, tuple) else verdict
            detail = verdict[1] if isinstance(verdict, tuple) else ""
            return v, passed, len(names), worst_ms, f"test {nm}: {detail}"
        passed += 1
    return "AC", passed, len(names), worst_ms, ""


def grade_one(resp, manifest_by_id):
    p = manifest_by_id[resp["id"]]
    prob_dir = os.path.join(ROOT, p["path"])
    meta = json.load(open(os.path.join(prob_dir, "meta.json")))
    base = {"id": resp["id"], "lang": p["lang"], "difficulty": p["difficulty"],
            "completion_tokens": resp.get("completion_tokens"), "wall_s": resp.get("wall_s")}
    if "error" in resp:
        return dict(base, verdict="ERR", detail=resp["error"])
    code = extract(resp.get("content", ""), p["lang"])
    if code is None:
        v = "TRUNC" if resp.get("finish_reason") == "length" else "NO_CODE"
        return dict(base, verdict=v, detail="")
    work = tempfile.mkdtemp(prefix=f"grade-{resp['id']}-")
    try:
        try:
            cmd = build(p["lang"], code, work)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            return dict(base, verdict="CE", detail=str(e)[-600:])
        v, ok, tot, worst, detail = run_tests(cmd, prob_dir, meta, work)
        return dict(base, verdict=v, passed=ok, total=tot, worst_ms=round(worst), detail=detail)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    tags = sys.argv[1:]
    if not tags:
        sys.exit(__doc__)
    manifest = {p["id"]: p for p in json.load(open(os.path.join(ROOT, "manifest.json")))}
    summary = {}
    for tag in tags:
        rdir = os.path.join(ROOT, "results", tag)
        rows = []
        for f in sorted(os.listdir(rdir)):
            if f.startswith("_") or not f.endswith(".json"):
                continue
            resp = json.load(open(os.path.join(rdir, f), encoding="utf-8"))
            row = grade_one(resp, manifest)
            rows.append(row)
            print(f"{tag:16s} {row['id']:11s} {row['verdict']:7s} {row.get('detail','')[:100]!r}", flush=True)
        json.dump(rows, open(os.path.join(rdir, "_grades.json"), "w"), indent=1)
        summary[tag] = rows

    print("\n== pass rate (AC / graded) ==")
    cols = ["cpp", "csharp", "python", "easy", "medium", "hard", "all"]
    print("tag".ljust(16) + "".join(c.rjust(10) for c in cols) + "   verdicts")
    for tag, rows in summary.items():
        agg = defaultdict(lambda: [0, 0])
        for r in rows:
            for k in (r["lang"], r["difficulty"], "all"):
                agg[k][1] += 1
                agg[k][0] += r["verdict"] == "AC"
        cells = "".join(f"{agg[c][0]}/{agg[c][1]}".rjust(10) for c in cols)
        print(tag.ljust(16) + cells + "   " + dict(Counter(r["verdict"] for r in rows)).__repr__())


if __name__ == "__main__":
    main()
