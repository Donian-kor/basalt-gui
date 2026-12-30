"""Basalt 설정 도우미 - 설정 필드 정의.

폼 한 행(Field)과 설정 파일의 모든 항목 목록(FIELDS)을 모은다.
Qt에 의존하지 않으며, path는 config_io의 중첩 경로 규칙을 따른다.
FIELDS 순서가 곧 화면 순서다: 같은 분류(기본→메모리→예측→샘플링→추론→런타임)끼리 모아 둔다.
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
KV_POOL_PATH = ("models", 0, "kv-pool")  # 0.8.0 신설: 값 형식이 섞여 있어 뷰에서 변환한다
EXPERT_CACHE_PATH = ("engine", "expert-cache")  # 0.8.0 신설: 비우면 auto, 숫자면 그 개수를 정확히 쓴다
PEER_RESERVE_PATH = ("engine", "peer-reserve-mib")  # 0.9.0 신설: 숫자 또는 카드별 숫자 목록
SEED_PATH = ("models", 0, "seed")  # 비우면 요청 기본(랜덤): 뷰가 빈 값을 항목 삭제로 처리한다
KV_DISK_PATH = ("models", 0, "kv-disk")  # 0.11.0 신설: 비우면 끔(항목 삭제)
LISTEN_FD_PATH = ("server", "listen-fd")  # 0.11.0 신설(Linux 전용): 0이면 끔(항목 삭제)
KV_RESIDENT_PATH = ("models", 0, "kv-resident")  # 0.12.0: 셀 수 또는 host/auto, 비우면 끔
ADAPTER_PATH = ("models", 0, "adapter")  # 0.12.0 신설: 경로 또는 JSON 객체·목록, 비우면 끔


FIELDS: list[Field] = [
    # ---- 모델: 기본 (파일·카드) ----
    Field(MODEL_PATH, "모델 파일", "line",
          ".basalt 팩 경로. Basalt 설치 폴더 기준 상대경로(models/...) 또는 절대경로.\n"
          "models 폴더에서 찾은 팩 중에서 고릅니다. 폴더 밖 파일은 찾아보기 버튼으로 고를 수 있습니다.\n"
          "여러 파일로 나뉜 팩(NAME-01.basalt, NAME-02.basalt...)은 1번 파트만 고를 수 있습니다. 나머지는 자동으로 찾습니다."),
    Field(ADAPTER_PATH, "LoRA/제어 벡터", "line",
          "0.12.0 신설. 모델을 다시 받지 않고 말투·행동을 바꾸는 작은 수정 파일을 붙입니다.\n"
          "LoRA(로라)는 그 수정 파일의 대표적인 종류입니다. 안 쓸 거면 비워 두세요.\n"
          "쓰는 법: 설정 파일 기준 경로(또는 절대경로)를 적거나, 오른쪽 찾아보기 버튼에서 파일 또는 폴더를 고릅니다.\n"
          "여러 개를 합쳐 쓰려면 옆의 목록 버튼으로 추가·삭제·순서·강도(scale)를 관리합니다.\n"
          "예: adapters\\my-lora\\adapter_model.safetensors\n"
          "또는 LoRA 폴더째: adapters\\my-lora (같은 폴더에 adapter_config.json이 있어야 합니다).\n"
          ".gguf 형식 LoRA나 제어 벡터는 파일 경로를 그대로 적습니다.\n"
          "그 모델에 맞는 파일이어야 합니다(Qwen3.8-Flash-Next·Qwen4-35B-A3B·Muse Glimmer 1.5·Mistral 5 Nano·DeepSeek 4.1). "
          "다른 모델용 파일이면 서버가 시작되지 않으니 칸을 비우고 다시 시작하세요.\n"
          "제어 벡터나 강도 조절은 JSON으로 적습니다: "
          "{\"file\": \"adapters/vector.gguf\", \"mode\": \"project\", \"layers\": [12, 29], \"scale\": 0.8}\n"
          "  - mode: add(더하기) 또는 project(빼기), layers: [처음, 끝] 레이어(생략하면 전체)\n"
          "  - scale: 강도(기본 1, 0은 안 됨), decode-only: true/false(제어 벡터에서 답변 만들 때만 적용)\n"
          "목록 버튼은 이 모델에 붙는 어댑터를 여러 개 합쳐 쓸 때 씁니다.\n"
          "여러 어댑터를 별도 모델 이름으로 쓰려면 설정 파일 models에 base 항목을 직접 추가하세요"
          "(이 도구는 첫 모델 항목만 편집).\n"
          "저장 후 서버를 다시 시작해야 적용됩니다. 어댑터를 쓰면 VRAM을 조금 더 쓰고 답이 조금 느려질 수 있습니다.\n"
          "어댑터 항목이 있으면 요청마다 model 이름이 필수입니다(없거나 모르면 404).", None),
    Field(("models", 0, "gpu"), "GPU", "line",
          "0 = 첫 번째 그래픽카드. 여러 장이면 '0,1'처럼 쉼표로 연결합니다.", "0"),
    Field(("models", 0, "gpu-mode"), "GPU 모드", "combo",
          "카드 여러 장을 함께 쓸 때의 방식입니다. gpu에 두 장 이상을 적으면 필수입니다.\n"
          "peer = 메인 카드 + 보조 카드(전문가·프롬프트 분담), split = 레이어를 나눠 배치, pool = 카드마다 별도 엔진(서버 전용).\n"
          "tensor = 두 카드가 모든 레이어를 나눠 계산(0.11.0 신규). Qwen4-35B-A3B·Mistral 5 Nano만 지원하며 "
          "RTX 50(sm_120) 두 장이 필요합니다(Mistral 5 Nano는 한 슬롯·vision off 조건).\n"
          "모델에 따라 못 쓰는 모드가 있습니다(예: Mistral 5 Nano는 split 거부). 비워 두면(한 장일 때) 쓰지 않습니다.",
          None, ("peer", "split", "tensor", "pool")),
    Field(("models", 0, "gpu-share"), "GPU 비율", "line",
          "카드별 상대 비율입니다(gpu 순서대로 양수, 예: '1,1' 또는 '2,1').\n"
          "비워 두면 엔진이 여유 VRAM에 맞춰 나눕니다.", None),
    # ---- 모델: 메모리·컨텍스트 ----
    Field(("models", 0, "kv"), "대화 기억 저장", "combo",
          "KV(대화 기억)를 어떻게 저장할지.\n"
          "int8 = 8bit. Qwen4에서 공식 권장이며 메모리와 속도 균형이 좋습니다.\n"
          "fp16 = 최고 품질이지만 메모리가 큽니다.\n"
          "nvfp4·k8v4·k8v5 = 4bit 계열로 메모리는 적지만 조건에 따라 속도가 달라질 수 있습니다.\n"
          "4bit 계열은 --kv-resident 옵션과 병행할 수 없는 조합이 있습니다.\n"
          "0.8.0부터 q4_0은 Qwen4·Flash-Next에서 제거됐으므로 nvfp4를 쓰세요.",
          "nvfp4", ("fp16", "int8", "nvfp4", "k8v4", "k8v5")),
    Field(("models", 0, "max-context"), "대화 기억 길이", "int",
          "한 대화가 기억할 수 있는 최대 토큰 수. 모델이 지원하는 최대값 이하로 설정합니다.\n"
          "키울수록 KV 메모리가 늘고 전문가 캐시가 줄어 느려질 수 있습니다.\n"
          "프롬프트가 이 한도를 넘으면 요청이 거부될 수 있습니다.",
          122880, lo=1024, hi=1048576, step=1024),
    Field(("models", 0, "max-running"), "동시 처리 수", "int",
          "동시에 처리할 요청 수. 1이면 한 요청에 카드 전체를 쓰고 나머지는 순서를 기다립니다.\n"
          "2 이상이면 슬롯마다 상태와 배치 공간을 나눠 시작 메모리가 늘어납니다.",
          1, lo=1, hi=64),
    Field(("models", 0, "kv-pool"), "KV 풀", "line",
          "0.8.0부터 새로 생긴 항목. 비워 두면 기본값(on)처럼 동작합니다.\n"
          "on = 대화 길이에 따라 KV 풀을 늘렸다 줄입니다.\n"
          "full = 슬롯마다 컨텍스트 전체를 시작부터 확보합니다(시작이 무겁고 전문가 캐시가 줄 수 있습니다).\n"
          "숫자(300000)나 32k·1M 같은 토큰 수는 그만큼을 시작부터 확보합니다. 너무 크게 잡으면 시작이 거부될 수 있습니다.", None),
    Field(KV_RESIDENT_PATH, "KV 상주", "line",
          "KV 스트리밍: 각 QSA 레이어의 첫 N셀만 VRAM에 두고 나머지는 페이지 고정 RAM에서 읽습니다"
          "(최소 20480, 검증 창 10 이상이면 행당 2,056셀이 더 필요).\n"
          "0.12.0부터 host(Mistral 5 Nano·Muse Glimmer 1.5)와 auto(Muse Glimmer 1.5)도 쓸 수 있습니다.\n"
          "host = 호스트 NUMA VMM에 KV를 두어 VRAM을 전문가 공간으로 비웁니다. auto = 들어가는 만큼 VRAM, 넘치면 host.\n"
          "0 또는 빈 값(기본) = 전부 VRAM. KV 디스크(kv-disk)를 쓰려면 20480 이상 숫자로 직접 지정해야 합니다.\n"
          "숫자 N은 Qwen3.8-Flash-Next·Qwen4-35B-A3B·Qwen3.8-27B 전용이고, Mistral 5 Nano는 host만, Muse Glimmer 1.5는 host/auto만 받습니다.",
          None),
    Field(KV_DISK_PATH, "KV 디스크", "line",
          "0.11.0 신설. 스트리밍 KV를 이 폴더의 파일에 저장해 페이지 고정 RAM을 아낍니다"
          "(128K 컨텍스트에서 1.29GiB → 약 94MiB).\n"
          "0.12.0부터 kv=int8(코드+스케일)과 kv=fp16(원본 FP16 블록)을 지원합니다.\n"
          "조건: kv=int8 또는 fp16 + kv-resident를 20480 이상 숫자로 직접 지정 + 대화 1개. 비우면 끔.\n"
          "디스크에서 블록을 읽으므로 컨텍스트가 kv-resident 안에 다 들 때 손실이 가장 작습니다. Qwen3.8-Flash-Next·Qwen4-35B-A3B 전용.", None),
    # ---- 모델: 예측·이미지 ----
    Field(("models", 0, "drafter"), "빠른 예측 방식", "combo",
          "다음 토큰을 미리 예측하는 장치.\n"
          "mtp = 모델에 들어 있는 원본 예측 레이어입니다.\n"
          "dflash2 = 별도 블록 예측기입니다. 한 장에서는 기본값인 경우가 많습니다.\n"
          "dmtp = 첫 토큰은 MTP가, 나머지는 DFlash 2 블록이 예측합니다.\n"
          "0.9.0부터 레이어 분리(split)에서는 DFlash 2가 기본입니다(mtp를 쓰려면 drafter를 mtp로).\n"
          "어느 쪽이 빠른지 모델 팩 구성과 카드 수에 따라 다릅니다.",
          "mtp", ("mtp", "dflash2", "dmtp")),
    Field(("models", 0, "spec"), "예측 토큰 수", "int",
          "한 번에 검증할 예측 토큰 수.\n"
          "0 또는 1이면 예측을 끄고 드래프터를 로드하지 않습니다(메모리 절약, 느려질 수 있음).\n"
          "2 이상이면 예측+검증을 켭니다. 모델별 기본값이 다릅니다(예: Mistral 5 Nano MTP 기본 4, MTP 드래프터 기본 8).\n"
          "0.11.0부터 Qwen4-35B-A3B는 한 카드·슬롯 1에서 반복 시리즈를 최대 32행까지 검증하고(--spec 32), "
          "Muse Glimmer 1.5는 시리즈 64행까지입니다. 시작 로그에는 spec= 대신 verify-window=로 표시됩니다(0.9.0).",
          8, lo=0, hi=64),
    Field(("models", 0, "suffix-draft"), "반복 구절 재사용", "int",
          "프롬프트 룩업(prompt lookup): 문맥 끝에서 N+ 토큰이 이전에 같은 순서로 반복되면 "
          "그 뒤에 이어질 토큰으로 검증 창을 채워 초안을 만듭니다.\n"
          "0 = 끔(MTP 드래프터만 사용). 기본값 3.\n"
          "값이 클수록 더 긴 반복 구절만 재사용하므로, 코드처럼 같은 구절이 자주 반복되는 작업에서 "
          "수락률과 디코드 속도가 올라갈 수 있습니다.\n"
          "인덱스가 호스트 RAM을 씁니다: 262,144토큰 슬롯당 약 64MiB.\n"
          "Qwen4 계열·DeepSeek·Qwen3.8-27B 등 여러 모델에서 지원됩니다(0.12.0부터 Mistral 5 Nano·Muse Glimmer 1.5·GLM은 미지원).",
          3, lo=0, hi=32768),
    Field(("models", 0, "fit-max-tokens"), "컨텍스트 넘침 방지", "check",
          "프롬프트+생성이 컨텍스트를 넘지 않도록 max_tokens를 맞춥니다.\n"
          "꺼두면 한도 초과 요청이 오류가 날 수 있습니다.", True),
    Field(("models", 0, "vision"), "이미지 입력", "combo",
          "off = 이미지 입력 끔. 이미지가 들어간 요청은 오류가 납니다.\n"
          "dynamic = 엔진 내부 GPU 인코딩, cpu = 별도 프로세스(느림), 숫자 = 해당 GPU 사이드카.\n"
          "이미지를 쓸 일이 있으면 off가 아닌 값을 고르세요.\n"
          "Mistral 5 Nano는 dynamic만 허용합니다(cpu·GPU 번호는 거부, 이미지 요청에 vision이 없으면 400).",
          "off", ("off", "dynamic", "cpu", "0", "1")),
    # ---- 모델: 샘플링 (요청이 지정하지 않았을 때의 기본값) ----
    Field(("models", 0, "temperature"), "창의성(온도)", "float",
          "샘플링 온도. 0이면 greedy라 항상 같은 답을 내는 쪽에 가깝고, 높을수록 무작위성이 커집니다.\n"
          "설정에 없으면 모델 파일의 기본값을 씁니다.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "top-p"), "top-p", "float",
          "누적 확률이 이 비율이 될 때까지의 후보만 샘플링합니다(0~1).\n"
          "요청이 이 값을 지정하지 않았을 때의 기본값입니다.", None, lo=0, hi=1, step=0.01),
    Field(("models", 0, "top-k"), "top-k", "int",
          "확률이 높은 상위 k개 후보만 남기고 샘플링합니다(0 = 끄기).\n"
          "요청이 지정하지 않았을 때의 기본값입니다.", None, lo=0, hi=1024),
    Field(("models", 0, "min-p"), "min-p", "float",
          "가장 높은 후보 확률에 이 비율을 곱한 값보다 낮은 후보를 버립니다(0~1).\n"
          "top-p 대신 자주 쓰는 대안입니다.", None, lo=0, hi=1, step=0.01),
    Field(("models", 0, "presence-penalty"), "반복 패널티", "float",
          "이미 나온 토큰에 가하는 고정 패널티입니다. 0이면 끄기입니다.\n"
          "너무 크면 필요한 반복까지 억제해 문장이 부자연스러워질 수 있습니다.\n"
          "frequency-penalty(나온 횟수 비례), repetition-penalty(곱셈)와는 별개입니다.",
          None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "frequency-penalty"), "빈도 패널티", "float",
          "나온 횟수에 비례해 반복 토큰을 억제합니다(0 = 끄기).\n"
          "presence-penalty(한 번이라도 나오면 고정)와는 방식이 다릅니다.", None, lo=-2, hi=2, step=0.05),
    Field(("models", 0, "repetition-penalty"), "재반복 패널티", "float",
          "이미 나온 토큰을 곱셈 방식으로 억제합니다. 1.0이면 끄기입니다.\n"
          "0보다 커야 합니다. 너무 크면 코드·표처럼 정상적인 반복까지 깨질 수 있습니다.\n"
          "presence-penalty와 별개입니다.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "penalty-last-n"), "패널티 적용 범위", "int",
          "패널티가 되돌아볼 최근 토큰 수입니다(0~4096, 기본 64).", None, lo=0, hi=4096),
    Field(SEED_PATH, "시드", "line",
          "난수 시드. 같은 시드·같은 요청이면 같은 답이 나옵니다.\n"
          "비우면 요청 기본값(랜덤)을 씁니다. 0은 '0번 시드'라는 고정 값이며 랜덤이 아닙니다.\n"
          "저장할 때 비어 있으면 설정 파일에서 seed 항목을 지웁니다.", None),
    # ---- 모델: 추론(생각) ----
    Field(("models", 0, "reasoning-budget-tokens"), "생각 토큰 한도", "int",
          "답변 전 생각(추론) 토큰 상한. 0 = 고정 제한 없음.\n"
          "제한이 없으면 answer-room(auto, 기본값)이 답변 공간을 자동 확보하며 thinking을 동적으로 제한합니다.\n"
          "요청이 개별 예산을 지정하면 그쪽이 우선합니다.",
          0, lo=0, hi=1048576, step=256),
    Field(("models", 0, "reasoning-effort"), "생각 강도", "line",
          "요청이 추론 강도를 지정하지 않았을 때의 기본값입니다(모델별 값: low/medium/high/xhigh 등).\n"
          "0.10.0부터 Qwen4는 /v1/models에서 xhigh가 최상위로 표시됩니다(max 요청도 계속 허용).\n"
          "비우면 모델 기본값을 씁니다.", None),
    Field(("models", 0, "answer-room"), "답변 공간", "line",
          "생각을 닫고 답변을 쓸 몫으로 남기는 출력 토큰입니다. auto = 자동, 숫자 = 고정(0 = 없음).\n"
          "auto(기본값)는 thinking을 동적으로 제한해 답변 공간을 확보합니다.", "auto"),
    Field(("models", 0, "thinking-max-codeblocks"), "생각 코드블록 수", "int",
          "답변 전 생각(추론) 구간에서 완성된 코드블록(```) 개수 상한.\n"
          "이 개수에 도달하면 생각을 닫고 답변으로 넘어갑니다. 0 = 끄기.\n"
          "코드 초안을 반복해 쓰는 무한 루프를 막는 안전장치입니다. 공식 예시는 6~8개입니다.",
          None, lo=0, hi=1048576),
    Field(("models", 0, "thinking-loop-tokens"), "생각 반복 한도", "int",
          "생각 중 같은 토큰이 이 횟수만큼 연속 나오면 생성을 끝냅니다. 0 = 끄기.", None, lo=0, hi=1024),
    # ---- 모델: 런타임(유휴·이미지 캐시·문법) ----
    Field(("models", 0, "idle-unload"), "유휴 시 내리기(초)", "int",
          "이 시간(초) 동안 요청이 없으면 모델을 내려 VRAM을 다른 프로그램에 돌려줍니다.\n"
          "0 = 끄기. 다음 요청은 다시 로드해야 합니다.", None, lo=0, hi=86400, step=60),
    Field(("models", 0, "idle-sleep"), "유휴 절전(초)", "int",
          "이 시간(초) 동안 요청이 없으면 VRAM을 비우고 RAM은 유지합니다(잠들기).\n"
          "다음 요청은 몇 초 안에 깨어납니다. Linux 전용. 0 = 끄기.", None, lo=0, hi=86400, step=60),
    Field(("models", 0, "media-cache"), "이미지 캐시", "check",
          "vision=dynamic일 때, 전에 본 이미지를 다시 인코딩하지 않고 보관된 임베딩으로 보냅니다.", False),
    Field(("models", 0, "vision-cache-mib"), "미디어 캐시(MiB)", "int",
          "0.11.0 신설. 인코딩한 이미지·비디오 임베딩을 서버가 RAM에 보관하는 MiB(비전 인코더별, 엔진 기본 1024).\n"
          "0 = 사용 후 바로 폐기. 긴 영상을 다시 쓰려면 임베딩 합계보다 크게 잡습니다.\n"
          "media-cache(이미지 캐시)가 켜지면 검증된 바이트도 이 RAM에 더해집니다. "
          "GUI에서 0으로 보여도 항목이 없으면 기본 1024가 적용됩니다.", None, lo=0, hi=1048576, step=256),
    Field(("models", 0, "grammar"), "문법 강제", "check",
          "도구 호출·JSON 형식을 엔진 안에서 스키마에 맞게 강제합니다.\n"
          "끄면 지원하지 않는 JSON 형식 요청은 400으로 거부됩니다.", False),
    Field(("models", 0, "terse"), "간결 블록(terse)", "check",
          "0.12.0 신설. 요청이 chat_template_kwargs.terse를 지정하지 않았을 때 "
          "프롬프트에 Qwen Sharp terse 블록을 자동으로 덧붙입니다.\n"
          "요청이 직접 terse 값을 주면 그쪽이 우선합니다. Qwen4 전용, 기본 꺼짐.", False),
    # ---- 엔진: 메모리 ----
    Field(("engine", "vram-reserve-mib"), "VRAM 예비(MiB)", "int",
          "그래프·임시 버퍼·헤드용으로 메인 카드에 남겨둘 VRAM입니다.\n"
          "Windows에서는 256MiB 미만으로 설정하면 엔진이 256MiB로 올립니다.\n"
          "너무 크게 잡으면 전문가 캐시에 쓸 공간이 줄어듭니다.",
          1024, lo=0, hi=4096, step=256),
    Field(("engine", "ram-reserve-mib"), "RAM 여유(MiB)", "int",
          "시스템 전체가 쓸 수 있도록 남겨둘 여유 RAM입니다(공식 기본값 2048).\n"
          "여유 RAM이 이보다 낮아지면 요청이 최대 30초 대기하고, 심각하면 실패합니다.\n"
          "0이면 이 가드를 끕니다.",
          4096, lo=0, hi=32768, step=256),
    Field(("engine", "resident-budget-gib"), "RAM 예산(GiB)", "int",
          "RAM에 고정해 둘 전문가(GPU 캐시에 못 담은 전문가)의 상한입니다. 뜨거운 전문가부터 채웁니다.\n"
          "엔진 자동값은 이 키를 설정 파일에 넣지 않을 때 쓰입니다.\n"
          "너무 크게 잡으면 RAM 부족으로 시작이 거절되거나 경고가 날 수 있습니다.",
          9, lo=0, hi=64),
    Field(EXPERT_CACHE_PATH, "전문가 캐시", "line",
          "VRAM에 상주시킬 전문가 블록 수. 비워 두면 auto(가중치·세션·예비를 뺀 남는 VRAM에 들어가는 만큼)입니다.\n"
          "숫자를 넣으면 그 개수를 정확히 씁니다(부족하면 시작이 거부됩니다 — 이 모델은 토큰 1개 처리에 320개 필요).\n"
          "VRAM을 아끼려면 320(가장 느림)~640처럼 작게 잡으세요. 줄인 만큼 남는 VRAM은 KV(컨텍스트)에 돌아갑니다.\n"
          "대신 전문가를 RAM·SSD에서 매 토큰 읽으므로 디코딩이 느려집니다.", None),
    Field(("engine", "checkpoint-pool-mib"), "체크포인트(MiB)", "int",
          "모든 슬롯의 체크포인트가 공유하는 고정 RAM 풀입니다(공식 기본값 4096MiB).\n"
          "풀을 넘기면 오래된 체크포인트부터 사라집니다.\n"
          "너무 작게 잡으면 시작이 멈출 수 있습니다.",
          2048, lo=128, hi=16384, step=256),
    Field(PEER_RESERVE_PATH, "보조 GPU 예비", "line",
          "0.9.0부터: 각 peer 카드가 전문가·프롬프트 버퍼 뒤에 남겨 둘 VRAM입니다.\n"
          "숫자 하나면 모든 peer에 같은 값, '1024, 2048'처럼 쉼표로 쓰면 gpu 순서대로 카드별 값입니다.\n"
          "화면을 띄우는 카드를 peer로 쓸 때 더 크게 잡습니다. 비우면 기본값입니다.", None),
    Field(("engine", "mmap-experts"), "전문가 mmap", "check",
          "0.12.0부터 Mistral 5 Nano도 지원합니다(Qwen3.8-Flash-Next·Qwen4-35B-A3B 포함).\n"
          "RAM 복사본 대신 파일 매핑으로 전문가를 읽습니다(Mistral 5 Nano는 VRAM 상주분은 고정하고 "
          "카드 밖 전문가를 mmap으로 받침).\n"
          "재시작 후 첫 라운드는 페이지를 불러오느라 느리므로 벤치마크에서 빼세요.", False),
    # ---- 엔진: 프로필 ----
    Field(PROFILE_PATH, "프로필 파일", "line",
          "학습된 전문가 배치(어떤 전문가를 VRAM에 올릴지)를 저장할 경로입니다.\n"
          "다음 시작 때 이 배치를 참고해 더 빨리 올릴 수 있습니다.\n"
          "0.12.0부터 DeepSeek 4.1도 지원하며, DeepSeek에서는 명시적 expert-profile이 저장 파일보다 우선합니다.\n"
          "data/profiles 폴더의 .prof 파일 중에서 고릅니다. 폴더 밖 파일은 찾아보기로 고를 수 있습니다.", None),
    Field(("engine", "expert-profile-save-every"), "프로필 저장(분)", "int",
          "0.9.0부터: 학습된 전문가 배치를 요청 사이에 이 간격(분)으로 저장합니다(공식 기본값 10분).\n"
          "저장은 마지막 요청이 끝난 뒤에 합니다. 0이면 종료할 때만 저장합니다.",
          10, lo=0, hi=1440),
    # ---- 엔진: 연산·I/O ----
    Field(("engine", "prefill-cpu-share"), "프롬프트 CPU 비율", "float",
          "프롬프트를 읽는 동안 CPU가 전문가를 계산하게 하는 비율입니다(0~1, 공식 기본값 0.6).\n"
          "지원 모델에서만 쓰입니다.", 0.50, lo=0, hi=1, step=0.05),
    Field(("engine", "pool-workers"), "CPU 작업 수", "int",
          "CPU에서 전문가를 계산할 워커 수입니다.\n"
          "너무 많으면 메모리 대역폭을 나눠 써서 오히려 느려질 수 있습니다.\n"
          "0.12.0부터 엔진 자동값은 하이브리드 CPU에서 P-코어·E-코어, SMT CPU에서 물리 코어·논리 코어를 "
          "첫 디코드 구간에서 비교해 더 빠른 수를 씁니다.\n"
          "엔진 자동값은 이 키를 설정 파일에 넣지 않을 때 쓰입니다.",
          4, lo=1, hi=16),
    Field(("engine", "pool-affinity"), "CPU 코어 선택", "combo",
          "0.12.0부터 명시적으로 고를 수 있는 자동 풀 크기 기준입니다(기본 auto).\n"
          "auto = P-코어와 E-코어 모두(고정 안 함), p-cores = 성능 코어만 사용하도록 제한, "
          "all = 물리 코어 전체.\n"
          "코어 수 계산에서 호스트용 1코어는 뺍니다. 비우면 auto입니다.",
          "auto", ("auto", "p-cores", "all")),
    Field(("engine", "ple-io"), "n-gram 읽기", "combo",
          "n-gram 테이블 읽기 방식입니다.\n"
          "direct = SSD에서 직접 읽습니다(기본). ram = 시작 때 RAM에 올려 둡니다.\n"
          "회전식 디스크에서는 ram을 권장합니다.",
          "direct", ("direct", "ram")),
    Field(("engine", "stall-seconds"), "무응답 제한(초)", "int",
          "엔진이 이 시간 동안 토큰·프롬프트 청크·검증 윈도우 반응이 없으면 멈춘 것으로 보고 종료합니다(기본 60초).\n"
          "SSD에서 전문가를 읽는 긴 프롬프트는 더 길게 잡을 수 있습니다.",
          300, lo=30, hi=3600),
    # ---- 엔진: 대화·다중 카드 ----
    Field(("engine", "conversation-idle-seconds"), "대화 유지(초)", "int",
          "0.9.0부터: 이 시간(초) 동안 새 턴이 없는 대화를 VRAM에서 내립니다(기본 0 = 내리지 않음).\n"
          "RAM이나 디스크 캐시가 받아 주면 그쪽으로 옮기고, 아니면 버립니다. KV와 전문가 캐시 공간이 돌아옵니다.\n"
          "버려진 대화가 메모리를 붙잡는 것을 막고, 다음 요청은 다시 프롬프트를 읽습니다.",
          0, lo=0, hi=86400, step=60),
    Field(("engine", "conversation-cache-page-lock"), "대화 페이지 고정", "combo",
          "0.11.0 신설. RAM에 주차한 대화의 페이지를 고정할지입니다(기본 on).\n"
          "off = 페이지 고정을 끕니다. 대화 캐시는 계속 동작하지만 OS가 페이지를 스왑으로 내보낼 수 있습니다. "
          "Windows에서 페이지 고정이 느린 PC에 권합니다.", None, ("on", "off")),
    Field(("engine", "conversation-cache-park-mode"), "디스크 저장 방식", "combo",
          "0.11.0 신설. 대화를 디스크 계층(conversation-cache-disk-mib, 이 도구에는 항목 없음)으로 옮길 때의 방식.\n"
          "auto(기본) = RAM 계층이 이미지를 못 담거나 받아들이지 못할 때 세션에서 바로 기록하고, 그 외엔 전체를 RAM에 올린 뒤 기록.\n"
          "stream = 가능한 곳마다 세션에서 스트리밍으로 기록. image = 기존 방식(항상 전체를 RAM에 먼저 올림).",
          None, ("auto", "stream", "image")),
    Field(("engine", "late-edit-checkpoint"), "수정용 체크포인트", "check",
          "0.12.0 신설. 긴 글을 읽은 뒤 끝부분을 고칠 때를 위해 한 단계 이전 경계를 저장합니다.\n"
          "조건: 슬롯 1개 + 여유 체크포인트 1개 + RAM/디스크 대화 계층 사용 안 함.\n"
          "Mistral 5 Nano는 prompt-cache-root 1~256의 완료된 프롬프트 패스, "
          "Muse Glimmer 1.5는 한 카드에서 kv-resident=host·prompt-cache-every 꺼짐일 때 마지막 완료 청크를 씁니다.", False),
    Field(("engine", "no-prompt-split"), "프롬프트 분할", "check",
          "0.9.0부터: peer(보조 카드) 모드에서 보조 카드가 프롬프트 레이어를 맡지 않게 합니다.\n"
          "긴 프롬프트를 메인 카드만 읽는 대신, 보조 카드는 전문가 행 계산은 계속합니다.\n"
          "peer를 쓰지 않으면 영향이 없습니다.", False),
    Field(("engine", "draft-vocab"), "예측기 어휘", "line",
          "0.9.0부터: 드래프터 머리가 점수를 매길 토큰 목록입니다.\n"
          "none = 전체 어휘. Inkling 2 Mini·Mistral 5 Nano는 id 텍스트 목록을, Qwen4-35B-A3B는 int32 id 목록(변환기 --draft-vocab 형식)을 받습니다.\n"
          "팩에 맞는 어휘가 아니면 시작이 거부될 수 있습니다. 비우면 기본값입니다.", None),
    # ---- 서버: 연결 ----
    Field(("server", "host"), "서버 주소", "line",
          "127.0.0.1 = 이 컴퓨터에서만 접속합니다.\n"
          "0.0.0.0은 네트워크 전체에 열리므로 API 키 없이 쓰지 마세요.", "127.0.0.1"),
    Field(("server", "port"), "포트", "int", "서버 포트. 8080이 기본.", 8080, lo=1, hi=65535),
    Field(("server", "open"), "브라우저 열기", "check",
          "서버 시작 시 상태 페이지를 엽니다.", True),
    Field(("server", "log-colors"), "로그 색상", "combo",
          "0.12.0 신설. 서버 콘솔 로그의 ANSI 색상입니다.\n"
          "auto(기본) = 터미널이면 색을 쓰고 TERM=dumb이나 NO_COLOR가 있으면 끔, on = 항상 색, off = 끔.\n"
          "환경 변수 BASALT_LOG_COLORS보다 이 값이 우선합니다.",
          "auto", ("auto", "on", "off")),
    Field(("server", "web-host"), "웹 주소", "line",
          "0.8.0부터: 웹 포트를 분리했을 때 쓰는 페이지 전용 주소입니다.\n"
          "웹 포트를 넣지 않으면 이 값은 무시되며, 웹 포트만 넣으면 127.0.0.1로 듣습니다.", None),
    Field(("server", "web-port"), "웹 포트", "int",
          "0.8.0부터: 웹 페이지를 별도 포트로 분리합니다. 0이면 넣지 않은 것으로 봅니다.\n"
          "분리하면 웹 페이지·상태 스트림·모델 제어(언로드 등)만 이 포트로 가고, "
          "API(/v1 등)는 포트 그대로입니다. 포트와는 달라야 합니다.", None, lo=0, hi=65535),
    Field(LISTEN_FD_PATH, "리슨 FD", "int",
          "0.11.0 신설. host/port 대신 이미 열려 있는 소켓 FD 번호로 API를 서비스합니다"
          "(systemd 소켓 활성화가 3을 넘김). Linux 전용이며 Windows에서는 쓰지 마세요.\n"
          "web-port는 여전히 자기 포트를 바인딩합니다. 0(기본) = 끔.", None, lo=0, hi=4096),
    # ---- 서버: 대기열·풀 ----
    Field(("server", "max-loaded-models"), "동시 모델 수", "int",
          "0.8.0부터: 동시에 올려둘 모델 수(기본 1). 0이면 넣지 않은 것으로 봅니다.\n"
          "2 이상은 서로 겹치지 않는 카드를 쓰는 모델이 2개 이상 설정돼 있을 때만 시작됩니다.\n"
          "모델이 하나만 설정돼 있으면 1로 두세요.", 1, lo=0, hi=16),
    Field(("server", "max-queue"), "대기 상한", "int",
          "0.8.0부터: 모델 차례를 기다리는 요청의 상한. 0 = 제한 없음(기본).\n"
          "상한을 넘긴 요청은 바로 429로 거부됩니다.", 0, lo=0, hi=100000),
    Field(("server", "queue-timeout"), "대기 시간(초)", "float",
          "0.8.0부터: 요청이 모델 차례를 기다릴 수 있는 최대 시간(초). 0 = 제한 없음(기본).\n"
          "시간을 넘긴 요청은 503으로 거부됩니다.", 0.0, lo=0, hi=86400, step=1, decimals=1),
    Field(("server", "pool-spread"), "풀 부하 분산", "check",
          "0.9.0부터: 세션 ID가 없는 요청을 가장 한가한 복제본으로 보냅니다(같은 프롬프트 접두사가 길면 그쪽 우선).\n"
          "끄면 기본인 캐시 우선입니다. 같은 모델을 여러 장/여러 프로세스로 나눠 쓰는 풀에서 의미가 있습니다.", False),
    # ---- 서버: 기타 ----
    Field(("server", "health-loading"), "로딩 응답", "line",
          "모델을 로드하는 동안 /health가 무엇을 답할지: 200(기본) 또는 503.\n"
          "앞단 프록시가 200을 '준비됨'으로 받아들이면 503을 권장합니다. 비우면 기본값입니다.", None),
    Field(("server", "totals-file"), "누계 파일", "line",
          "재시작해도 요청·토큰 누계를 유지할 파일 경로입니다.\n"
          "none 또는 off = 유지하지 않음. 비우면 엔진 기본값을 씁니다.", None),
]

SECTIONS = [
    ("모델", ("models", 0)),
    ("엔진", ("engine",)),
    ("서버", ("server",)),
]

# 설정 화면 재분류: 설정 파일 구조(모델·엔진·서버) 대신 사용 목적 기준으로 묶는다.
# 각 항목은 (탭 이름, 탭 설명, [(카드 제목, 카드 설명, [필드 경로...]), ...]) 순서다.
SETTINGS_TABS = [
    ("기본", "처음에는 여기만 보면 됩니다. 나머지 항목은 기본값으로 충분합니다.", [
        ("1. 모델 고르기", "사용할 Basalt 모델과 LoRA(말투 수정 파일)를 고릅니다.", [
            MODEL_PATH, ADAPTER_PATH,
        ]),
        ("2. 이 컴퓨터에 맞추기", "그래픽카드와 대화 기억 용량을 정합니다. 잘 모르면 그대로 두세요.", [
            ("models", 0, "gpu"), ("models", 0, "gpu-mode"),
            ("models", 0, "max-context"), ("models", 0, "kv"),
            ("models", 0, "max-running"),
        ]),
        ("3. 답변 속도", "빠른 예측 기능입니다. 기본값으로도 충분합니다.", [
            ("models", 0, "drafter"), ("models", 0, "spec"),
            ("models", 0, "suffix-draft"), ("models", 0, "fit-max-tokens"),
            ("models", 0, "vision"),
        ]),
    ]),
    ("메모리·속도", "느리거나 메모리가 부족할 때 하나씩 바꿔 보세요.", [
        ("VRAM·RAM", "그래픽카드와 램을 얼마나 쓸지 정합니다.", [
            ("models", 0, "gpu-share"),
            ("engine", "vram-reserve-mib"), ("engine", "ram-reserve-mib"),
            ("engine", "resident-budget-gib"), ("engine", "expert-cache"),
            ("engine", "checkpoint-pool-mib"), ("engine", "peer-reserve-mib"),
        ]),
        ("대화 기억 저장(KV)", "대화 내용을 기억하는 공간을 VRAM 밖으로 옮길 때 씁니다.", [
            ("models", 0, "kv-pool"), ("models", 0, "kv-resident"),
            ("models", 0, "kv-disk"),
        ]),
        ("대화 캐시·절전", "한동안 안 쓰는 대화를 정리해 메모리를 돌려줍니다.", [
            ("engine", "conversation-idle-seconds"),
            ("engine", "conversation-cache-page-lock"),
            ("engine", "conversation-cache-park-mode"),
            ("models", 0, "idle-unload"), ("models", 0, "idle-sleep"),
            ("models", 0, "media-cache"), ("models", 0, "vision-cache-mib"),
        ]),
        ("전문가 프로필", "자주 쓰는 전문가 배치를 저장해 다음 시작을 빠르게 합니다.", [
            PROFILE_PATH, ("engine", "expert-profile-save-every"),
        ]),
        ("CPU·입출력", "CPU와 SSD가 전문가 계산을 돕는 방식을 정합니다.", [
            ("engine", "prefill-cpu-share"), ("engine", "pool-workers"),
            ("engine", "pool-affinity"), ("engine", "ple-io"),
            ("engine", "stall-seconds"),
        ]),
        ("고급 엔진", "특수한 경우에만 바꾸는 항목입니다. 설명을 읽고 조심히 바꾸세요.", [
            ("engine", "mmap-experts"), ("engine", "late-edit-checkpoint"),
            ("engine", "no-prompt-split"), ("engine", "draft-vocab"),
        ]),
    ]),
    ("답변 품질", "답변의 말투·창의성·생각하는 양을 조정합니다.", [
        ("말투·다양성", "값이 클수록 답이 다양해지고, 작을수록 일정해집니다.", [
            ("models", 0, "temperature"), ("models", 0, "top-p"),
            ("models", 0, "top-k"), ("models", 0, "min-p"),
            ("models", 0, "seed"),
        ]),
        ("반복 억제", "같은 말을 반복할 때 이를 줄이는 정도입니다.", [
            ("models", 0, "presence-penalty"), ("models", 0, "frequency-penalty"),
            ("models", 0, "repetition-penalty"), ("models", 0, "penalty-last-n"),
        ]),
        ("생각(추론)", "답하기 전에 얼마나 오래 생각할지 정합니다.", [
            ("models", 0, "reasoning-budget-tokens"),
            ("models", 0, "reasoning-effort"),
            ("models", 0, "answer-room"),
            ("models", 0, "thinking-max-codeblocks"),
            ("models", 0, "thinking-loop-tokens"),
        ]),
        ("형식·도구", "JSON·도구 호출 형식을 엔진이 얼마나 엄격히 맞추는지 정합니다.", [
            ("models", 0, "grammar"), ("models", 0, "terse"),
        ]),
    ]),
    ("서버·고급", "서버 접속 정보와 거의 바꾸지 않는 항목입니다.", [
        ("서버 연결", "이 컴퓨터에서 접속할 주소와 포트입니다. 기본값이면 그대로 두세요.", [
            ("server", "host"), ("server", "port"),
            ("server", "open"), ("server", "web-host"),
            ("server", "web-port"), ("server", "log-colors"),
        ]),
        ("대기열·상태", "요청이 많을 때 줄 세우는 방법을 정합니다.", [
            ("server", "max-loaded-models"), ("server", "max-queue"),
            ("server", "queue-timeout"), ("server", "health-loading"),
            ("server", "pool-spread"),
        ]),
        ("기타", "특수한 서버 환경에서만 쓰는 항목입니다.", [
            LISTEN_FD_PATH, ("server", "totals-file"),
        ]),
    ]),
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
