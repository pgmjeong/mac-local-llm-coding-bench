"""Phase 1: ask a model served by oMLX to solve every problem; save raw responses.

Usage:
  python3 run_models.py --model DeepSeek-V4.1-Flash-1214-oQ2.5e-mtp --tag deepseek-1214
  python3 run_models.py --model GLM-5.3-Flash-oQ4e-mtp --tag glm-high --reasoning-effort high

Responses go to results/<tag>/<id>.json. Problems that already have a response are
skipped, so an interrupted run can be resumed with the same command.
Only problem.md is sent to the model; tests and references are never read here.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse, json, os, subprocess, sys, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
LANG_NAME = {"cpp": "C++20", "csharp": "C#", "python": "Python 3"}
FENCE = {"cpp": "cpp", "csharp": "csharp", "python": "python"}


def api_key():
    if os.environ.get("LLM_API_KEY"):  # remote servers (not this Mac's oMLX)
        return os.environ["LLM_API_KEY"]
    return json.load(open(os.path.expanduser("~/.omlx/settings.json")))["auth"]["api_key"]


def prompt_for(lang, statement):
    return (
        f"Solve the following programming problem in {LANG_NAME[lang]}.\n"
        "Write one complete program that reads standard input and writes standard output.\n"
        f"Put the final program in a single ```{FENCE[lang]} code block at the end of your answer.\n\n"
        f"{statement}"
    )


def call(base, key, model, prompt, max_tokens, effort, timeout):
    body = {"model": model, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if os.environ.get("LLM_SYSTEM_FILE"):  # extra instructions sent as a system message
        body["messages"].insert(0, {"role": "system",
                                    "content": open(os.environ["LLM_SYSTEM_FILE"], encoding="utf-8").read()})
    if effort == "nothink":  # turn the chat template's thinking block off entirely
        body["enable_thinking"] = False
    elif effort == "prefill-nothink":  # templates with no off switch (GLM): start the reply after an empty think block
        body["reasoning_effort"] = "low"
        body["messages"].append({"role": "assistant", "content": "<think></think>"})
        body["continue_final_message"] = True
    elif effort and os.environ.get("LLM_EFFORT_KWARGS"):  # llama.cpp: pass to the chat template
        body["chat_template_kwargs"] = {"reasoning_effort": effort}
    elif effort:
        body["reasoning_effort"] = effort
    if os.environ.get("LLM_SAMPLING"):  # e.g. '{"temperature":1.0,"top_p":1.0,"min_p":0.005}'
        body.update(json.loads(os.environ["LLM_SAMPLING"]))
    req = urllib.request.Request(base + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    t = time.time()
    if os.environ.get("LLM_CURL"):  # macOS blocks Python from the local network; curl is allowed
        cfg = f'header = "Authorization: Bearer {key}"\nheader = "Content-Type: application/json"\n'
        r = subprocess.run(["curl", "-sS", "--fail-with-body", "-m", str(timeout), "-K", "-",
                            "--data-binary", json.dumps(body), base + "/v1/chat/completions"],
                           input=cfg, capture_output=True, text=True)
        if r.returncode:
            raise ConnectionError(f"curl {r.returncode}: {r.stderr[:300]} {r.stdout[:300]}")
        d = json.loads(r.stdout)
    else:
        d = json.load(urllib.request.urlopen(req, timeout=timeout))
    msg = d["choices"][0]["message"]
    u = d.get("usage", {})
    return {
        "wall_s": round(time.time() - t, 2),
        "finish_reason": d["choices"][0].get("finish_reason"),
        "content": msg.get("content") or "",
        "reasoning": msg.get("reasoning_content") or msg.get("reasoning") or "",
        "prompt_tokens": u.get("prompt_tokens"),
        "completion_tokens": u.get("completion_tokens"),
        "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        "gen_tps": u.get("generation_tokens_per_second"),
        "ttft_s": u.get("time_to_first_token"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--reasoning-effort", default=None, help="low|high|max, nothink, or prefill-nothink (GLM)")
    ap.add_argument("--max-tokens", type=int, default=32768)
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--parallel", type=int, default=1, help="requests in flight at once")
    ap.add_argument("--only", default="", help="comma-separated ids or a lang prefix, e.g. cpp")
    a = ap.parse_args()

    out_dir = os.path.join(ROOT, "results", a.tag)
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"model": a.model, "reasoning_effort": a.reasoning_effort, "max_tokens": a.max_tokens},
              open(os.path.join(out_dir, "_config.json"), "w"), indent=1)
    manifest = json.load(open(os.path.join(ROOT, "manifest.json")))
    if a.only:
        keys = a.only.split(",")
        manifest = [p for p in manifest if p["id"] in keys or p["lang"] in keys]
    key = api_key()

    def run_one(i, p):
        dest = os.path.join(out_dir, p["id"] + ".json")
        statement = open(os.path.join(ROOT, p["path"], "problem.md"), encoding="utf-8").read()
        for attempt in (1, 2):
            try:
                r = call(a.base, key, a.model, prompt_for(p["lang"], statement),
                         a.max_tokens, a.reasoning_effort, a.timeout)
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == 2:
                    r = {"error": str(e)[:500]}
                else:
                    time.sleep(30)
        r.update(id=p["id"], lang=p["lang"], difficulty=p["difficulty"], model=a.model,
                 reasoning_effort=a.reasoning_effort, parallel=a.parallel)
        json.dump(r, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"[{i}/{len(manifest)}] {p['id']:11s} finish={r.get('finish_reason')} "
              f"tokens={r.get('completion_tokens')} wall={r.get('wall_s')}s "
              f"{'ERROR ' + r['error'] if 'error' in r else ''}", flush=True)

    todo = [(i, p) for i, p in enumerate(manifest, 1)
            if not os.path.exists(os.path.join(out_dir, p["id"] + ".json"))]
    with ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
        for f in [ex.submit(run_one, i, p) for i, p in todo]:
            f.result()

if __name__ == "__main__":
    main()
