# Basalt 설정 도우미

Basalt LLM 엔진의 설정 파일(`basalt_config.json`)을 GUI로 편집하고,
서버 시작/끄기, 상태·로그 확인, 사용량(가격/누계) 관리, 벤치마크 실행과 결과
확인(이력 저장)을 한곳에서 하는 도구입니다. **Basalt 0.12.0** 기준으로 동작합니다.

## 실행 방법

- `basalt-gui.pyw`를 더블클릭합니다 (콘솔 없는 실행, PySide6 확인 후 재실행).
- 또는 프로젝트 루트에서: `python -m basalt_gui.view`

PySide6가 필요합니다(`pip install -r requirements.txt`). Basalt 설치 폴더는 `BASALT_ROOT` 환경 변수, 후보 폴더의
`bin\basalt.exe`, PATH 순으로 자동 탐색하며 찾지 못하면 `C:\basalt`를 기본값으로 씁니다.

## 주요 기능

- **설정 편집**: 모든 항목에 영문 키 첫 줄 + 한글 설명 툴팁. 바뀐 항목은 노란색으로 표시.
  저장은 백업 후 원자적 쓰기(BOM 없는 UTF-8). 설정 파일에 없는 키는 보존합니다.
  - 설정 화면은 초보자도 찾기 쉽게 **기본 / 메모리·속도 / 답변 품질 / 서버·고급** 탭으로 나뉘고,
    각 탭 안은 목적별 카드(제목 + 한 줄 설명)로 묶여 있습니다. 처음에는 `기본` 탭만 보면 됩니다.
  - 추천값이 있는 항목에만 추천 버튼이 나타납니다.
  - **빠른 설정** 버튼으로 이 PC 최적(또는 공식 기본값)·메모리 여유·엔진 기본값을 한 번에 넣을 수 있습니다.
    엔진 기본값은 모델 파일은 그대로 두고 LoRA·메모리·품질·서버 설정을 Basalt 기본값으로 되돌리며,
    엔진이 직접 고르는 항목은 설정에서 지우고 원래 파일에 없던 키는 새로 넣지 않습니다.
- **서버 제어**: 시작/끄기/재시작(서버 로그가 보이는 cmd 콘솔에서 실행 — 창을 닫으면 서버도 끝남), 모델 언로드, 대화 캐시 비우기.
- **상태 대시보드**: 핵심 KPI 카드(디코드·프리필·첫토큰·컨텍스트 사용률)와 추세 그래프,
  메모리·요청·누적 사용량으로 묶은 요약 스트립, 슬롯 상태 타일, GPU 중심 하드웨어 보드
  (단일 GPU면 사용률·VRAM·온도·전력을 큰 카드로, 옆에 CPU·RAM·디스크 타일),
  최근 요청 요약 행(소요 시간·속도·토큰 수), 로그 패널. 자세한 표는 각 카드의
  `상세 표 보기` 버튼으로 펼칩니다. 헤더에 Basalt 버전 자동 표시와 서버 경과 시간
  (`03시 34분간 서버 실행 중`) 표시.
- **가격 및 누계**: `사용량` 버튼에서 입력/출력/캐시 단가(백만 토큰당 USD)를 설정합니다.
  서버에 저장된 가격이 없으면 Qwen4-35B-A3B 공식 API 가격(알리바바 클라우드 Model Studio,
  싱가포르 기준 입력 $0.06 · 출력 $0.36 · 캐시 히트 $0.003 / 1M)이 기본값으로 채워집니다.
  `프리셋`에서 GPT-6.2 Sol·GPT-6.3 Astra(OpenAI), Claude Sonnet 5.6·Opus 5.6(Anthropic),
  Gemini 3.8 Flash·4 Argon(Google) 공식 가격(2026-12 기준)을 바로 넣을 수 있고,
  `같은 사용량을 유료 API 가격으로 계산하면` 표에서 지금 누계를 각 API 가격으로
  계산한 비용을 싼 순서로 비교합니다.
