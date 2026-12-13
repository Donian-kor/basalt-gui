"""Basalt 설정 도우미 - 설정 필드 정의.

폼 한 행(Field)과 설정 파일의 모든 항목 목록(FIELDS)을 모은다.
Qt에 의존하지 않으며, path는 config_io의 중첩 경로 규칙을 따른다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Field:
    """폼 한 행의 정의."""

    path: tuple                       # 설정 안의 위치, 예: ("models", 0, "kv")
    label: str                        # 한글 라벨
    kind: str                         # line | combo | int | float | check
    help: str = ""                    # 라벨 툴팁 도움말(근거 포함)
    rec: object = None                # 이 기계 추천값(없으면 None)
    opts: tuple = ()                  # combo 선택지
    lo: int = 0
    hi: int = 100
    step: int = 1
    decimals: int = 2


MODEL_PATH = ("models", 0, "model")  # 특수 처리: 찾아보기 버튼 + 발견 팩 드롭다운
PROFILE_PATH = ("engine", "expert-profile-save")  # 특수 처리: 프로필 드롭다운 + 찾아보기


FIELDS: list[Field] = [
    # ---- 모델 (models[0]) ----
    Field(MODEL_PATH, "모델 파일", "line",
          ".basalt 팩 경로. Basalt 설치 폴더 기준 상대경로(models/...) 또는 절대경로.\n"
          "models 폴더에서 찾은 팩 중에서 고릅니다. 폴더 밖 파일은 찾아보기 버튼으로 고를 수 있습니다."),
    Field(("models", 0, "gpu"), "GPU", "line", "0 = 첫 번째 그래픽카드.", "0"),
    Field(("models", 0, "kv"), "KV 저장", "combo",
          "KV(대화 기억)를 어떻게 저장할지.\n"
          "nvfp4 = 4bit, 메모리 최소(이 기기 실측 KV 283MB)\n"
          "int8 = 8bit(문서 권장), fp16 = 최고 품질/2배 메모리\n"
          "4bit 계열은 --kv-resident 옵션과 병행 불가.",
          "nvfp4", ("fp16", "int8", "nvfp4", "q4_0", "k8v4", "k8v5")),
    Field(("models", 0, "max-context"), "컨텍스트 상한", "int",
          "한 대화가 기억할 수 있는 최대 토큰 수.\n"
          "올리면 MTP 행+KV가 늘어 전문가 캐시가 줄어듭니다\n"
          "(245760 실험: 캐시 -160슬롯, 짧은 응답 속도 -20~25%).\n"
          "거의 만차인 프롬프트는 400 에러가 날 수 있습니다.\n"
          "이 기기 세션이 80k까지 측정되어 122880 권장.",
          122880, lo=1024, hi=1048576, step=1024),
    Field(("models", 0, "max-running"), "동시 슬롯", "int",
          "동시에 처리할 요청 수. 1 = 카드 전체를 한 요청에 몰아줌(이 기기 최적).\n"
          "2슬롯 이상은 전문가 캐시를 나눠 써서 느려집니다.",
          1, lo=1, hi=64),
    Field(("models", 0, "drafter"), "예측 드래프터", "combo",
          "다음 토큰을 미리 예측하는 장치.\n"
          "mtp = 모델 원본 예측 레이어. 장기 생성 +25%(실측), VRAM 472MB.\n"
          "dflash2 = 별도 소형 예측기. VRAM 273MB로 가볍지만 pinned RAM 243MB,\n"
          "속도는 -12~23%(짧은 응답 서는 비슷).",
          "mtp", ("mtp", "dflash2")),
    Field(("models", 0, "spec"), "예측 창 (spec)", "int",
          "한 번에 검증할 예측 토큰 수. 0 또는 1 = 예측 끔(드래프터 미로드, VRAM -445MB).\n"
          "2 이상 = 예측+검증. 이 기기 실측: 끔 51~53 -> 8에서 68~80 tok/s(+26~57%).",
          8, lo=0, hi=16),
    Field(("models", 0, "fit-max-tokens"), "생성분 맞춤", "check",
          "프롬프트+생성이 컨텍스트를 넘지 않도록 맞춥니다. 켜두세요.", True),
    Field(("models", 0, "vision"), "이미지 인코더", "combo",
          "off = 이미지 안 쓸 때(pinned RAM 864MB 절약, 이 기기 실측)\n"
          "dynamic = 엔진 내부 GPU 실행, cpu = 별도 프로세스, 숫자 = 해당 GPU 사이드카.\n"
          "이미지를 보내는 일이 있으면 off로 두면 오류가 납니다.",
          "off", ("off", "dynamic", "cpu", "0", "1")),
    Field(("models", 0, "temperature"), "온도", "float",
          "샘플링 온도. 취향 값(0.65가 무난).", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "presence-penalty"), "반복 패널티", "float",
          "반복 억제 강도. 취향 값.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "repetition-penalty"), "재반복 패널티", "float",
          "이미 나온 토큰의 반복을 억제합니다. 1.0이면 끄기.\n"
          "presence-penalty와 별개입니다. 취향 값.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "penalty-last-n"), "패널티 범위", "int",
          "패널티를 적용할 최근 토큰 수.", None, lo=0, hi=4096),
    Field(("models", 0, "reasoning-budget-tokens"), "추론 예산 (토큰)", "int",
          "답변 전 생각(추론) 토큰 상한. 0 = 고정 제한 없음.\n"
          "제한이 없으면 answer-room(auto, 기본값)이 답변 공간을 자동 확보하며 thinking을 동적으로 제한합니다.\n"
          "요청이 개별 예산을 지정하면 그쪽이 우선합니다.",
          0, lo=0, hi=1048576, step=256),
    Field(("models", 0, "thinking-max-codeblocks"), "생각 코드블록 제한", "int",
          "답변 전 생각(추론) 구간에서 완성된 코드블록(```) 개수 상한.\n"
          "이 개수에 도달하면 생각을 닫고 답변으로 넘어갑니다. 0 = 끄기.\n"
          "코드 초안을 반복해 쓰는 무한 루프를 막는 안전장치입니다. 공식 예시는 6~8개입니다.",
          None, lo=0, hi=1048576),
    # ---- 엔진 (engine) ----
    Field(("engine", "vram-reserve-mib"), "VRAM 예비 (MiB)", "int",
          "Windows(WDDM)가 쓰는 몫을 남겨둡니다. 모델이 더 필요하면 올립니다.\n"
          "1024면 8GB 카드에서 안전.", 1024, lo=0, hi=4096, step=256),
    Field(("engine", "ram-reserve-mib"), "RAM 가드 (MiB)", "int",
          "여유 RAM이 이보다 낮아지면 요청이 최대 30초 대기하고, 심각하면 실패합니다.\n"
          "32GB 기기에서는 4096 권장(이하로 낮추면 프롬프트 읽다 죽을 위험).",
          4096, lo=0, hi=32768, step=256),
    Field(("engine", "resident-budget-gib"), "RAM 예산 (GiB)", "int",
          "RAM에 고정해 둘 전문가(GPU 캐시에 못 담은 전문가) 상한.\n"
          "0.7.2부터 초과 시 안전 최대치로 자동 축소 + 경고(0.7.1은 거부 후 재부팅 루프).\n"
          "이 기기: 9가 완전 적용(예산 10 시대엔 RAM-low 경고 134회 -> 9에서 0회).",
          9, lo=0, hi=64),
    Field(("engine", "checkpoint-pool-mib"), "체크포인트 풀 (MiB)", "int",
          "프롬프트 체크포인트(빠른 재사용)를 담아두는 풀.\n"
          "80k 대화 = 체크포인트 5개 x 63MB.", 2048, lo=128, hi=16384, step=256),
    Field(PROFILE_PATH, "프로필 저장 경로", "line",
          "전문가 배치 프로필을 저장할 경로(빠른 재부팅용).\n"
          "data/profiles 폴더의 .prof 파일 중에서 고릅니다. 폴더 밖 파일은 찾아보기로 고를 수 있습니다.", None),
    Field(("engine", "prefill-cpu-share"), "프리필 CPU 비율", "float",
          "프롬프트를 읽는 동안 CPU가 전문가를 계산하게 하는 비율.\n"
          "0.5가 프로브 기준 균형.", 0.50, lo=0, hi=1, step=0.05),
    Field(("engine", "pool-workers"), "CPU 풀 워커", "int",
          "CPU 전문가 풀 워커 수. Ryzen 5 9600X(6코어/12스레드)에서 4가 균형.",
          4, lo=1, hi=16),
    Field(("engine", "ple-io"), "n-gram 읽기", "combo",
          "n-gram 테이블 읽기 방식. direct = SSD에서 직접(기본), ram = 캐시 경유.",
          "direct", ("direct", "ram")),
    Field(("engine", "stall-seconds"), "응답 제한 (초)", "int",
          "엔진이 이 시간 동안 응답이 없으면 죽은 것으로 봅니다.", 300, lo=30, hi=3600),
    # ---- 서버 (server) ----
    Field(("server", "host"), "서버 주소", "line",
          "127.0.0.1 = 이 컴퓨터에서만 접속(권장).", "127.0.0.1"),
    Field(("server", "port"), "포트", "int", "서버 포트. 8080이 기본.", 8080, lo=1, hi=65535),
    Field(("server", "open"), "시작 시 브라우저", "check",
          "서버 시작 시 상태 페이지를 엽니다.", True),
]

SECTIONS = [
    ("모델", ("models", 0)),
    ("엔진", ("engine",)),
    ("서버", ("server",)),
]


def _field_tooltip(f: Field) -> str:
    """설정 파일의 영문 키를 첫 줄에 둔 항목 툴팁을 만든다."""
    parts: list[str] = []
    for part in f.path:
        if isinstance(part, int) and parts:
            parts[-1] += f"[{part}]"
        else:
            parts.append(str(part))
    key = ".".join(parts)
    return f"{key}\n{f.help}" if f.help else key
