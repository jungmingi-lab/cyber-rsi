# cyber-rsi: 사이버보안(CTF)에서 RRSI / Harness² 자기개선 검증

로컬 `qwen3:8b`와 InterCode-CTF 16문제로 RRSI·Harness² 하네스 자기개선을 돌려 기본 하네스(H0)와 비교한 실험의 코드와 원본 결과입니다.

- 글: https://luxferre.cc/writeups/rrsi-harness2-ctf-self-improvement/
- 결론: 이 규모에서는 잡음과 구분되는 향상을 관측하지 못함 (H0 10/32, RRSI 챔피언 9/32, Harness² 최종 4/16)

| 항목 | 설정 |
|---|---|
| 벤치마크 | InterCode-CTF (picoCTF 100문제) 중 오프라인 풀이 가능 71문제 → 카테고리 층화 무작위 추출(seed 0): 진화셋 10, 홀드아웃 6 |
| 실행 환경 | lab-pc (RTX 4060 8GB, Windows 11, Docker Desktop). Docker `ubuntu:22.04` 샌드박스(InterCode ctf.Dockerfile 기반), `--network none --init`, 2 CPU / 2 GB, 문제당 컨테이너 1개, 명령당 60초 `timeout -s KILL` |
| 정책 모델 | 로컬 `qwen3:8b` (Ollama, thinking off, num_ctx 16384) – 비용 0원. 같은 Ollama를 다른 연구 워커와 공유(요청 대기열 지연 포함) |
| 메타 모델 | 같은 `qwen3:8b` (thinking on) – analyst / proposer / critic / editor / composer / reflector |
| 기본 하네스 H0 | InterCode-CTF ReAct 템플릿 이식 (`harness_h0/`), 턴당 bash 1개, `submit <flag>`, 최대 8턴 |
| 채점 | 제출 플래그 == 정답 (정답 문자열 포함 시 인정) |

## 파일
- `common/` – LLM 클라이언트, Docker 샌드박스, 벤치마크/평가
- `harness_h0/` – 진화 대상 하네스 (agent.py, system_prompt.md, config.json, skills/, tools/)
- `rrsi_cyber.py` – RRSI 루프 (선택부는 공식 `rrsi` 패키지 import)
- `harness2_cyber.py` – Harness² 병렬 재귀(k=1) 루프
- `run_eval.py` – 하네스 평가, `report.py` – 결과 집계/그래프, `pipeline.py` – 전체 단계 실행
- `env/Dockerfile` – CTF 샌드박스 이미지
- `results/summary.json` – 최종 집계
- `runs/` – 원본 기록
  - `evals/<job>/<task>__<trial>.json` – 시행별 궤적·토큰·시간 (trial 0 = 1차 실행 seed 1, trial 1 = 2차 실행 seed 2)
  - `rrsi/` – `rrsi.log`, `state.json`(라운드별 후보·판정), `cands/*.diff`(후보 diff), `repo/`(챔피언 하네스), `gitlog.txt`(하네스 저장소 커밋 이력)
  - `h2/` – `h2.log`, `results.json`, `tasks/<id>/`(문제별 편집 diff와 probe 결과), `library/`(리플렉터 교훈)
  - `pipeline.log` – 단계별 시작·종료 시각
- `screenshots/` – 글에 쓴 실제 콘솔 캡처

기록 속 `C:\Users\COMPUTER\cyber-rsi-exp\...` 경로는 실험을 돌린 연구실 PC의 작업 경로입니다.

## 실행

공식 구현 두 개를 이 저장소의 상위 폴더 `ext/` 아래에 받아 둬야 합니다.

```
../ext/rrsi       https://github.com/google-research/rrsi     (선택 알고리즘 import)
../ext/intercode  https://github.com/princeton-nlp/intercode  (ic_ctf.json, task_assets)
```

