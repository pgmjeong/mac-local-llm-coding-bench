# mac-local-llm-coding-bench

Mac 한 대(M5 Ultra, 256GB)에서 [oMLX](https://github.com/jundot/omlx)로 돌린 로컬 LLM의 코딩 문제 풀이 결과와, 측정에 쓴 코드입니다. Muse Glimmer는 [Splash](https://github.com/incoai/splash)로도 돌려 비교했습니다.

같은 70문제를 세 가지 방식으로 풀게 했습니다.

- **단답, low:** 문제를 주고 답을 한 번만 받습니다. 생각(reasoning)은 low입니다.
- **에이전트, 생각 끔:** 파일을 쓰고, 빌드하고, 실행해 보면서 고칩니다. 생각은 끕니다.
- **에이전트, low:** 위와 같고 생각만 low로 켭니다.

## 결과

정답은 숨은 테스트를 모두 통과한 문제 수입니다.

| 모델 | 방식 | C++ (25) | C# (25) | Python (20) | **합계 (70)** | 어려운 문제 (10) | 출력 토큰 | 그중 생각 | 시간 |
|---|---|---|---|---|---|---|---|---|---|
| DeepSeek V4.1 Flash 1214 oQ2.5e | 단답, low | 25 | 23 | 19 | **67** | 10 | 274K | 222K | 34분 |
| | 에이전트, 생각 끔 | 23 | 20 | 19 | **62** | 4 | 229K | 0 | 34분 |
| | 에이전트, low | 25 | 25 | 20 | **70** | 10 | 318K | 192K | 45분 |
| NemoChonk Flash 422B oQ4e | 단답, low | 24 | 24 | 20 | **68** | 8 | 179K | 132K | 32분 |
| | 에이전트, 생각 끔 | 20 | 20 | 18 | **58** | 1 | 202K | 0 | 49분 |
| | 에이전트, low | 24 | 25 | 20 | **69** | 9 | 220K | 102K | 44분 |
| NemoChonk Nano 95B oQ4e | 단답, low | 24 | 23 | 19 | **66** | 9 | 204K | 156K | 14분 |
| | 에이전트, 생각 끔 | 21 | 20 | 17 | **58** | 7 | 232K | 0 | 22분 |
| | 에이전트, low | 23 | 25 | 20 | **68** | 9 | 238K | 114K | 19분 |
| Muse Glimmer 1.5 30B oQ4e | 단답, low | 21 | 22 | 19 | **62** | 5 | 71K | 18K | 8분 |
| | 에이전트, 생각 끔 | – | – | – | **측정 불가** | – | – | – | – |
| | 에이전트, low | 24 | 24 | 20 | **68** | 9 | 92K | 16K | 13분 |
| Qwen4 35B oQ4e + LoRA | 단답, low | 14 | 13 | 14 | **41** | 2 | 377K | 298K | 17분 |
| | 에이전트, 생각 끔 | 12 | 10 | 12 | **34** | 2 | 369K | 0 | 30분 |
| | 에이전트, low | 22 | 24 | 20 | **66** | 8 | 612K | 346K | 35분 |
| Qwen3.8 Flash Next oQ6e (LoRA 병합) | 단답, low | 22 | 20 | 안 함 | **42/50** | 6 | 287K | 238K | 19분 |

- 어려운 문제 10개는 나중에 추가한 C++ 5개와 C# 5개이고, 합계에 들어 있습니다.
- 시간은 문제별 소요 시간의 합을 동시 처리 수 4로 나눈 값입니다.
- 이 표의 Muse Glimmer 시간은 oMLX 0.8.9 전에 잰 값입니다. 새 버전과 Splash의 결과는 아래에 있습니다.

### Muse Glimmer: 엔진과 버전 비교

같은 모델 파일(oQ4e)로 low + 에이전트를 엔진만 바꿔 다시 돌렸습니다. 동시 요청은 모두 4개입니다.

| 엔진 | C++ (25) | C# (25) | Python (20) | **합계 (70)** | 어려운 문제 (10) | 출력 토큰 | 그중 생각 | 주고받은 횟수 | 시간 | 합계 속도 |
|---|---|---|---|---|---|---|---|---|---|---|
| oMLX 0.8.8 | 24 | 24 | 20 | **68** | 9 | 92K | 16K | 309 | 12.9분 | 119 tok/s |
| oMLX 0.8.9 | 24 | 24 | 20 | **68** | 8 | 88K | 15K | 308 | 5.8분 | 253 tok/s |
| Splash 1.9.1 | 24 | 25 | 20 | **69** | 9 | 83K | 13K | 286 | 2.9분 | 480 tok/s |

- 합계 속도는 출력 토큰을 시간으로 나눈 값입니다. 시간에는 코드를 빌드하고 실행한 시간도 들어 있습니다.
- **정답 수는 사실상 같습니다.** 세 번 모두 `cpp-25`에서 시간 초과가 났습니다.
- **oMLX는 0.8.9에서 2배 넘게 빨라졌습니다.** 이 버전부터 여러 요청을 동시에 처리할 때도 Muse Glimmer에 추측 디코딩(DFlash)을 씁니다.
- **Splash는 oMLX 0.8.9의 절반 시간에 끝냈습니다.** 다만 한 번에 하나씩 보낸 짧은 코딩 질문에서는 oMLX 0.8.9가 더 빨랐습니다(생성 속도 중앙값 297 대 242 tok/s).
- **추측용 보조 모델은 서로 다릅니다.** oMLX는 [4비트 변환본](https://huggingface.co/kaisers/Muse-Glimmer-1.5-30B-DFlash2-MLX-4bit), Splash는 [Meta 원본](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-assistant)을 썼습니다. 그래서 순수한 엔진 차이만 잰 값은 아닙니다.

### 에이전트가 주고받은 양

에이전트는 매번 앞 대화를 다시 읽어서 입력 토큰이 많습니다. 캐시로 재사용되는 부분도 포함한 수치입니다.

| 모델 | 생각 | 주고받은 횟수 | 입력 토큰 | 30번 제한에 걸린 문제 |
|---|---|---|---|---|
| DeepSeek | 끔 | 786 | 4.7M | 11 |
| DeepSeek | low | 461 | 2.6M | 0 |
| NemoChonk Flash | 끔 | 750 | 4.2M | 8 |
| NemoChonk Flash | low | 449 | 2.0M | 0 |
| NemoChonk Nano | 끔 | 910 | 5.4M | 13 |
| NemoChonk Nano | low | 524 | 2.6M | 0 |
| Muse Glimmer | low | 309 | 0.9M | 0 |
| Qwen4 35B + LoRA | 끔 | 1,501 | 10.4M | 37 |
| Qwen4 35B + LoRA | low | 1,023 | 12.0M | 11 |

## 알게 된 점

1. **low + 에이전트의 점수가 가장 높았습니다.** 에이전트로 측정한 다섯 모델 모두 그랬습니다. 단답 점수가 낮은 모델이 대체로 더 많이 올랐습니다. DeepSeek, Flash, Nano는 1~3문제, Muse Glimmer는 6문제, Qwen4 35B는 25문제를 더 맞혔습니다. 1~3문제는 우연일 수도 있는 차이입니다.
2. **생각을 끄고 에이전트로 보완하는 방식은 손해였습니다.** 측정할 수 있었던 네 모델 모두 단답 low보다 5~10문제를 더 틀렸습니다.
3. **생각을 꺼도 토큰이 줄어드는 정도는 모델마다 달랐습니다.** 에이전트끼리 비교하면 출력 토큰은 Nano 3%, Flash 8%, DeepSeek 28%, Qwen4 35B 40% 줄었습니다. 대신 주고받는 횟수가 1.5~1.7배쯤으로 늘었습니다.
4. **C#에서 도움이 컸습니다.** low + 에이전트는 다섯 모델 모두 C# 25문제 중 24문제 이상을 맞혔습니다.
5. **속도와 토큰까지 보면 Muse Glimmer가 가장 효율적입니다.** low + 에이전트로 68문제를 13분에 맞혔고, 출력 토큰은 같은 점수인 Nano의 40%쯤이었습니다. oMLX 0.8.9에서는 5.8분, Splash 1.9.1에서는 2.9분으로 줄었습니다.

## 읽을 때 주의할 점

- **설정마다 한 번씩만 돌렸습니다.** 1~3문제 차이로 순위를 매기기는 어렵습니다.
- 문제는 Claude Code로 만들었고, 정답 코드는 별도의 완전 탐색 코드와 대조해 확인했습니다. 다른 벤치마크 점수와 비교할 수 없습니다.
- 에이전트의 문제당 출력 토큰 한도는 생각을 끄면 48K, low는 96K입니다. 주고받는 횟수는 모두 최대 30번이고, 제한에 걸리면 그때까지 쓴 코드로 채점했습니다. 제한을 늘리면 생각 끔의 점수가 오를 수 있습니다.
- **Muse Glimmer의 "에이전트, 생각 끔"은 측정할 수 없었습니다.** 이 설정에서는 모델이 도구를 거의 부르지 않아 70문제 중 68문제에서 코드가 나오지 않았습니다. oMLX가 생각을 막으면서 바로 사용자에게 답하게 만들기 때문으로 보입니다. 코딩 실력을 나타내는 값이 아니어서 CSV에도 넣지 않았습니다.
- **Qwen4 35B에는 [Multilingual-Fix LoRA](https://huggingface.co/LPFchan/Qwen4-35B-A3B-Multilingual-Fix-LoRA)를 적용했습니다.** 답변에 다른 언어가 섞이는 문제를 고치는 LoRA이고, 병합하지 않고 oMLX의 LoRA 기능으로 얹었습니다. LoRA를 뺀 상태나 다른 양자화로는 측정하지 않아서, 점수에 준 영향은 모릅니다.
- NemoChonk Flash low 에이전트의 `cpp-22`는 다시 돌린 결과입니다. 첫 시도에서 모델이 도구 호출 형식을 잘못 썼는데, 당시 실행기에 재시도 기능이 없어 답 없이 끝났습니다. 재시도 기능을 넣은 뒤 이 문제만 다시 돌렸습니다.
- C++에서는 `<bits/stdc++.h>`를 쓸 수 없고, 문제에도 그렇게 적었습니다. Muse Glimmer 단답은 이 때문에 3문제가 컴파일 오류였습니다.
- 단답 결과는 oMLX 0.8.7(NemoChonk Flash와 Qwen4 35B는 0.8.8), 에이전트 결과는 엔진 비교 표를 빼면 모두 0.8.8에서 나왔습니다. 버전이 달라 시간 비교는 참고용입니다.

## 환경과 설정

| | |
|---|---|
| Mac | M5 Ultra, 256GB, macOS 27.2 |
| 서버 | oMLX 0.8.7 / 0.8.8 (엔진 비교는 0.8.9와 Splash 1.9.1도), 동시 요청 4개 |
| 채점 | Apple clang 21 (`-std=c++20 -O2`), .NET 11, Python 3.15 |
| 샘플링 | NemoChonk: temperature 1.0, top_p 1.0, top_k 0, min_p 0.005. 나머지: 서버 기본값 |
| 생각 끔 | `enable_thinking: false`, `reasoning_effort: low`, `thinking_budget: 0` |

- **NemoChonk은 `thinking_budget: 0`이 필요합니다.** `enable_thinking: false`만 넣으면 low로 동작해 생각을 계속합니다.
- **NemoChonk Flash는 256GB Mac에서 메모리 한도에 걸릴 수 있습니다.** oMLX 0.8.8은 필요한 메모리를 줄이기 전 크기(237.5GB)로 계산해, 기본값인 `balanced`에서 로드를 거부했습니다. 한도를 240GB로 직접 지정하니 올라갔고, 실제로는 약 196GB를 썼습니다. 이렇게 하면 다른 앱의 사용량에 따라 한도가 줄지 않으니 메모리를 지켜보면서 쓰세요.

## 파일

| | |
|---|---|
| `results/summary.csv` | 실행별 합계 |
| `results/per_problem.csv` | 문제별 판정, 통과한 테스트 수, 토큰, 시간 |
| `run_models.py` | 단답 실행기 |
| `run_agent.py` | 에이전트 실행기 (`bash`, `write_file`, `edit_file`) |
| `grade.py` | 채점기 |
| `verify_refs.py`, `tools/` | 정답 검증, 테스트 생성, C# 빌드 |
| `instructions/csharp.md` | 따로 실험한 C# 지시사항 (위 결과에는 쓰지 않음) |

**문제, 정답, 테스트 데이터, 모델 답안은 공개하지 않습니다.** 모델이 문제를 학습하면 이 벤치마크를 다시 쓸 수 없기 때문입니다. 그래서 위 결과를 그대로 재현할 수는 없지만, 문제를 직접 만들면 코드는 쓸 수 있습니다.

## 내 문제로 돌려 보기

문제마다 폴더를 만듭니다.

```
problems/<cpp|csharp|python>/<id>/
  problem.md      모델에게 보여 줄 문제. "## Sample Input 1", "## Sample Output 1" 아래에 코드 블록으로 예제를 넣습니다
  meta.json       {"id", "lang", "difficulty", "title", "time_limit_ms", "memory_mb", "checker": "exact"}
  tests/01.in, 01.out, ...
```

```bash
python3 tools/make_manifest.py
python3 run_models.py --model <모델 ID> --tag my-single --reasoning-effort low --parallel 4
python3 run_agent.py  --model <모델 ID> --tag my-agent  --think off --parallel 4
python3 run_agent.py  --model <모델 ID> --tag my-agent-low --think low --turn-tokens 32768 --total-tokens 96000 --parallel 4
python3 grade.py my-single my-agent my-agent-low   # 모델이 돌지 않을 때 실행
```

API 키는 `~/.omlx/settings.json`에서 읽거나 `LLM_API_KEY` 환경 변수로 넣습니다. Splash처럼 다른 서버를 쓰려면 `--base http://127.0.0.1:8000`을 더하고 `LLM_API_KEY`를 넣습니다(키가 없는 서버면 아무 값이나).

에이전트가 실행하는 명령은 macOS `sandbox-exec`로 격리합니다. 네트워크를 막고, 문제별 폴더에만 쓰게 하며, 홈 폴더의 파일 내용은 읽지 못하게 합니다. 완벽한 보안 장치는 아니니 믿을 수 있는 환경에서만 쓰세요.
