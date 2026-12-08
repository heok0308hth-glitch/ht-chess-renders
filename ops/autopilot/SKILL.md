---
name: ht-autopilot
description: HT AUTOPILOT — unattended YouTube publishing engine for HT CHESS (and any HT Short): machine QA gate, git-backed ledger that blocks double or unapproved uploads, quota-aware dispatch to vidIQ/Windsor, relay push/clean, 48h metrics + day-alternating A/B judge, verified game queue. Use in every scheduled YouTube run and whenever a Short is gated, approved, published, measured or queued.
---

# HT AUTOPILOT — 사람 없이 돌아가는 업로드 공정

HT CONTROL ROOM이 "무엇을 읽을지" 정한다면, AUTOPILOT은 "무엇이 나가도 되는지" 정한다.
렌더가 끝난 MP4부터 공개 예약, 48시간 성과, 다음 주 실험까지를 기계 판정으로 잇는다. 스크립트가 할 수 있는 판단은 스크립트가 하고,
MCP 도구 호출(vidIQ·Windsor)만 세션이 한다. 그래서 토큰은 줄고 실수는 구조적으로 막힌다.

```bash
AP="python3 <이 폴더>/scripts/ap.py"      # doctor · ledger · gate · dispatch · relay · pulse · queue
```

## 0. 세션 시작 (호출 3번 이내)
1. `add_repo heok0308hth-glitch/ht-chess-renders (access push)` → `/home/claude/ht-chess-renders`에 `--depth 1` 클론.
   장부는 이 저장소 `main` 브랜치의 `ops/ledger.json`이다(영상은 `relay` 브랜치, 서로 안 섞인다).
2. `pip install --break-system-packages -q numpy pillow chess` (tesseract·ffmpeg는 기본 설치)
3. `$AP doctor` — 도구·장부·연결 스킬 확인. 장부가 없으면 첫 쓰기 때 자동 생성된다.

장부가 단일 진실이다. 상황판(board)은 사람이 읽는 요약이고, 에피소드 표는 `$AP ledger board` 출력을 그대로 붙인다.

## 1. 상태 흐름 — 거꾸로 못 가고, 건너뛰지 못한다
`queued → verified → built → gated → approved → relayed → uploaded → drafted → published → scheduled → live → measured`
- `approved`는 gate PASS(또는 WARN + `--warn-ok`)가 있어야 들어간다. `published`는 approved + 메타데이터가 있어야 하고, videoId가 이미 있으면 거부된다(중복 업로드 불가).
- `config approval=manual`(기본): 사용자의 "올려"가 승인이다 → `ledger set EP approved`.
  `config approval=auto`: gate PASS가 곧 승인이다. 사용자가 이렇게 바꾸라고 말했을 때만 바꾼다(`$AP ledger config approval=auto`).
- 막힌 편은 `ledger set EP --block "이유"`. 그 편만 멈추고 나머지는 계속 간다.

## 2. HT GATE — QA 스틸을 눈으로 보던 일을 기계가 한다
`$AP gate build/<file>.mp4 --ep EP07 --record` (메타는 장부에서 자동, spec.json은 같은 폴더에 있으면 자동)

| 검사 | FAIL | WARN |
|---|---|---|
| format | 1080×1920 아님, h264/yuv420p 아님, 무음, 길이 25–40.5s 밖, 95MB 초과(릴레이 한도) | fps 이상 |
| sound | 진짜 피크 > −1.0 dBFS, 라우드니스가 목표(−15.5…−11.5 LUFS)에서 4 LU 넘게 벗어남 | 목표 범위 밖 |
| motion | 첫 0.5초 정지(규칙 1), 7초 넘게 아무것도 안 움직임, 초당 3회 넘는 큰 섬광 | 4초 넘는 정지(규칙 4), 10초에 컷 9개 초과, 루프 이음새 약함(규칙 5), 0.3초 넘는 검은 화면 |
| safe (OCR 1초 간격) | 하단 UI(y>1500)·오른쪽 버튼 줄(x>960, y 980–1760)에 글자 | 상단 바(y<150)·왼쪽 가장자리 |
| spec | chess `qa.py check` 실패(페이싱·카메라·훅 길이) | — |
| meta | 제목 없음/60자 초과, 태그 500자 초과, 과거 publishAt, 같은 날 다른 편 | 경기 카드(`이름: 백 vs 흑` / `Date: … · 장소` / `Opening: … (ECO) · 결과`) 없음, #shorts·해시태그 2–3·댓글 질문 없음, 태그 수, 09:00 KST 아님, HT SCOPE 제목 점수 < 90 |
| same | — | 최근 6편과 제목 골격이 같음, 최근 3편과 훅 골격이 같음, 직전 2편과 CTA가 같음 |