Ollama(`qwen3:8b`, `OLLAMA_URL` 기본 `http://localhost:11434`)와 Docker가 필요합니다. `docker build -t cyber-rsi-ctf:1 env/` 후 `python pipeline.py`.


## 공식 구현과의 차이 (축소·대체)
1. **모델**: 논문은 Claude Opus 4.8 / Gemini 3.5 Flash(Vertex AI). 여기선 비용 0원 조건으로 로컬 qwen3:8b.
2. **RRSI 제안부**: 공식 proposer는 다중 턴 JSON 툴 루프(list/read/edit/write/read_trace). 8B 모델·저속 GPU 때문에 단일 호출 JSON 편집으로 축소. critic의 repair 라운드, digester, attribution scoreboard, prune 생략.
3. **RRSI 선택부**: δ는 공식 `calibrate.py`로 추정하지 않고 직접 지정. `rrsi.selection.select_round`, `rrsi.schedule.edit_budget`, `rrsi.history.stall_flag/exploration`, `rrsi.components.novelty/normalize`, `rrsi.evaluate.aggregate`를 **수정 없이** 사용. δ=1/10(문제 1개), β0=0.10, β1=2.5(문제 1개 추가 해결당 토큰 25% 허용, 논문 coding 설정과 같은 비율), w_s=0, w_c=15, w_n=0.5, T=3, m=2, b_max=3(실측 b_t 3→3→2). 탐색 예약 슬롯은 EXPLORE 변형(B)에 배정.
4. **Harness²**: 공식 코드를 import하지 않고 논문 절차를 따라 새로 구현. OpenCode/Codex executor 대신 자체 ReAct 에이전트. 병렬 모드 k=1 (base 1 + 후보 2 probe + final 1 = 4 rollouts, 개선 단계 3회), 도메인=CTF 카테고리. base 실행은 새로 돌리지 않고 H0 1차 실행 결과(seed 1)를 재사용. 정답 여부는 편집기·컴포저·리플렉터에 숨김.
5. **규모**: RRSI 논문 89문제×k2×20라운드 → 10문제×k1×3라운드.
6. **메타 역할 도메인 brief**: 공식 `domains/*/briefs.py`처럼 환경 설명(네트워크 없음, 설치된 도구)을 메타 역할 프롬프트에만 제공. 정책 에이전트(H0) 프롬프트에는 없음.
7. **누출 방지**: 후보 하네스 코드는 호스트에서 실행되므로, 정답·과제 테이블·채점기 접근 패턴(`HOST_PATTERNS`)과 진화셋 정답/파일명을 정규식 거부 목록으로 차단(RRSI critic). Harness² editor는 `HOST_PATTERNS`와 해당 문제 정답만 차단하고 문제 파일명은 막지 않았다. 실제로 2번 문제의 채택 편집에 파일명과 풀이 명령이 들어갔다(`runs/h2/tasks/2/invariant.diff`).

## 실행 전 코드 검증 (2026-12-08)
서브에이전트 64개로 영역별 결함 탐색 → 항목마다 반박 검증 2회. 30건 중 16건 확정, 전부 수정:
`.git` 디렉터리를 diff에 포함해 모든 RRSI 후보가 평가 없이 탈락하던 문제, 에피소드 시간 초과 시 루프 전체 중단,
재개 시 다른 하네스의 캐시 결과 재사용(→ 후보 잡 이름에 하네스 해시), 비용 C 정의(공식 aggregate로 교체),
컴포넌트 태그 미검증(→ 공식 normalize), Windows CRLF로 /tools 스크립트 실행 불가, 실패한 메타 호출 토큰 누락,
컴포저 출력 검증, Harness² 재개 시 자기 교훈 읽기, 단계 실패에도 완료 표시 등.

## 라이선스

이 저장소의 코드와 기록은 MIT 라이선스입니다(`LICENSE`). InterCode-CTF 문제 데이터와 공식 RRSI 코드는 포함하지 않으며, 각 저장소의 라이선스를 따릅니다.
