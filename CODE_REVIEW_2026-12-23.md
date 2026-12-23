# Basalt GUI 전체 코드 리뷰 보고서

- **작성일**: 2026-12-23
- **기준선**: main 브랜치 `99f21b5` (작업트리 클린 상태에서 리뷰)
- **테스트 기반선**: `python -m pytest tests/ -q` → **111 passed, 3 skipped** (전 리뷰어 동일 확인)
- **검토 범위**: 앱 코드 약 7,300줄 전수 + 테스트 1,040줄
- **방법**: 리뷰어 3명(nvidia/z-ai/glm-5.3-flash) 병렬 검토(벤치 레이어 / UI 레이어 / 테스트 품질) + 메인 세션 직접 검토(config_io.py, controller.py, fields.py, basalt-gui.pyw). 핵심 소견은 파일:줄 단위로 교차 재검증함.

## 총평

전체적으로 **양호한 코드베이스**다. Qt 무의존 로직(config_io/bench)·컨트롤러·뷰 레이어 분리가 명확하고, 시그널 22종 연결 누락/중복 없음, 워커는 전부 QThread+시그널로 UI 블로킹 없음, 타이머/위젯 부모화·버퍼 상한 등 메모리 위생도 통과했다. 도움말에 측정 근거를 명기하는 문서화 수준도 좋다.

다만 두 가지 체계적 패턴이 발견됐다:

1. **실패 경로 복구 비대칭** — 성공 시그널만 UI 상태를 복원하고 실패 경로는 방치 → 버튼 영구 잠김 (Required R1·R2)
2. **버전 업테이션(0.8→0.11) 잔여물 누적** — 오래된 경고 문구, 죽은 카드 빌더, 고아 QSS 셀렉터, 미등록 검증 필드 (R4·R5, N1~N3, 데드 코드 인벤토리)

---

## Required (수정 권장, 영향력순)

### R1. 서버 꺼진 상태에서 '언로드' 클릭 → 버튼 영구 고정 ✅재현가능

- `status_panel.py:446-452`가 버튼을 끄고 "언로딩 중…"으로 바꾸는데, 복구 경로는 성공 시그널 `_on_unloaded`(454-456) 하나뿐이다.
- 서버가 꺼져 있으면 `_unload_payload`의 `urlopen`이 URLError를 던진다 → `controller._handle_failed`(905-921)는 kind `"unload"`/`"cache_clear"` 분기가 없어 그냥 `error` 시그널만 보낸다 → `view._on_error`(1696-1726)도 이 두 kind를 미처리(status bar 표시로 끝남).
- **결과**: 버튼이 앱 재시작까지 "언로딩 중…"/"지우는 중…" 먹통. `cache_btn`(464-478)도 동일. 가장 자주 닿는 버그다.
- **수법**: `_on_error`에 두 kind 분기 추가(버튼 enabled + 텍스트 원복). 뷰 한 곳만 고치면 된다.

### R2. 벤치 정상 완료 후처리 무방비 → 실행 버튼 영구 잠김

- `bench_worker.py:95-105`: 프로세스 종료 후 `save_log`→`parse_output`→`make_entry`→`result.emit` 구간 전체에 try가 없다. `save_log`는 mkdir/write/stat에서 OSError 가능(`bench.py:331, 414, 417`).
- 예외로 `run()`이 탈출하면 result/failed 시그널 모두 소멸. 컨트롤러는 `finished`로 내부 플래그만 풀고(`controller.py:1278-1283`), 뷰 버튼 복구는 두 시그널뿐(`bench_panel.py:416, 456`) → "측정 중…" 무한 고정. 이후 `cancel_bench()`가 False를 반환해 오류조차 사용자에게 안 보인다.
- **수법**: 95-105행을 try/except 감싸 실패 시 `self.failed.emit(...)`.

### R3. 벤치 취소 경쟁 — 취소 후에도 GPU 수 분 독점