- **업로드용 사본(maxrate 18M)을 검사한다.** 원본 CRF18은 93MB 안팎이라 릴레이 한도에 걸릴 수 있다. 한 편 검사는 30초 영상 기준 약 70초(OCR 포함).
- 종료 코드 0 PASS · 3 WARN · 1 FAIL. PASS가 아니면 `gate_sheet.jpg`(문제 시점 포함 8컷, Shorts UI 영역 음영) 한 장만 본다.
- WARN은 시트를 보고 괜찮으면 `ledger set EP --warn-ok`, 아니면 고쳐서 다시 gate. FAIL은 고치기 전에는 못 나간다.
- `same`은 YouTube의 반복·양산형 콘텐츠 정책을 막는 장치다. 걸리면 제목·훅·CTA 문장 구조를 바꾼다(경기 내용은 원래 다르다).
- 일반 영상(Claude 일상 쇼츠 등)은 `--kind general`(15–60s).

경기 카드 형식(설명 첫 3줄, 영어). 날짜·장소·오프닝은 기보 검증 때 본 출처의 값만 쓴다:
```
The Immortal Game: Adolf Anderssen vs Lionel Kieseritzky
Date: June 21, 1851 · London (casual game during the London 1851 tournament)
Opening: King's Gambit Accepted, Bishop's Gambit (C33) · White wins in 23 moves
```
YouTube API는 새 최상위 댓글을 달 수 없다(vidIQ·Windsor 모두 답글만 가능). 경기 정보는 설명에 넣는다.

## 3. HT DISPATCH — 오늘 나갈 것과 정확한 호출 목록
`$AP dispatch` (요약) / `$AP dispatch --json` (실행할 단계 전부) / `--apply-moves` (지나간 슬롯 재배치를 장부에 반영)
- 대상: 승인된 편(auto 모드면 gate PASS). 공개일 빠른 순. 하루 한 편, 09:00 KST.
- 한도는 태평양 날짜 기준(17:00 KST 리셋): vidIQ publish `quota.vidiq`(3) → Windsor upload `quota.windsor`(1) → 나머지는 deferred.
- `config windsor_expires`(현재 2026-12-24, Windsor 체험판 끝) 이후에는 Windsor 경로와 예약 확정 단계를 자동으로 뺀다(vidIQ만). 성과는 HT SCOPE 공개 수치로 대신한다(사용자: 유료 전환 안 함). 만료 직전(12-23) 실행에서 Windsor 전체 기간을 한 번 더 받아 m48을 확정해 둔다.
- 09:00 슬롯까지 45분이 안 남았거나 지났으면 그 편을 비어 있는 다음 날로 옮긴다. 늦게 올려서 다른 날 편과 겹치게 두지 않는다.
- 각 action의 `steps`를 순서대로 실행하고, 단계마다 `record` 줄의 명령으로 결과 id를 장부에 남긴다. 단계 `args`는 실제 도구 스키마에 맞춰 둔 것이다.
  vidIQ 경로: `vidiq_video_upload` → `vidiq_social_post_draft_create` → (`draft_get`으로 publishAt 확인) → `vidiq_social_post_publish` → Windsor `update_video_details`로 예약 확정.
  Windsor 경로: `execute_action upload_video` 한 번(private + publish_at).
- 중간에 실패하면 거기서 그 편만 멈추고 `--block`에 이유를 적는다. 다음 실행이 남은 단계부터 이어 간다(id가 있는 단계는 건너뛴다).

## 4. 릴레이
- `$AP relay push build/a.mp4 build/b.mp4` → orphan 커밋 하나로 `relay` 브랜치를 덮어쓰고 raw URL을 출력한다(95MB 초과는 거부).
- 그날 할 일이 끝나면 `$AP relay clean [--keep 남은파일…]` — dispatch 요약의 `relay after run` 줄대로 한다.
- 업로드용 사본 규격: `libx264 -preset slow -crf 18 -maxrate 18M -bufsize 36M -pix_fmt yuv420p -movflags +faststart`, 오디오 copy.