- **추천값(✓)**: 기준 사양(Ryzen 5 9600 · RTX 5060 8GB · RAM 32GB)과 같으면 측정된
  최적값을, 다른 PC에서는 공식 기본값만 추천합니다. 컴퓨터마다 다른 항목은 버튼이 꺼집니다.
- **로그**: 화면은 새 시작마다 깨끗하게, 파일(`%LOCALAPPDATA%\BasaltGui\basalt_gui.log`)은
  이어서 기록합니다.

## Basalt 0.12.0 지원 항목

- 0.12.0 서버와 호환 확인: 설정 파일 형식(version 2) 그대로. 제거된 `control-vector*`·`cvec-*`
  플래그는 이 도구에서 원래 쓰지 않았습니다.
- 새 설정 항목: `adapter`(LoRA·제어 벡터), `terse`(Qwen4 terse 블록), `log-colors`(서버 콘솔 색상),
  `late-edit-checkpoint`(수정 체크포인트), `mmap-experts`(파일 매핑 전문가, Mistral 5 Nano 지원),
  `pool-affinity`(자동 풀 코어 선택).
- `kv-resident`에 숫자 셀 수 외에 `host`·`auto`를 입력할 수 있습니다(Mistral 5 Nano·Muse Glimmer 1.5).
- `kv-disk`는 `kv=int8` 외에 `kv=fp16`도 지원합니다.
- `adapter` 입력칸은 모델 파일 바로 아래에 한 줄 전체 폭으로 있고, 찾아보기 버튼 메뉴에서 파일·폴더를 고릅니다.
  경로 문자열과 JSON 객체·목록을 모두 받습니다. 옆의 목록 버튼(**LoRA/제어 벡터 관리**)으로 여러 LoRA/제어 벡터를
  추가·삭제·순서 변경하고 강도(`scale`)를 조절할 수 있으며, 여러 개는 합쳐서 적용됩니다.
  별도 모델 이름(`base`+`adapter`)으로 여러 항목을 쓰려면 설정 파일의 `models`에 직접 추가해야 합니다
  (이 도구는 첫 모델 항목만 편집).
- 어댑터 항목이 있는 설정에서는 요청마다 `model` 이름이 필수입니다(없거나 모르면 404).
- 0.12.0 동작 변경 메모: Hy4-flash 기본 `vram-reserve-mib` 1,536 → 512MiB, `suffix-draft`는
  Mistral 5 Nano·Muse Glimmer 1.5에서 미지원, `expert-profile-save`는 DeepSeek 4.1도 지원합니다.

## Basalt 0.11.0 지원 항목

- 0.11.0 서버와 호환 확인: 설정 파일 형식(version 2) 그대로, 제거된 플래그 없음.
- 새 설정 항목: `kv-disk`(KV 디스크)와 그 조건 값 `kv-resident`(KV 상주 셀),
  `vision-cache-mib`(미디어 캐시 크기), `conversation-cache-page-lock`(대화 페이지 고정),
  `conversation-cache-park-mode`(디스크 저장 방식), `listen-fd`(리슨 FD, Linux 전용).
- `gpu-mode` 선택지에 `tensor` 추가: Qwen4-35B-A3B·Mistral 5 Nano를 두 카드가 모든 레이어를
  나눠 계산합니다(RTX 50/sm_120 두 장 필요, Mistral 5 Nano는 한 슬롯·vision off 조건).
- `spec`(예측 창) 상한을 64로 확대: Qwen4-35B-A3B는 한 카드·슬롯 1에서 반복 시리즈를
  최대 32행까지 검증합니다(`--spec 32`).
- 0.11.0 동작 변경 메모: `ram-reserve-mib`는 호스트 RAM 기준으로 적용(컨테이너 몫은 2GiB로 제한),
  `prompt-cache-every` 기본이 0(끔)으로 바뀌었으며 이 항목은 GUI에 없습니다.