- `bench_worker.py:39-47`: `cancel()`이 `_proc`가 None이면(서버 헬스 확인 최대 3초 창, `config_io.py:746`) 플래그만 세운다. `run()`은 Popen 후 취소 재검증이 없고, 출력 루프는 첫 줄에서 break → `wait()`가 프로세스 **자연 종료까지 블록**(79-81행).
- **결과**: 취소 한 번으로 벤치가 끝날 때까지 돌고 마지막에 "벤치마크를 취소했습니다"라고 거짓 보고. 두 번째 취소를 눌러야 kill된다.
- **수법**: Popen 직후 `if self._cancelled: self._proc.kill(); self.failed.emit(...); return` 재검사 추가.

### R4. 오래된 경고 문구 — kv-resident 설정이 있는데 "없음"이라고 알림

- `config_io.py:533-534`: 4-bit KV 경고가 "(이 도구에는 kv-resident 설정이 없어 해당 없음)"이라 주장한다.
- 그런데 `fields.py:80-85`는 kv-resident를 폼 필드로 노출하고, `validate()` 자신도 554-563행에서 검사한다. 0.11.0 신설 시 문구가 갱신되지 않았다. 사용자가 실제 엔진 거부 조건(4bit + kv-resident 병행 불가)을 무시하게 만든다.
- MACHINE_OPTIMAL이 kv=nvfp4라 기준 PC에서는 저장할 때마다 이 문구가 뜬다.
- **수법**: 괄호 문구를 현재 UI 사실(kv-resident 필드 존재 + 4bit 조합 거부 조건)에 맞게 갱신.

### R5. `suffix-draft` 숫자 검증 누락

- `fields.py:107`에서 추가된 필드(commit `decabc1`)인데 `config_io._NUMERIC_FIELDS`(238-274)에 미등록 — 전 저장소 grep상 유일한 등장 지점이 fields.py다. 문자열 `"8"`이 로드·검증을 우회한다.
- 나머지 모든 int/float 폼 필드는 등록돼 있어 일관성이 깨진다.
- **수법**: `_NUMERIC_FIELDS`에 `("models", 0, "suffix-draft"): "int"` 추가.

### R6. Windows 취소 시 프로세스 트리 미종료 [추정]

- `bench_worker.py:44-47`의 `proc.kill()`은 basalt-bench 직접 자식만 죽이고, 자식으로 띄운 엔진(basalt.exe)은 VRAM/GPU를 점유한 채 고아로 남을 수 있다(`tests/test_bench.py:18` 샘플 출력이 엔진 기동을 보여줌).
- 엔진이 자식 종료를 자체 처리하는지는 엔진 소스가 외부라 확인 불가 → **추정**. 실측 필요. 필요시 `taskkill /PID <pid> /T /F` 또는 Job Object 전환.
- 참고: `server_busy_reason`(bench.py:154-160)은 GUI 서버 포트만 검사하므로 고아 엔진을 다음 실행 전에 잡아내지 못한다.

### R7. 테스트 공백 — 안전-critical 경로 4건

1. **`_stop_payload` 무테스트**(`controller.py:718-791`): already/stopped/needs_force/busy/cancelled 5상태 + bat→serve 점진 종료 2단계 + force+pids 강제 분기 전체가 grep상 테스트 0개. taskkill로 프로세스를 죽이는 로직이라 회귀 위험이 최고다. 모듈 레벨 함수라 mock만으로 순수 테스트 가능.
   - 제안 케이스: already(포트 닫힘), bat 정상 종료 성공, serve 정상 종료 실패→needs_force, force 성공/실패(busy), cancel.
2. **재시작 체인 무테스트**: `_restart_pending`(`controller.py:895-899`), `restart_server`(1189-1201), `cancel_server_op`(1213-1219), `shutdown`의 체인 차단(937) 전부 미검증. 기존 Controller 테스트는 `check()` 중복 방지 1건뿐이다.
   - 제안: stopped→start 제출됨 / cancelled→미제출+busy 해제 / shutdown 후 체인 미발화 3케이스.
