"""Phase 1 (agent mode): the model solves each problem as a coding agent with tools, thinking off.

  python3 run_agent.py --model NemoChonk-Nano-95B-A7B-Preview-oQ4e-mtp --tag nano-agent-nothink --parallel 4

Tools: bash, write_file, edit_file, in a private folder holding problem.md, samples/ and build.sh.
Commands run under sandbox-exec: no network, writes only to that folder, no reads of the home
folder (so hidden tests, references and keys are out of reach). The final solution file is saved
as results/<tag>/<id>.json in the same format as run_models.py, so grade.py works unchanged.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import csbuild  # noqa: E402
from run_models import api_key, LANG_NAME, FENCE  # noqa: E402

EXT = {"cpp": "cpp", "csharp": "cs", "python": "py"}
HOME = os.path.expanduser("~")
SANDBOX = """(version 1)
(allow default)
(deny network*)
(allow network* (local unix-socket) (remote unix-socket))
(deny file-read* (subpath "{home}") (subpath "{base}") (subpath "/private/tmp"))
(allow file-read-metadata)
(allow file-read* (subpath "{work}") (literal "{base}") (regex #"^/private/tmp/diff\\."))
(deny file-write*)
(allow file-write* (subpath "{work}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd") (regex #"^/private/tmp/diff\\."))
"""
SYSTEM = """You are a coding agent. You work in the current directory, which contains:
- problem.md: the task
- samples/N.in and samples/N.out: the sample cases
- build.sh: compiles your solution and prints compiler errors
- run.sh: runs the built solution on standard input
Write the solution to {src} (a single {lang} source file). Only that file is graded, on hidden tests with large inputs and a time limit.

Work like a careful engineer: write the file, build it, run every sample and compare with the expected output, and fix what fails. Where it helps, also test edge cases and maximum-size inputs, or compare with a simple brute-force program on small random inputs. Do not guess that something works: run it.
There is no network, and only the current directory is writable (not /tmp). Each command is stopped after 30 seconds.
When the solution is finished and verified, reply with a short summary and no tool call."""


def fn(name, desc, **props):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in props.items()},
        "required": list(props)}}}


TOOLS = [fn("bash", "Run a bash command in the working directory. Returns the exit code, stdout and stderr.", command="The command"),
         fn("write_file", "Create or overwrite a file.", path="Relative path", content="Full file content"),
         fn("edit_file", "Replace one exact, unique piece of text in a file.", path="Relative path",
            old_text="Exact text to replace; must occur once", new_text="Replacement text")]


def clip(s, n=6000):
    return s if len(s) <= n else s[:n // 2] + f"\n... [{len(s) - n} characters cut] ...\n" + s[-n // 2:]


def group_rss_gb(pgid):
    out = subprocess.run(["ps", "-axo", "pgid=,rss="], capture_output=True, text=True).stdout
    return sum(int(l.split()[1]) for l in out.splitlines() if l.split()[0] == str(pgid)) / 1048576


def bash(cmd, work, prof, limit=30):
    env = {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": work, "TMPDIR": work + "/.tmp",
           "LANG": "en_US.UTF-8", "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_CLI_HOME": work,
           "MSBUILDDISABLENODEREUSE": "1", "DOTNET_TieredPGO": "0", "NUGET_PACKAGES": work + "/.nuget"}
    outp = tempfile.TemporaryFile()
    p = subprocess.Popen(["sandbox-exec", "-f", prof, "/bin/bash", "-c", cmd], cwd=work, env=env, stdin=subprocess.DEVNULL,
                         stdout=outp, stderr=subprocess.STDOUT, start_new_session=True)
    end, note = time.time() + limit, ""
    while p.poll() is None:
        time.sleep(0.1)
        if time.time() > end:
            note = f"[stopped: over {limit} seconds]"
        elif group_rss_gb(p.pid) > 4:
            note = "[stopped: used over 4 GB of memory]"
        elif os.fstat(outp.fileno()).st_size > 200_000_000:
            note = "[stopped: too much output]"
        if note:
            break
    try:
        os.killpg(p.pid, signal.SIGKILL)  # also ends anything left in the background
    except (ProcessLookupError, PermissionError):
        pass
    p.wait()
    outp.seek(0, 2); size = outp.tell(); outp.seek(0)
    if size > 40000:
        a = outp.read(3000); outp.seek(-3000, 2); data = a + b"\n... [output cut] ...\n" + outp.read()
    else:
        data = outp.read()
    return clip(data.decode(errors="replace")) + f"\n[exit code {p.returncode}] {note}"


def run_tool(name, args, work, prof):
    if name == "bash":
        return bash(args["command"], work, prof)
    path = os.path.realpath(os.path.join(work, args["path"]))
    if not path.startswith(work + "/"):
        return "error: path is outside the working directory"
    if name == "write_file":
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(args["content"])
        return f"wrote {len(args['content'])} characters"
    if name == "edit_file":
        s = open(path, encoding="utf-8").read()
        n = s.count(args["old_text"])
        if n != 1:
            return f"error: old_text occurs {n} times; it must occur exactly once"
        open(path, "w", encoding="utf-8").write(s.replace(args["old_text"], args["new_text"]))
        return "edited"
    return f"error: unknown tool {name}"


def setup(p, base):
    work = os.path.join(base, p["id"]); os.makedirs(work + "/samples"); os.makedirs(work + "/.tmp")
    st = open(os.path.join(ROOT, p["path"], "problem.md"), encoding="utf-8").read()
    open(work + "/problem.md", "w").write(st)
    for kind, ext in (("Input", "in"), ("Output", "out")):
        for n, body in re.findall(r"## Sample " + kind + r" ?(\d*)\s*\n```[^\n]*\n(.*?)```", st, re.S):
            open(f"{work}/samples/{n or 1}.{ext}", "w").write(body)
    src = "solution." + EXT[p["lang"]]
    if p["lang"] == "cpp":
        b, r = f"clang++ -std=c++20 -O2 -o sol {src}", "exec ./sol"
    elif p["lang"] == "csharp":
        os.makedirs(work + "/.cs")
        major = subprocess.run([csbuild.DOTNET, "--version"], capture_output=True, text=True).stdout.split(".")[0]
        open(work + "/.cs/prog.csproj", "w").write(csbuild.CSPROJ.format(major=major))
        b = (f"cp {src} .cs/Program.cs && cd .cs && dotnet build -c Release -o out --nologo -v q "
             "-p:UseSharedCompilation=false -nodeReuse:false")
        r = "exec dotnet .cs/out/prog.dll"
    else:
        b, r = f"{sys.executable} -I -m py_compile {src}", f"exec {sys.executable} -I {src}"
    for f, c in (("build.sh", b), ("run.sh", r)):
        open(f"{work}/{f}", "w").write("#!/bin/bash\n" + c + "\n"); os.chmod(f"{work}/{f}", 0o755)
    prof = os.path.join(base, p["id"] + ".sb")
    open(prof, "w").write(SANDBOX.format(home=HOME, work=work, base=base))
    return work, prof, src, st


def ask(a, key, msgs):
    body = {"model": a.model, "max_tokens": a.turn_tokens, "messages": msgs, "tools": TOOLS}
    if a.think == "off":
        body.update(enable_thinking=False, reasoning_effort="low", thinking_budget=0)
    else:
        body["reasoning_effort"] = a.think
    if os.environ.get("LLM_SAMPLING"):
        body.update(json.loads(os.environ["LLM_SAMPLING"]))
    rq = urllib.request.Request(a.base + "/v1/chat/completions", json.dumps(body).encode(),
                                {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    for k in range(3):
        try:
            d = json.load(urllib.request.urlopen(rq, timeout=1800))
            if d.get("choices"):
                return d
            err = json.dumps(d)[:400]  # oMLX sends 200 + an error body, e.g. for a malformed tool call
        except urllib.error.HTTPError as e:
            err = f"{e.code} {e.read()[:400]!r}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = str(e)[:400]
        time.sleep(10)
    raise ConnectionError(err)


def solve(a, key, p, base):
    work, prof, src, st = setup(p, base)
    msgs = [{"role": "system", "content": SYSTEM.format(src=src, lang=LANG_NAME[p["lang"]])},
            {"role": "user", "content": f"Solve this task (also in problem.md). Write the solution to {src}.\n\n{st}"}]
    t0, tok, rtok, ptok, calls, end, nudged, err = time.time(), 0, 0, 0, {}, "max_turns", False, None
    for turn in range(1, a.max_turns + 1):
        try:
            d = ask(a, key, msgs)
        except ConnectionError as e:
            err, end = str(e), "error"; break
        m, u = d["choices"][0]["message"], d.get("usage", {})
        tok += u.get("completion_tokens") or 0; ptok += u.get("prompt_tokens") or 0
        rtok += (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
        tcs = m.get("tool_calls") or []
        keep = {"role": "assistant", "content": m.get("content") or ""}
        if tcs: keep["tool_calls"] = tcs
        rc = m.get("reasoning_content") or m.get("reasoning")
        if rc: keep["reasoning_content"] = rc  # tool-call turns keep their thinking, as agents do
        msgs.append(keep)
        for tc in tcs:
            f = tc["function"]; calls[f["name"]] = calls.get(f["name"], 0) + 1
            try:
                args = f["arguments"] if isinstance(f["arguments"], dict) else json.loads(f["arguments"])
                res = run_tool(f["name"], args, work, prof)
            except Exception as e:  # bad arguments go back to the model, as in a real agent
                res = f"error: {type(e).__name__}: {str(e)[:300]}"
            msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": res})
        if tok >= a.total_tokens:
            end = "token_budget"; break
        if not tcs:
            if d["choices"][0].get("finish_reason") == "length":
                msgs.append({"role": "user", "content": "Your reply was cut off. Continue, using the tools."}); continue
            if not os.path.exists(f"{work}/{src}") and not nudged:
                nudged = True
                msgs.append({"role": "user", "content": f"{src} does not exist yet. Write it with the tools."}); continue
            end = "done"; break
    code = open(f"{work}/{src}", encoding="utf-8").read() if os.path.exists(f"{work}/{src}") else ""
    r = {"wall_s": round(time.time() - t0, 2), "finish_reason": end, "turns": turn, "tool_calls": calls,
         "content": f"```{FENCE[p['lang']]}\n{code}\n```" if code else "", "prompt_tokens": ptok,
         "completion_tokens": tok, "reasoning_tokens": rtok, "transcript": msgs}
    if err and not code: r["error"] = err
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True); ap.add_argument("--tag", required=True)
    ap.add_argument("--think", default="off", help="off, or an effort level such as low")
    ap.add_argument("--parallel", type=int, default=4); ap.add_argument("--only", default="")
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    ap.add_argument("--max-turns", type=int, default=30); ap.add_argument("--turn-tokens", type=int, default=12000)
    ap.add_argument("--total-tokens", type=int, default=48000)
    a = ap.parse_args()
    out = os.path.join(ROOT, "results", a.tag); os.makedirs(out, exist_ok=True)
    json.dump(vars(a), open(out + "/_config.json", "w"), indent=1)
    man = json.load(open(os.path.join(ROOT, "manifest.json")))
    if a.only:
        k = a.only.split(","); man = [p for p in man if p["id"] in k or p["lang"] in k]
    todo = [p for p in man if not os.path.exists(f"{out}/{p['id']}.json")]
    base = os.path.realpath(tempfile.mkdtemp(prefix="agent-")); key = api_key(); lock = threading.Lock(); n = [len(man) - len(todo)]

    def one(p):
        try:
            r = solve(a, key, p, base)
        except Exception as e:
            r = {"error": f"harness: {type(e).__name__}: {e}"[:500]}
        r.update(id=p["id"], lang=p["lang"], difficulty=p["difficulty"], model=a.model, reasoning_effort=a.think, parallel=a.parallel, mode="agent")
        json.dump(r, open(f"{out}/{p['id']}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        with lock:
            n[0] += 1
            print(f"[{n[0]}/{len(man)}] {p['id']:11s} end={r.get('finish_reason')} turns={r.get('turns')} tokens={r.get('completion_tokens')} "
                  f"think={r.get('reasoning_tokens')} wall={r.get('wall_s')}s {r.get('tool_calls')} {r.get('error', '')}", flush=True)
    try:
        with ThreadPoolExecutor(a.parallel) as ex: list(ex.map(one, todo))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