- 웹 콘솔에서 설정 파일을 직접 편집할 수 있게 됐습니다. API 키 없이 서버를 띄우면 같은 사설망의
  누구나 설정을 바꿀 수 있으니(접근·프로그램·덮어쓰기 파일·디버그 항목 제외) API 키 사용을 권합니다.
- 미노출 항목: `diag-tensor-link`(진단용), `prompt-cache-every`.

## Basalt 0.9.0 지원 항목

- 0.9.0 서버와 호환 확인: 상태/로그 스트림(SSE), 가격·누계 API, 모델 언로드,
  대화 캐시 비우기.
- 웹 UI 한국어 번역이 0.9.0에 공식 포함되어 별도 한글 패치가 필요 없습니다.
- `drafter` 선택지에 `dmtp`(MTP 첫 토큰 + DFlash 2 블록)를 추가했습니다.
  0.9.0부터 레이어 분리(split)에서는 DFlash 2가 기본입니다.
- 설정 파일·API 키 파일의 UTF-8 BOM을 0.9.0 엔진이 허용합니다(저장은 계속 BOM 없는 UTF-8).
- 새 설정: `kv-pool`(KV 풀 바닥값), `web-host`/`web-port`(웹 포트 분리),
  `max-loaded-models`(동시 모델), `max-queue`/`queue-timeout`(대기열 제한),
  `expert-cache`(전문가 VRAM 캐시).
- `kv=q4_0`은 제거된 값이라 선택지에서 빼고, 파일에 남아 있으면 경고합니다.
- 여러 파일로 나뉜 팩(`NAME-01.basalt`…)은 1번 파트만 목록에 표시합니다.
- 웹 포트 분리 시 상태 스트림·언로드·웹 UI 열기가 자동으로 웹 주소/포트로 전환됩니다.
- 대화 캐시 비우기(`POST /v1/cache/clear`) 버튼을 설정 탭에서 제공합니다.

## 폴더 구조

```text
basalt-gui.pyw     런처 (PySide6 확인, 후보 인터프리터 탐색)
basalt_gui/        앱 패키지
  config_io.py       설정 모델: 로드/저장(원자적)/백업/검증/헬스체크/하드웨어 감지 (Qt 무의존)
  controller.py      컨트롤러: QThread 워커, SSE 스트림, 서버 시작/끄기, 벤치마크 실행
  view.py            메인 창과 앱 진입점(헤더: 버전·서버 경과 시간·상태 배지)
  status_panel.py    서버 상태 대시보드 탭: 헤더·KPI·요약 스트립·슬롯/하드웨어/요청 카드 (믹스인)
  status_cards.py    대시보드 KPI 카드 빌더
  dashboard_widgets.py 대시보드 섹션 카드·사용률 게이지·슬롯 타일·하드웨어 보드·요청 요약 위젯
  sparkline.py       미니 선그래프(스파크라인) 위젯과 시계열 버퍼
  log_panel.py       로그 패널: 필터·파일 기록 (믹스인, 상태 탭 하단)
  pricing_dialog.py  가격/누계 대화상자 (믹스인)
  bench_panel.py     벤치마크 탭 UI (믹스인)
  bench.py           벤치마크 로직: 명령 구성/출력 파싱/이력 보관 (Qt 무의존)
  bench_worker.py    벤치마크 실행 워커(QThread)
  fields.py          설정 필드 정의(FIELDS)
  formatters.py      숫자·로그 표시 포맷터
  window_state.py    창 크기/위치, 표 열 너비 저장
  ui_styles.py       Qt 스타일시트(Stitch Light)
  ui_widgets.py      작은 위젯 도우미
tests/             config_io / controller / status_panel 단위 테스트
```

## 테스트

프로젝트 루트에서 아래 중 하나로 실행합니다.

```text
python -m pytest tests/ -q
python -m unittest discover -s tests
```

설정 검증은 Basalt 공식 도구로도 확인할 수 있습니다.

```text
C:\basalt\bin\basalt.exe config check C:\basalt\basalt_config.json
```