3. **SSE chunked 분기 무테스트**(`controller.py:391-434`, 약 45줄): hex 크기 파싱·trailer 소비·skip_crlf·비정상 크기 줄 처리가 실서버가 `Transfer-Encoding: chunked`로 응답할 때만 돈다. 리뷰어가 수동 프로브로 정상 청크 분해 파싱을 확인 → 잠재 버그는 아니며 순수 커버리지 공백. LF-only(`\n\n`) 헤더 분기도 미테스트.
4. **스파크라인 위젯 테스트가 전체 스위트에서 항상 skip** ✅재현 확인: 단독 실행 시 6 passed/1 skipped인데, `test_controller.py:207-210`의 `HealthGuardTest.setUpClass`가 남긴 QCoreApplication이 `_app_instance()`(`test_sparkline.py:22-36`)의 QApplication 생성을 거부해 3건 전부 skip된다. pytest 알파벳 순서상 test_controller가 항상 먼저 실행됨을 확인(test_controller+test_sparkline 동시 실행에서 19 passed/3 skipped 재현). 위젯 그리기 경로 테스트가 사실상 죽어 있다.
   - **수법**: HealthGuardTest도 QApplication으로 생성하거나 세션 공유 QApplication 픽스처로 통일. (3개 skip 중 1건은 `BASALT_GUI_PAINT_TEST=1` 옵트인이라 의도된 skip.)

---

## Nit (선택)

| # | 위치 | 내용 |
|---|------|------|
| N1 | config_io.py:258-259 | `"vram-reserve-mib"` 키 중복 정의(dict라 무해, 잔여물) — 테스트 리뷰어도 독립 발견 |
| N2 | status_panel.py:537 | `self._dash` 유령 참조 — 전 저장소 미설정, 항상 폴백(300) 동작 |
| N3 | view.py:15 / status_panel.py:11,14,17,22 | 미사용 import: `datetime`(view), `partial`·`QFont`·`QGroupBox`·`QProgressBar`(status_panel) ✅grep 확인 |
| N4 | bench_panel.py:459-462 | `setProperty("error","true")`를 소비하는 QSS 셀렉터 없음 → 실패 요약이 평범한 회색 스타일. 성공 시 속성 미복원도 잠재 결함 |
| N5 | status_panel.py:130 / log_panel.py:130 | 로그 자동 스크롤이 매 줄 맨 아래로 강제 — 위로 올려놓고 과거 로그를 읽으면 덮어씀 |
| N6 | view.py:590 | `setCentralWidget(central)` 무의미 중복 호출(_build에서 재설정) |
| N7 | bench.py:361-367 | 이력 `write_text` 비원자적 쓰기(config_io 저장 관례와 불일치, 저가치 데이터라 Nit) |
| N8 | bench.py:336-345 | `load_history`가 항목 내부 구조(rows/quality) 무검증 → 손상 파일에서 포맷터 AttributeError 가능 |
| N9 | bench.py:487-489 | 경과시간에 벽시계(`time.time`) 사용 — 시스템 시각 변경 시 음수 저장 가능, `time.monotonic()` 권장 |
| N10 | bench.py:400-407 | 로그 잘림 시 총 2001줄(head 1000+마커 1+tail 1000), off-by-one |
| N11 | pricing_dialog.py:209-218 | 가격/누계 워커의 비-HTTP 실패(연결 거부 등) 시 다이얼로그 무반응(status bar만 표시) |
| N12 | tests/test_config_io.py:150-165 | 백업 정리 단언이 `BACKUP_KEEP_LIMIT=1`에 하드 결합 — 상수 변경 시 테스트 의도 어긋남 |
| N13 | tests 전체 | `validate()` 미커버 분기 다수(4-bit 경고, gpu 복수카드+모드 누락, split, vision 비표준값, idle-sleep Linux 전용, peer-reserve-mib, conversation-idle 음수, web-port 범위, queue-timeout 파싱 실패 등), `_clean_basalt_version`·`_format_log_line` 무테스트(수동 확인 정상), formatters.py·window_state.py 테스트 0건 |