## 5. HT PULSE — 48시간 성과와 실험 판정
1. Windsor `get_data`(youtube, account 166354, fields video·views·engaged_views·average_view_percentage·subscribers_gained,
   `date_preset last_7dT`) 결과를 파일로 저장 → `$AP pulse ingest rows.json --src windsor`. 실패하면 HT SCOPE `video <ids> --json`으로 → `--src scope`.
2. 각 편의 36–80시간 사이 측정값 중 48시간에 가장 가까운 것을 m48로 고정한다. 상황판 숫자 칸은 여기서만 채운다.
3. 실험은 **하루씩 번갈아** 배정한다(`$AP pulse arm 2026-12-14` → 그날의 훅 종류 등). 같은 주, 같은 채널 크기에서 비교하므로 주차끼리 비교할 때 생기는 착시가 없다.
   `ledger add` 때 그날의 arm이 자동으로 `exp`에 기록된다. 제작은 그 값을 따른다.
4. `$AP pulse judge` → engaged%(스와이프 대용) 비교, 부트스트랩 90% 신뢰구간. 양쪽 3편씩 모이기 전엔 WAIT.
   Windsor가 끝나면(유료 전환 안 함, 12-24) 양쪽에 공통으로 있는 지표로 자동 전환한다: engaged% → 평균 시청률 → 좋아요율 → 48h 조회수.
   공개 수치는 HT SCOPE `video <ids> --json`(1u/50개)로 매일 받는다. 하루씩 번갈아 배정하므로 조회수 비교도 공정하다.
   KEEP/REVERT/NO-EFFECT가 나오면 `--close`로 기록하고 변수 은행의 다음 변수로 넘어간다.

## 6. HT QUEUE — 기보 창고
- `$AP queue import list.txt`(예약 작업의 대기열 목록) · `$AP queue cache "HT CHESS PGN cache.md"`(검증본 흡수)
- `$AP queue next --need-pgn --n 2` → 아직 검증 안 된 다음 경기. 출처 두 곳에서 PGN을 받아 `a.pgn`·`b.pgn`으로 저장 →
  `$AP queue verify "경기명" a.pgn b.pgn --src URL1,URL2` (python-chess로 합법성 확인 + 수순 비교, 전치는 최종 국면이 같으면 통과).
- 제작에 쓰면 `$AP queue use "경기명" EP07`. Drive 캐시 갱신은 `$AP queue cache-out` 출력으로 새 파일을 만든다.
- 일일 디스패치가 가벼운 날마다 1–2경기를 미리 검증해 두면, 주간 배치는 렌더만 하면 된다.

## 7. 실행 책임 분담 — 예약 작업 두 개
| 예약 작업 | 시각 | 하는 일 |
|---|---|---|
| HT CHESS 주간 쇼츠 제작 | 수 13:49 KST | 7편 렌더 → `ledger add`·`meta` → `gate --record` → 승인 목록 보고(manual) → `dispatch` 실행 |
| HT AUTOPILOT 일일 디스패치 | 매일 17:23 KST (한도 리셋 직후) | `dispatch --apply-moves` 실행 → relay clean → `pulse ingest`·`judge` → 다음 경기 1–2개 검증 → 상황판 갱신 |

사용자의 "올려"가 대화 중에 오면 그 자리에서 `ledger set EP approved` 후 `dispatch`를 바로 돌린다.

## 8. 알림과 실패
- 알림은 사람이 손써야 할 때만 보낸다(PushNotification, 한 줄): FAIL 편, 승인 대기 목록, 업로드 단계 실패, 렌더 실패, 장부 push 실패.
  매일 정상 처리는 알리지 않는다. 상황판에 남는다.
- 같은 오류가 두 번 나면 재시도하지 않고 `--block` + 알림.
- 장부 push가 4번 실패하면(권한·네트워크) 업로드를 멈춘다. 장부 없이 업로드하면 중복이 생길 수 있다.

## 9. 품질 바닥선 (절약 대상 아님)
- gate PASS 또는 WARN 확인 없이 나가는 영상은 없다. 숫자는 조회한 것만 쓴다.
- 제작 쪽 바닥선(PGN 두 출처, 엔진 검증, 자기 채점 80점)은 chess-shorts·ht-control-room 규칙 그대로다.

## 파일
- `scripts/ap.py` CLI · `scripts/autopilot/{gate,ledger,dispatch,pulse,gamequeue,util}.py`
- `tests/test_autopilot.py` 오프라인 테스트(장부 가드, 한도·재배치, 48h·판정, 기보 검증, 골격 비교). 엔진을 고치면 먼저 돌린다.
