# Basalt 설정 도우미

Basalt LLM 엔진의 설정 파일(`basalt_config.json`)을 GUI로 편집하고,
서버 시작/끄기, 상태·로그 확인, 사용량(가격/누계) 관리, 벤치마크 실행과 결과
확인(이력 저장)을 한곳에서 하는 도구입니다.

## 실행 방법

- `basalt-gui.pyw`를 더블클릭합니다 (콘솔 없는 실행, PySide6 확인 후 재실행).
- 또는 프로젝트 루트에서: `python -m basalt_gui.view`

PySide6가 필요합니다. Basalt 설치 폴더는 `BASALT_ROOT` 환경 변수, 후보 폴더의
`bin\basalt.exe`, PATH 순으로 자동 탐색하며 찾지 못하면 `C:\basalt`를 기본값으로 씁니다.

## 추천값(✓) 버튼 안내

- 이 PC가 추천값을 측정한 기준 사양(Ryzen 5 9600X · RTX 5060 8GB · RAM 32GB)과
  같으면 ✓ 추천 버튼이 측정된 최적값을 적용합니다.
- 다른 사양의 PC에서는 측정값을 적용하지 않고 공식 기본값만 추천합니다.
  메모리 크기처럼 컴퓨터마다 달라지는 항목은 버튼이 비활성화되고, 그 이유를
  툴팁에 표시합니다.

## 폴더 구조

```text
basalt-gui.pyw     런처 (PySide6 확인, 후보 인터프리터 탐색)
basalt_gui/        앱 패키지
  config_io.py       설정 모델: 로드/저장(원자적)/백업/검증/헬스체크 (Qt 무의존)
  controller.py      컨트롤러: QThread 워커, SSE 스트림, 서버 시작/끄기, 벤치마크 실행
  view.py            메인 창과 앱 진입점
  status_panel.py    서버 상태 대시보드 탭: 지표/GPU/슬롯 카드 + 그래프 (믹스인)
  status_cards.py    대시보드 카드 빌더(지표·GPU·슬롯 카드)
  sparkline.py       미니 선그래프(스파크라인) 위젯과 시계열 버퍼
  log_panel.py       로그 패널: 필터·파일 기록·티커 (믹스인, 상태 탭 하단)
  pricing_dialog.py  가격/누계 대화상자 (믹스인)
  bench_panel.py     벤치마크 탭 UI (믹스인)
  bench.py           벤치마크 로직: 명령 구성/출력 파싱/이력 보관 (Qt 무의존)
  bench_worker.py    벤치마크 실행 워커(QThread)
  fields.py          설정 필드 정의(FIELDS)
  formatters.py      숫자·로그 표시 포맷터
  window_state.py    창 크기/위치, 표 열 너비 저장
  ui_styles.py       Qt 스타일시트
  ui_widgets.py      작은 위젯 도우미
tests/             config_io / controller 단위 테스트
```

## 테스트

프로젝트 루트에서 아래 중 하나로 실행합니다.

```text
python -m pytest tests/ -q
python -m unittest discover -s tests
```