## FYI (참고, 조치 불필요)

- **폴링 배지 플리커**: view.py:1179이 매 틱 상태 배지를 지웠다 다음 state 프레임(1s)에 복원 — 코스메틱.
- **start_streams 낙관적 표시**: status_panel.py:438-444가 "이미 수신 중"만으로 초록 표시 — 재연결 백오프 중에도 그럴듯함, 다음 stream_status 신호에 교정됨.
- **닫기 지연**: `stop_streams`의 `w.wait()`(controller.py:1044-1046)가 SSE 읽기 타임아웃(최대 2초)만큼 창 닫기를 블록 — 설계상 안전.
- **지연 로그 파일 재오픈**: 창 닫은 뒤 도착한 log_line 한 줄이 로그 파일을 다시 열고 헤더를 또 씀(log_panel.py:133-145). 무해하나 흔적 남음.
- **closeEvent 모달 중첩**: 저장/강제 종료 확인이 모달 exec()로 돈다(view.py:1476-1514). `_busy_ui`·컨트롤러 `_busy` 가드로 이중 진입은 실질 차단 확인됨. 관례적 패턴.
- **벤치 config 체크 + 빈 경로 UX**: bench_panel.py:379에서 `use_config=""`가 되어 모델 분기로 빠지고 안내 문구가 모드와 어긋날 수 있음.
- **CREATE_NEW_CONSOLE 직접 참조**: test_controller.py:181이 Windows 전용 속성이라 비윈도에서 AttributeError — 프로젝트가 Windows 전용이라 수용 가능. 같은 테스트의 다른 검사는 getattr 방어를 써서 대조적.
- **의존성 관리 부재**: requirements.txt/pyproject.toml 없이 PySide6 의존이 README+런처 후보 탐색에만 의존. 재현 빌드가 어렵다.

## 데드 코드 인벤토리 (규칙대로 발견 사실만 보고, 삭제 전 승인 필요)

전 저장소 grep에서 호출부 0건 확인:

- `status_cards.py:180,272,319` — `make_dashboard_card` · `make_gpu_section` · `make_slot_section`
- `ui_widgets.py:36` — `_make_metric_card`
- `bench_panel.py:465` — `_on_bench_error` (view가 error 시그널을 `_on_bench_failed`에 직접 연결하므로 미사용)
- 고아 QSS 셀렉터(ui_styles.py): `[hero="true"]`(53,60행), `[heroButton="true"]`(83-91행), `[nestedCard="true"]`(337행) — 대응 위젯 없음

## 구조 제안 (동작 불변 이동, 승인 후 진행)

- **view.py 1,684줄 과대**: 설정 폼 조립(~390줄: `_build_settings_tab` + `_make_input`/`_make_rec_button`/브라우즈 빌더)을 `SettingsFormMixin`으로 분리하면 약 1,100줄로 감소. 기능 탭은 이미 믹스인으로 분리돼 있어 경계도 명확하다.

---

## 판정: Request changes

R1·R2는 버튼 영구 잠김이라는 즉시 재현 버그, R4·R5는 사용자 오도/검증 우회라 수정 가치가 높다. R6는 실측 후 결정, R7은 테스트 추가 작업이다. Critical(크래시·데이터 유실·시크릿 노출)은 0건 — 시크릿 검사도 통과(API 키는 Password 모드 QLineEdit 메모리 보관, window_state 저장 대상 제외, 전송은 Authorization 헤더뿐, 하드코딩 없음).

### 다음 단계 제안

1. **R1~R5 일괄 수정** + 전체 테스트 재실행 후 커밋 (가장 추천)
2. 데드 코드 4종 + 미사용 import(N3) 정리 포함 여부 결정
3. view.py SettingsFormMixin 분리 착수 여부 결정
4. R6 엔진 고아 VRAM 실측 (`basalt-bench 취소 후 nvidia-smi 확인`)
5. requirements.txt 추가 (의존성 재현성)
