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
          "답변을 만드는 AI 본체인 .basalt 모델 팩 파일의 위치입니다.\n"
          "보통은 models 폴더에 넣은 팩 중에서 고르면 됩니다(설치 폴더 기준 상대경로 models/... 또는 전체 경로).\n"
          "models 폴더 밖의 파일은 찾아보기 버튼으로 고를 수 있습니다.\n"
          "여러 파일로 나뉜 팩(NAME-01.basalt, NAME-02.basalt...)은 1번 파일만 고르면 나머지는 자동으로 찾습니다."),
    Field(ADAPTER_PATH, "LoRA/제어 벡터", "line",
          "모델을 다시 받지 않고 말투·행동을 살짝 바꿔 주는 '작은 수정 파일'을 붙이는 칸입니다(0.12.0 신규).\n"
          "LoRA(로라)는 그런 수정 파일의 대표적인 종류이고, 제어 벡터는 특정 성향을 더하거나 빼는 파일입니다. 안 쓸 거면 비워 두세요.\n"
          "쓰는 법: 설정 파일 기준 경로(또는 전체 경로)를 적거나, 오른쪽 찾아보기 버튼으로 파일 또는 폴더를 고릅니다.\n"
          "여러 개를 합쳐 쓰려면 옆의 목록 버튼으로 추가·삭제·순서·세기(scale)를 관리합니다.\n"
          "예: adapters\\my-lora\\adapter_model.safetensors 또는 폴더째 adapters\\my-lora (폴더 안에 adapter_config.json이 있어야 함).\n"
          ".gguf 형식 LoRA나 제어 벡터는 파일 경로를 그대로 적습니다.\n"
          "그 모델에 맞는 파일이어야 합니다(Qwen3.8-Flash-Next·Qwen4-35B-A3B·Muse Glimmer 1.5·Mistral 5 Nano·DeepSeek 4.1). "
          "다른 모델용 파일이면 서버가 시작되지 않으니 칸을 비우고 다시 시작하세요.\n"
          "제어 벡터나 세기 조절은 JSON으로 적습니다: "
          "{\"file\": \"adapters/vector.gguf\", \"mode\": \"project\", \"layers\": [12, 29], \"scale\": 0.8}\n"
          "  - mode: add(더하기) 또는 project(빼기), layers: [처음, 끝] 레이어 번호(생략하면 전체)\n"
          "  - scale: 세기(기본 1, 0은 안 됨), decode-only: true/false(답변을 만들 때만 적용)\n"
          "목록 버튼은 이 모델에 붙는 어댑터를 여러 개 합쳐 쓸 때 씁니다.\n"
          "여러 어댑터를 별도 모델 이름으로 쓰려면 설정 파일 models에 base 항목을 직접 추가하세요"
          "(이 도구는 첫 모델 항목만 편집합니다).\n"
          "저장 후 서버를 다시 시작해야 적용됩니다. 어댑터를 쓰면 그래픽카드 메모리(VRAM)를 조금 더 쓰고 답이 조금 느려질 수 있습니다.\n"
          "어댑터 항목이 있으면 요청마다 model 이름이 꼭 있어야 합니다(없거나 모르면 404 오류).", None),
    Field(("models", 0, "gpu"), "GPU", "line",
          "사용할 그래픽카드 번호입니다. 0 = 첫 번째 카드. 여러 장이면 '0,1'처럼 쉼표로 구분합니다.", "0"),
    Field(("models", 0, "gpu-mode"), "GPU 모드", "combo",
          "그래픽카드 여러 장을 함께 쓸 때 작업을 나누는 방식입니다. GPU 칸에 두 장 이상 적었을 때 필요합니다.\n"
          "peer = 메인 카드 + 보조 카드(보조 카드는 일부 계산과 질문 읽기를 분담), split = 모델의 층을 나눠 배치, "
          "pool = 카드마다 별도 서버 엔진(서버 전용), tensor = 두 카드가 모든 층을 나눠서 계산(0.11.0 신규).\n"
          "tensor는 Qwen4-35B-A3B·Mistral 5 Nano만 지원하고 RTX 50(sm_120) 카드 두 장이 필요합니다"
          "(Mistral 5 Nano는 슬롯 1개·vision off일 때만).\n"
          "모델에 따라 못 쓰는 방식이 있습니다(예: Mistral 5 Nano는 split 불가). 카드 한 장이면 비워 두세요.",
          None, ("peer", "split", "tensor", "pool")),
    Field(("models", 0, "gpu-share"), "GPU 비율", "line",
          "그래픽카드마다 작업을 나눌 비율입니다. GPU 순서대로 양수로 적습니다(예: '1,1' 또는 '2,1').\n"
          "비워 두면 엔진이 남는 그래픽카드 메모리(VRAM)에 맞춰 알아서 나눕니다.", None),
    # ---- 모델: 메모리·컨텍스트 ----
    Field(("models", 0, "kv"), "대화 기억 저장", "combo",
          "대화 기억(KV)을 그래픽카드 메모리(VRAM)에 얼마나 정밀하게 저장할지 고릅니다.\n"
          "대화 기억(KV)이란 모델이 앞선 대화를 기억하려고 쌓아 두는 데이터입니다.\n"
          "int8 = 8비트 정밀도. Qwen4 공식 권장이며 메모리와 속도 균형이 좋습니다.\n"
          "fp16 = 16비트 최고 품질이지만 메모리를 가장 많이 씁니다.\n"
          "nvfp4·k8v4·k8v5 = 4비트 계열로 메모리는 적게 쓰지만 상황에 따라 속도가 달라질 수 있습니다.\n"
          "4비트 계열은 'KV 상주' 옵션과 같이 쓰지 못하는 조합이 있습니다.\n"
          "0.8.0부터 q4_0은 Qwen4·Flash-Next에서 빠졌으므로 nvfp4를 쓰세요.",
          "nvfp4", ("fp16", "int8", "nvfp4", "k8v4", "k8v5")),
    Field(("models", 0, "max-context"), "대화 기억 길이", "int",
          "한 대화에서 기억할 수 있는 최대 토큰 수입니다. 토큰은 모델이 글을 처리하는 글자 조각 단위입니다.\n"
          "키울수록 더 긴 대화를 기억하지만 그래픽카드 메모리(VRAM)를 더 쓰고, 전문가 캐시 공간이 줄어 느려질 수 있습니다.\n"
          "모델이 지원하는 최대값 이하로 정해야 하며, 대화가 이 한도를 넘으면 요청이 거부될 수 있습니다.",
          122880, lo=1024, hi=1048576, step=1024),
    Field(("models", 0, "max-running"), "동시 처리 수", "int",
          "동시에 처리할 수 있는 요청 수입니다.\n"
          "1이면 한 요청이 그래픽카드 전체를 쓰고 나머지는 순서를 기다립니다.\n"
          "2 이상이면 요청 자리(슬롯)마다 대화 기억과 작업 공간을 나눠 쓰므로 시작할 때 메모리를 더 씁니다.",
          1, lo=1, hi=64),
    Field(("models", 0, "kv-pool"), "KV 풀", "line",
          "대화 기억(KV) 공간을 언제 얼마나 확보할지 정합니다. 0.8.0에서 생겼고, 비워 두면 기본값(on)처럼 동작합니다.\n"
          "on = 대화가 길어지는 만큼 기억 공간을 늘렸다 줄입니다.\n"
          "full = 요청 자리(슬롯)마다 최대 길이만큼 처음부터 확보합니다(시작이 느리고 전문가 캐시 공간이 줄 수 있습니다).\n"
          "숫자(300000)나 32k·1M 같은 토큰 수로 적으면 그만큼을 처음부터 확보합니다. "
          "너무 크게 잡으면 시작이 거부될 수 있습니다.", None),
    Field(KV_RESIDENT_PATH, "KV 상주", "line",
          "대화 기억(KV)의 일부만 그래픽카드 메모리(VRAM)에 두고 나머지는 컴퓨터 메모리(RAM)에서 읽게 합니다('KV 스트리밍').\n"
          "숫자 N은 각 레이어의 첫 N칸만 VRAM에 둡니다(최소 20480, 검증 창이 10 이상이면 행당 2,056칸이 더 필요).\n"
          "0.12.0부터 host(Mistral 5 Nano·Muse Glimmer 1.5)와 auto(Muse Glimmer 1.5)도 쓸 수 있습니다.\n"
          "host = 컴퓨터 메모리(NUMA VMM)에 기억을 두어 그래픽카드 메모리(VRAM)를 전문가 공간으로 비웁니다. "
          "auto = 들어가는 만큼 VRAM, 넘치면 host.\n"
          "0 또는 빈 값(기본) = 전부 VRAM. 'KV 디스크'를 쓰려면 20480 이상 숫자를 직접 적어야 합니다.\n"
          "숫자 N은 Qwen3.8-Flash-Next·Qwen4-35B-A3B·Qwen3.8-27B 전용이고, "
          "Mistral 5 Nano는 host만, Muse Glimmer 1.5는 host/auto만 됩니다.",
          None),
    Field(KV_DISK_PATH, "KV 디스크", "line",
          "대화 기억(KV)을 디스크(SSD) 파일에 저장해 컴퓨터 메모리(RAM)를 아낍니다. 0.11.0 신규.\n"
          "128K 컨텍스트 기준 RAM 사용량이 1.29GiB에서 약 94MiB로 줄어듭니다.\n"
          "0.12.0부터 kv=int8(코드+스케일)과 kv=fp16(원본 FP16 블록)을 지원합니다.\n"
          "조건: kv=int8 또는 fp16 + 'KV 상주'를 20480 이상 숫자로 직접 지정 + 대화 1개. 비우면 끔.\n"
          "디스크에서 블록을 읽어 오므로 대화 기억이 'KV 상주' 범위 안에 다 들어갈 때 느려지는 정도가 가장 작습니다. "
          "Qwen3.8-Flash-Next·Qwen4-35B-A3B 전용.", None),
    # ---- 모델: 예측·이미지 ----
    Field(("models", 0, "drafter"), "빠른 예측 방식", "combo",
          "다음에 올 글자를 미리 예측해 답변을 빠르게 만드는 장치(드래프터)를 고릅니다.\n"
          "mtp = 모델 안에 들어 있는 원래 예측 레이어를 씁니다.\n"
          "dflash2 = 따로 붙는 예측 블록을 씁니다. 그래픽카드 한 장에서는 기본값인 경우가 많습니다.\n"
          "dmtp = 첫 글자는 MTP가, 나머지는 DFlash 2 블록이 예측합니다.\n"
          "0.9.0부터 레이어를 나누는 split 방식에서는 DFlash 2가 기본입니다(mtp를 쓰려면 이 칸을 mtp로).\n"
          "어느 쪽이 빠른지는 모델 팩 구성과 그래픽카드 수에 따라 다릅니다.",
          "mtp", ("mtp", "dflash2", "dmtp")),
    Field(("models", 0, "spec"), "예측 토큰 수", "int",
          "한 번에 미리 예측해서 확인할 토큰(글자 조각) 수입니다.\n"
          "0 또는 1 = 예측을 끄고 예측 장치(드래프터)도 올리지 않습니다(메모리 절약, 느려질 수 있음).\n"
          "2 이상 = 예측과 확인을 켭니다. 모델마다 기본값이 다릅니다(예: Mistral 5 Nano MTP 기본 4, MTP 드래프터 기본 8).\n"
          "0.11.0부터 Qwen4-35B-A3B는 카드 1장·슬롯 1개에서 반복 시리즈를 최대 32행까지 확인하고(--spec 32), "
          "Muse Glimmer 1.5는 시리즈 64행까지입니다. 시작 로그에는 spec= 대신 verify-window=로 표시됩니다(0.9.0).",
          8, lo=0, hi=64),
    Field(("models", 0, "suffix-draft"), "반복 구절 재사용", "int",
          "앞에 이미 나온 문구가 다시 나오면 그 뒤에 이어질 내용을 미리 초안으로 만들어 속도를 높입니다('프롬프트 룩업').\n"
          "대화 끝에서 N개 이상의 토큰이 이전과 같은 순서로 반복되면, 그 뒤에 올 토큰으로 미리 확인할 초안을 채웁니다.\n"
          "0 = 끔(예측 장치만 사용). 기본값 3.\n"
          "값이 클수록 더 긴 반복 구절만 재사용하므로, 코드처럼 같은 구절이 자주 반복되는 작업에서 "
          "초안이 맞을 확률과 답변 속도가 올라갈 수 있습니다.\n"
          "찾기 표가 컴퓨터 메모리(RAM)를 씁니다: 262,144토큰 슬롯당 약 64MiB.\n"
          "Qwen4 계열·DeepSeek·Qwen3.8-27B 등 여러 모델에서 지원됩니다"
          "(0.12.0부터 Mistral 5 Nano·Muse Glimmer 1.5·GLM은 지원 안 함).",
          3, lo=0, hi=32768),
    Field(("models", 0, "fit-max-tokens"), "컨텍스트 넘침 방지", "check",
          "질문과 답변을 합친 길이가 대화 기억 한도를 넘지 않도록 답변 길이(max_tokens)를 자동으로 맞춰 줍니다.\n"
          "꺼 두면 한도를 넘는 요청이 오류를 낼 수 있으니 보통은 켜 두세요.", True),
    Field(("models", 0, "vision"), "이미지 입력", "combo",
          "이미지도 함께 보낼 수 있게 할지 정합니다.\n"
          "off = 이미지 입력 끔(이미지가 들어간 요청은 오류가 남).\n"
          "dynamic = 엔진 안에서 그래픽카드로 이미지를 처리, cpu = 별도 프로그램으로 처리(느림), 숫자(0·1) = 그 번호 그래픽카드에서 따로 처리.\n"
          "이미지를 쓸 일이 있으면 off가 아닌 값을 고르세요.\n"
          "Mistral 5 Nano는 dynamic만 됩니다(cpu·GPU 번호 불가, 이미지 요청에 vision 설정이 없으면 400 오류).",
          "off", ("off", "dynamic", "cpu", "0", "1")),
    # ---- 모델: 샘플링 (요청이 지정하지 않았을 때의 기본값) ----
    Field(("models", 0, "temperature"), "창의성(온도)", "float",
          "답변의 창의성(무작위성) 정도입니다. 0에 가까우면 늘 비슷한 답이, 높을수록 매번 다르고 엉뚱한 답이 나옵니다.\n"
          "보통은 그대로 두세요. 설정에 없으면 모델 파일의 기본값을 씁니다.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "top-p"), "top-p", "float",
          "다음 글자를 고를 때 확률이 높은 후보만 남기는 기준입니다. 확률을 높은 순서대로 더해 가서 이 비율(0~1)이 되면 자릅니다.\n"
          "예: 0.9면 상위 후보를 합쳐 90%가 될 때까지만 봅니다. 요청이 따로 지정하지 않았을 때 쓰는 기본값입니다.",
          None, lo=0, hi=1, step=0.01),
    Field(("models", 0, "top-k"), "top-k", "int",
          "확률이 높은 상위 k개 후보만 남기고 다음 글자를 고릅니다(0 = 끄기).\n"
          "요청이 따로 지정하지 않았을 때 쓰는 기본값입니다.", None, lo=0, hi=1024),
    Field(("models", 0, "min-p"), "min-p", "float",
          "가장 확률이 높은 후보의 확률에 이 비율(0~1)을 곱한 값보다 낮은 후보는 버립니다.\n"
          "top-p 대신 자주 쓰는 방법입니다. 요청이 따로 지정하지 않았을 때 쓰는 기본값입니다.",
          None, lo=0, hi=1, step=0.01),
    Field(("models", 0, "presence-penalty"), "반복 패널티", "float",
          "한 번이라도 나온 토큰(글자 조각)에 고정으로 벌점을 줘서 같은 말이 반복되지 않게 합니다. 0 = 끄기.\n"
          "너무 크면 꼭 필요한 반복까지 막아 문장이 어색해질 수 있습니다.\n"
          "빈도 패널티(나온 횟수만큼), 재반복 패널티(곱셈)와는 다른 방식입니다.",
          None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "frequency-penalty"), "빈도 패널티", "float",
          "나온 횟수가 많을수록 더 강하게 벌점을 줘서 반복을 줄입니다(0 = 끄기).\n"
          "반복 패널티(한 번이라도 나오면 고정 벌점)와는 방식이 다릅니다.", None, lo=-2, hi=2, step=0.05),
    Field(("models", 0, "repetition-penalty"), "재반복 패널티", "float",
          "이미 나온 토큰은 확률을 나눠서 반복되지 않게 합니다(곱셈 방식). 1.0 = 끄기.\n"
          "0보다 커야 합니다. 너무 크면 코드·표처럼 일부러 반복해야 하는 내용까지 망가질 수 있습니다.\n"
          "반복 패널티와는 별개입니다.", None, lo=0, hi=2, step=0.05),
    Field(("models", 0, "penalty-last-n"), "패널티 적용 범위", "int",
          "위 반복 패널티를 매길 때 얼마나 최근의 토큰까지 거슬러 볼지 정합니다(0~4096, 기본 64).", None, lo=0, hi=4096),
    Field(SEED_PATH, "시드", "line",
          "무작위 값을 만드는 씨앗(난수 시드)입니다. 시드가 같고 요청도 같으면 늘 같은 답이 나옵니다.\n"
          "비우면 요청 기본값(매번 랜덤)을 씁니다. 0은 '0번 시드'라는 고정 값이지 랜덤이 아닙니다.\n"
          "저장할 때 비어 있으면 설정 파일에서 seed 항목을 지웁니다.", None),
    # ---- 모델: 추론(생각) ----
    Field(("models", 0, "reasoning-budget-tokens"), "생각 토큰 한도", "int",
          "답변하기 전에 '생각(추론)'에 쓸 수 있는 토큰(글자 조각)의 최대값입니다. 0 = 제한 없음.\n"
          "제한이 없으면 '답변 공간'(auto, 기본값)이 답변용 공간을 알아서 확보하며 생각 길이를 조절합니다.\n"
          "요청이 직접 생각 예산을 지정하면 그 값이 우선합니다.",
          0, lo=0, hi=1048576, step=256),
    Field(("models", 0, "reasoning-effort"), "생각 강도", "line",
          "요청이 생각의 강도를 따로 지정하지 않았을 때 쓰는 기본값입니다(모델마다 low/medium/high/xhigh 등).\n"
          "0.10.0부터 Qwen4는 /v1/models에서 xhigh가 가장 높은 값으로 표시됩니다(max 요청도 계속 허용).\n"
          "비우면 모델 기본값을 씁니다.", None),
    Field(("models", 0, "answer-room"), "답변 공간", "line",
          "생각을 끝내고 답변을 쓰는 데 남겨 둘 출력 토큰 수입니다. auto = 자동, 숫자 = 고정(0 = 없음).\n"
          "auto(기본값)는 생각 길이를 조절해 답변할 공간을 확보합니다.", "auto"),
    Field(("models", 0, "thinking-max-codeblocks"), "생각 코드블록 수", "int",
          "생각하는 동안 완성된 코드블록(```)이 이 개수에 이르면 생성을 멈추고 답변으로 넘어갑니다. 0 = 끄기.\n"
          "코드 초안을 끝없이 반복해 쓰는 무한 루프를 막는 안전장치입니다. 공식 예시는 6~8개.",
          None, lo=0, hi=1048576),
    Field(("models", 0, "thinking-loop-tokens"), "생각 반복 한도", "int",
          "생각하는 동안 같은 토큰이 이 횟수만큼 연속으로 나오면 생성을 끝냅니다. 0 = 끄기.", None, lo=0, hi=1024),
    # ---- 모델: 런타임(유휴·이미지 캐시·문법) ----
    Field(("models", 0, "idle-unload"), "유휴 시 내리기(초)", "int",
          "이 시간(초) 동안 요청이 없으면 모델을 메모리에서 내려 그래픽카드 메모리(VRAM)를 다른 프로그램이 쓸 수 있게 합니다.\n"
          "0 = 끄기. 내려간 모델은 다음 요청 때 다시 올려야 해서 첫 답변이 느립니다.", None, lo=0, hi=86400, step=60),
    Field(("models", 0, "idle-sleep"), "유휴 절전(초)", "int",
          "이 시간(초) 동안 요청이 없으면 그래픽카드 메모리(VRAM)를 비우고 컴퓨터 메모리(RAM)는 그대로 둔 채 잠듭니다.\n"
          "다음 요청이 오면 몇 초 안에 깨어납니다. Linux 전용. 0 = 끄기.", None, lo=0, hi=86400, step=60),
    Field(("models", 0, "media-cache"), "이미지 캐시", "check",
          "이미지 입력(vision=dynamic)에서 예전에 본 이미지는 다시 계산하지 않고, 저장해 둔 결과(임베딩)를 재사용합니다.", False),
    Field(("models", 0, "vision-cache-mib"), "미디어 캐시(MiB)", "int",
          "처리한 이미지·동영상의 결과(임베딩)를 서버가 컴퓨터 메모리(RAM)에 얼마나(MiB) 보관할지 정합니다"
          "(비전 인코더별, 엔진 기본 1024). 0.11.0 신규.\n"
          "0 = 쓴 뒤 바로 버림. 긴 동영상을 다시 보낼 일이 있으면 전체 크기보다 크게 잡으세요.\n"
          "'이미지 캐시'(media-cache)를 켜면 검증을 통과한 데이터도 이 RAM에 더해집니다.\n"
          "GUI에 0으로 보여도 설정에 항목이 없으면 기본 1024가 적용됩니다.", None, lo=0, hi=1048576, step=256),
    Field(("models", 0, "grammar"), "문법 강제", "check",
          "도구 호출이나 JSON 같은 정해진 형식의 답을 엔진이 형식 규칙(스키마)에 맞게 강제로 맞춥니다.\n"
          "끄면 엔진이 지원하지 않는 JSON 형식 요청은 400 오류로 거부됩니다.", False),
    Field(("models", 0, "terse"), "간결 블록(terse)", "check",
          "요청이 '간결하게(terse)' 옵션(chat_template_kwargs.terse)을 직접 지정하지 않았을 때 "
          "질문(프롬프트)에 Qwen Sharp 간결 지시문을 자동으로 덧붙입니다. 0.12.0 신규.\n"
          "요청이 terse 값을 직접 주면 그 값이 우선합니다. Qwen4 전용, 기본 꺼짐.", False),
    # ---- 엔진: 메모리 ----
    Field(("engine", "vram-reserve-mib"), "VRAM 예비(MiB)", "int",
          "그래픽카드 메모리(VRAM) 중 모델 계산 준비·임시 데이터·시스템용으로 남겨 둘 양(MiB)입니다.\n"
          "Windows에서는 256MiB보다 작게 잡아도 엔진이 256MiB로 올립니다.\n"
          "너무 크게 잡으면 전문가 캐시(자주 쓰는 계산 조각을 담아 두는 곳)에 쓸 공간이 줄어듭니다.",
          1024, lo=0, hi=4096, step=256),
    Field(("engine", "ram-reserve-mib"), "RAM 여유(MiB)", "int",
          "컴퓨터 메모리(RAM) 중 다른 프로그램을 위해 비워 둘 양(MiB)입니다(공식 기본값 2048).\n"
          "남은 RAM이 이보다 적으면 요청이 최대 30초 기다렸다가 진행하고, 많이 부족하면 실패합니다.\n"
          "0 = 이 보호 기능 끄기.",
          4096, lo=0, hi=32768, step=256),
    Field(("engine", "resident-budget-gib"), "RAM 예산(GiB)", "int",
          "그래픽카드 메모리에 다 못 올린 '전문가'를 컴퓨터 메모리(RAM)에 최대 몇 GiB까지 올려 둘지 정합니다. "
          "자주 쓰는 전문가부터 채웁니다.\n"
          "전문가란 큰 모델(MoE)을 여러 작은 계산 조각으로 나눈 것입니다.\n"
          "이 항목을 설정에 넣지 않으면 엔진이 자동으로 정합니다.\n"
          "너무 크게 잡으면 RAM 부족으로 시작이 거부되거나 경고가 날 수 있습니다.",
          9, lo=0, hi=64),
    Field(EXPERT_CACHE_PATH, "전문가 캐시", "line",
          "그래픽카드 메모리(VRAM)에 항상 올려 둘 '전문가' 조각 수입니다. 전문가는 큰 모델(MoE)을 나눈 작은 계산 조각입니다.\n"
          "비워 두면 auto = 가중치·작업 공간·예비분을 빼고 남는 VRAM에 들어가는 만큼을 올립니다.\n"
          "숫자를 적으면 딱 그 개수만 씁니다(모자라면 시작이 거부됨 — 이 모델은 토큰 1개 처리에 320개가 필요).\n"
          "VRAM을 아끼려면 320(가장 느림)~640처럼 작게 잡으세요. 줄인 만큼 남는 VRAM은 대화 기억(KV)에 돌아갑니다.\n"
          "대신 전문가를 RAM·SSD에서 매 글자마다 읽어야 해서 답변이 느려집니다.", None),
    Field(("engine", "checkpoint-pool-mib"), "체크포인트(MiB)", "int",
          "여러 요청(슬롯)이 함께 쓰는 체크포인트 저장 공간의 크기(MiB)입니다(공식 기본값 4096).\n"
          "체크포인트란 긴 대화를 이어 갈 때 돌아올 수 있게 중간 상태를 저장해 두는 것입니다.\n"
          "공간이 꽉 차면 오래된 것부터 지워집니다.\n"
          "너무 작게 잡으면 시작이 멈출 수 있습니다.",
          2048, lo=128, hi=16384, step=256),
    Field(PEER_RESERVE_PATH, "보조 GPU 예비", "line",
          "0.9.0부터: 보조 카드(peer)마다 전문가·질문 작업 공간 뒤에 남겨 둘 그래픽카드 메모리(VRAM) 양입니다.\n"
          "숫자 하나면 모든 보조 카드에 같은 값, '1024, 2048'처럼 쉼표로 쓰면 GPU 순서대로 카드마다 다르게 정합니다.\n"
          "화면 표시에 쓰는 카드를 보조 카드로 쓸 때는 더 크게 잡으세요. 비우면 기본값입니다.", None),
    Field(("engine", "mmap-experts"), "전문가 mmap", "check",
          "전문가(큰 모델을 나눈 작은 계산 조각)를 컴퓨터 메모리(RAM)에 복사하지 않고, 디스크의 모델 파일을 직접 읽어 쓰는 방식(mmap)입니다.\n"
          "0.12.0부터 Mistral 5 Nano도 지원합니다(Qwen3.8-Flash-Next·Qwen4-35B-A3B 포함). "
          "Mistral 5 Nano는 그래픽카드에 올린 부분은 고정하고 나머지만 파일에서 읽습니다.\n"
          "서버를 다시 시작한 뒤 첫 요청은 파일을 불러오느라 느리니 벤치마크에서는 빼세요.", False),
    # ---- 엔진: 프로필 ----
    Field(PROFILE_PATH, "프로필 파일", "line",
          "어떤 전문가를 그래픽카드 메모리(VRAM)에 올렸는지 '배치 기록'을 저장해 둘 파일 경로입니다.\n"
          "다음 시작 때 이 기록을 참고해 더 빨리 올립니다.\n"
          "0.12.0부터 DeepSeek 4.1도 지원하며, DeepSeek에서는 직접 지정한 expert-profile이 저장 파일보다 우선합니다.\n"
          "data/profiles 폴더의 .prof 파일 중에서 고릅니다. 폴더 밖 파일은 찾아보기로 고를 수 있습니다.", None),
    Field(("engine", "expert-profile-save-every"), "프로필 저장(분)", "int",
          "0.9.0부터: 배우고 있는 전문가 배치를 몇 분마다 저장할지 정합니다(공식 기본값 10분).\n"
          "저장은 마지막 요청이 끝난 뒤에 합니다. 0이면 서버를 끌 때만 저장합니다.",
          10, lo=0, hi=1440),
    # ---- 엔진: 연산·I/O ----
    Field(("engine", "prefill-cpu-share"), "프롬프트 CPU 비율", "float",
          "긴 질문(프롬프트)을 읽는 동안 컴퓨터 CPU가 전문가 계산을 얼마나 거들지 정합니다(0~1, 공식 기본값 0.6).\n"
          "지원하는 모델에서만 쓰입니다.", 0.50, lo=0, hi=1, step=0.05),
    Field(("engine", "pool-workers"), "CPU 작업 수", "int",
          "CPU가 전문가 계산을 거들 때 쓸 작업 수(워커 수)입니다.\n"
          "너무 많으면 메모리 대역폭을 나눠 써서 오히려 느려질 수 있습니다.\n"
          "0.12.0부터 엔진 기본값은 CPU 종류에 맞춰 첫 답변 구간에서 더 빠른 수를 자동으로 고릅니다"
          "(고성능·저전력 코어가 섞인 CPU는 코어별로, 하이퍼스레딩 CPU는 물리·논리 코어를 비교).\n"
          "이 항목을 설정에 넣지 않을 때만 엔진 자동값이 쓰입니다.",
          4, lo=1, hi=16),
    Field(("engine", "pool-affinity"), "CPU 코어 선택", "combo",
          "0.12.0부터: CPU 작업 수를 자동으로 정할 때 어떤 코어를 셀지 고릅니다(기본 auto).\n"
          "auto = 고성능 코어(P-코어)와 저전력 코어(E-코어) 모두(고정 안 함), p-cores = 고성능 코어만 사용, "
          "all = 물리 코어 전체.\n"
          "계산에서 운영체제용 코어 1개는 뺍니다. 비우면 auto입니다.",
          "auto", ("auto", "p-cores", "all")),
    Field(("engine", "ple-io"), "n-gram 읽기", "combo",
          "n-gram 표(자주 나오는 구절을 미리 찾아 두는 표)를 어떻게 읽을지 고릅니다.\n"
          "direct = SSD에서 바로 읽음(기본). ram = 시작할 때 컴퓨터 메모리(RAM)에 올려 둠.\n"
          "오래된 회전식 하드디스크(HDD)에서는 ram을 권장합니다.",
          "direct", ("direct", "ram")),
    Field(("engine", "stall-seconds"), "무응답 제한(초)", "int",
          "엔진이 이 시간(초) 동안 아무 반응(토큰, 질문 읽기, 예측 확인)이 없으면 멈춘 것으로 보고 종료합니다(기본 60초).\n"
          "SSD에서 전문가를 읽는 긴 질문은 시간이 더 걸릴 수 있어, 그럴 때는 값을 늘리세요.",
          300, lo=30, hi=3600),
    # ---- 엔진: 대화·다중 카드 ----
    Field(("engine", "conversation-idle-seconds"), "대화 유지(초)", "int",
          "0.9.0부터: 이 시간(초) 동안 이어지지 않은 대화는 그래픽카드 메모리(VRAM)에서 내립니다(기본 0 = 내리지 않음).\n"
          "RAM이나 디스크 캐시가 받아 줄 수 있으면 그쪽으로 옮기고, 아니면 버립니다. 그만큼 대화 기억과 전문가 캐시 공간이 돌아옵니다.\n"
          "내려진 대화는 다음 요청 때 질문을 다시 읽어야 해서 느려집니다.",
          0, lo=0, hi=86400, step=60),
    Field(("engine", "conversation-cache-page-lock"), "대화 페이지 고정", "combo",
          "RAM에 잠시 대기시킨 대화의 메모리를 다른 프로그램이 가져가지 못하게 '고정'할지 정합니다(기본 on). 0.11.0 신규.\n"
          "off = 고정을 끕니다. 대화 캐시는 계속 동작하지만 운영체제가 이 메모리를 디스크(스왑)로 내보낼 수 있습니다. "
          "Windows에서 페이지 고정이 오히려 느린 PC에 권합니다.", None, ("on", "off")),
    Field(("engine", "conversation-cache-park-mode"), "디스크 저장 방식", "combo",
          "대화를 디스크 저장 공간(conversation-cache-disk-mib, 이 도구에는 없는 항목)으로 옮길 때의 저장 방식입니다. 0.11.0 신규.\n"
          "auto(기본) = RAM이 이미지를 못 담거나 받지 못할 때는 대화에서 바로 디스크에 기록하고, 그 외에는 전체를 RAM에 올린 뒤 기록.\n"
          "stream = 가능한 곳마다 대화에서 바로 흘려서(스트리밍) 기록. image = 예전 방식(항상 전체를 RAM에 먼저 올림).",
          None, ("auto", "stream", "image")),
    Field(("engine", "late-edit-checkpoint"), "수정용 체크포인트", "check",
          "긴 글을 읽은 뒤 끝부분을 고쳐 다시 물을 때를 대비해, 한 단계 이전 체크포인트(중간 저장점)를 하나 더 남깁니다. 0.12.0 신규.\n"
          "조건: 슬롯 1개 + 여유 체크포인트 1개 + RAM/디스크 대화 계층 사용 안 함.\n"
          "Mistral 5 Nano는 prompt-cache-root 1~256의 완료된 질문 경로를, "
          "Muse Glimmer 1.5는 카드 1장에서 kv-resident=host이고 prompt-cache-every가 꺼져 있을 때 마지막 완료 구간을 씁니다.", False),
    Field(("engine", "no-prompt-split"), "프롬프트 분할", "check",
          "0.9.0부터: 보조 카드(peer) 모드에서 보조 카드가 긴 질문(프롬프트) 읽기를 맡지 않게 합니다.\n"
          "긴 질문은 메인 카드만 읽는 대신, 보조 카드는 전문가 계산은 계속 맡습니다.\n"
          "peer 모드를 쓰지 않으면 효과가 없습니다.", False),
    Field(("engine", "draft-vocab"), "예측기 어휘", "line",
          "0.9.0부터: 예측 장치(드래프터)가 다음 글자를 고를 때 점수를 매길 후보 목록입니다.\n"
          "none = 전체 어휘. Inkling 2 Mini·Mistral 5 Nano는 id 텍스트 목록을, "
          "Qwen4-35B-A3B는 int32 id 목록을 받습니다(변환기 --draft-vocab 형식).\n"
          "팩에 맞는 목록이 아니면 시작이 거부될 수 있습니다. 비우면 기본값입니다.", None),
    # ---- 서버: 연결 ----
    Field(("server", "host"), "서버 주소", "line",
          "서버가 접속을 받을 주소입니다.\n"
          "127.0.0.1 = 이 컴퓨터에서만 접속할 수 있습니다.\n"
          "0.0.0.0 = 같은 네트워크의 다른 기기에서도 접속할 수 있게 열립니다. API 키 없이 쓰면 안 됩니다.", "127.0.0.1"),
    Field(("server", "port"), "포트", "int",
          "서버가 쓰는 번호(포트)입니다. 포트는 컴퓨터 안에서 프로그램을 구분하는 번호입니다. 8080이 기본이며, "
          "다른 프로그램이 쓰고 있으면 바꾸면 됩니다.", 8080, lo=1, hi=65535),
    Field(("server", "open"), "브라우저 열기", "check",
          "서버를 시작할 때 상태 페이지를 브라우저로 자동으로 엽니다.", True),
    Field(("server", "log-colors"), "로그 색상", "combo",
          "0.12.0 신규. 서버 콘솔 로그에 색을 입힐지 고릅니다.\n"
          "auto(기본) = 터미널이면 색을 쓰고, 색을 지원하지 않는 환경(TERM=dumb, NO_COLOR)이면 끔. "
          "on = 항상 색, off = 끔.\n"
          "환경 변수 BASALT_LOG_COLORS보다 이 설정이 우선합니다.",
          "auto", ("auto", "on", "off")),
    Field(("server", "web-host"), "웹 주소", "line",
          "0.8.0부터: 웹 페이지를 별도 포트로 분리했을 때 쓰는 페이지 전용 주소입니다.\n"
          "'웹 포트'를 넣지 않으면 이 값은 무시되며, '웹 포트'만 넣으면 127.0.0.1에서 접속을 받습니다.", None),
    Field(("server", "web-port"), "웹 포트", "int",
          "0.8.0부터: 웹 페이지를 API와 별도의 포트로 분리합니다. 0이면 분리하지 않습니다.\n"
          "분리하면 웹 페이지·상태 화면·모델 제어(내리기 등)만 이 포트로 가고, API(/v1 등)는 기존 포트 그대로입니다.\n"
          "'포트'(서버 포트)와 다른 번호여야 합니다.", None, lo=0, hi=65535),
    Field(LISTEN_FD_PATH, "리슨 FD", "int",
          "0.11.0 신설. 이미 열려 있는 네트워크 연결 번호(소켓 FD)로 API를 받게 합니다"
          "(systemd의 소켓 활성화처럼 시스템이 먼저 연결을 열어 둔 경우). Linux 전용이며 Windows에서는 쓰지 마세요.\n"
          "'웹 포트'는 이와 별개로 자기 포트를 씁니다. 0(기본) = 끔.", None, lo=0, hi=4096),
    # ---- 서버: 대기열·풀 ----
    Field(("server", "max-loaded-models"), "동시 모델 수", "int",
          "0.8.0부터: 한 번에 메모리에 올려 둘 수 있는 모델 수입니다(기본 1). 0이면 넣지 않은 것으로 봅니다.\n"
          "2 이상으로 하려면 서로 다른 그래픽카드를 쓰는 모델이 2개 이상 설정돼 있어야 하고, 그럴 때만 시작됩니다.\n"
          "모델이 하나만 설정돼 있으면 1로 두세요.", 1, lo=0, hi=16),
    Field(("server", "max-queue"), "대기 상한", "int",
          "0.8.0부터: 모델 차례를 기다리는 요청의 최대 수입니다. 0 = 제한 없음(기본).\n"
          "이 수를 넘겨 들어온 요청은 곧바로 429 오류(너무 많은 요청)로 거부됩니다.", 0, lo=0, hi=100000),
    Field(("server", "queue-timeout"), "대기 시간(초)", "float",
          "0.8.0부터: 요청이 모델 차례를 기다릴 수 있는 최대 시간(초)입니다. 0 = 제한 없음(기본).\n"
          "시간이 지난 요청은 503 오류(일시적으로 처리 불가)로 거부됩니다.", 0.0, lo=0, hi=86400, step=1, decimals=1),
    Field(("server", "pool-spread"), "풀 부하 분산", "check",
          "0.9.0부터: 같은 모델을 여러 그래픽카드나 여러 프로세스로 나눠 쓸 때(풀), "
          "세션 ID가 없는 새 요청을 가장 한가한 쪽으로 보냅니다(앞부분이 같은 긴 질문은 그쪽 우선).\n"
          "끄면 기본인 '캐시 우선'(이미 비슷한 대화가 있는 쪽으로 보냄)으로 동작합니다.", False),
    # ---- 서버: 기타 ----
    Field(("server", "health-loading"), "로딩 응답", "line",
          "모델을 올리는 동안 /health(서버 상태를 알려 주는 주소)가 무엇을 답할지 정합니다: 200(기본) 또는 503.\n"
          "앞단의 프록시가 200을 '준비 완료'로 받아들이는 환경이면 503을 권장합니다. 비우면 기본값입니다.", None),
    Field(("server", "totals-file"), "누계 파일", "line",
          "서버를 다시 시작해도 요청 수·토큰 사용량 누계를 유지할 파일 경로입니다.\n"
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
