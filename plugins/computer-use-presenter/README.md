# Computer Use Presenter

Gabeujin · Windows 1.3.0-alpha · [MIT License](LICENSE)

Computer Use로 안내할 창 하나를 녹화한다. 시연을 종료하면 마지막 렌더링 설정을 확인한 뒤, 대기 시간을 줄이고 클릭 위치와 입력값을 강조한 세로 또는 가로 MP4 및 시간별 검토 페이지를 만든다. 기본 영상은 로컬에서 만든다. 사용자가 클라우드 음성을 선택하면 대사와 말투 지시가 해당 제공자에게 전송되며 비용이 발생할 수 있다.

## 기본 영상 검증

행동 안내는 클릭할 대상과 대조하고, 결과 설명은 전환이 끝난 화면에 실제로 보이는 문구와 대조한다. 검색 제안·로딩·이전 화면에서 다음 결과를 미리 설명하지 않는다. 결과 자막과 음성은 검토한 화면이 보이는 구간 안에서만 재생한다. 최종 영상에서 각 구간의 시작 직전·시작·끝과 음성을 확인한다. 단어가 같아도 대상·상태·순서·부정 표현이 다르면 수정한다. 기존 녹화는 audit와 moderate에서 단계별 화면 근거(cues)를 등록한 뒤 렌더링한다. 자동 검사는 문구 포함 여부와 프레임·시간을 확인하며, 의미 판단에는 화면 검토가 필요하다.

커서가 화면 가장자리에 가까워지면 확대율과 화면 이동량을 자동으로 줄이고 이동이 끝나면 원래 경로로 부드럽게 복귀한다. 짧은 변이 1,080픽셀인 영상에서는 커서 중심을 기준으로 최소 98픽셀의 여백을 확보한다. 커서가 크면 여백을 늘리고 원본 여백이 부족하면 해당 방향의 여백을 유지한다. 커서 이탈과 확대에 따른 여백 부족은 한 프레임도 허용하지 않는다.

스크롤 방향과 거리를 연속 프레임에서 확인한 경우에만 세로 이동을 보간한다. 배너 가림 구간은 원본 프레임에 가림 처리를 먼저 적용하고 보간을 생략한다. 녹화 알림줄의 경계를 지정하면 내보낼 때 해당 줄을 제거한다. 로컬 음성이 길면 자막 시간을 늘린다.

quality.json에서 클릭 위치와 가림 영역 충돌, 보간 프레임 수를 확인할 수 있다. 음성 영상은 내장 자막과 음성 구간, 통합 음량과 최대 피크를 검사해 accessibility.json에 기록한다. 가릴 배너가 빠졌는지, 안내 내용과 발음이 적절한지는 검토자가 확인한다.

## 빠른 시작

Windows에서 아래 명령으로 설치하고 플러그인 폴더에서 [실행 환경](#처음-사용할-때)을 확인하세요.

```powershell
codex plugin marketplace add Gabeujin/codex-plugins
codex plugin add computer-use-presenter@gabeujin-plugins
```

> 이 창에서 메뉴를 하나씩 클릭하고 각 화면의 기능을 설명하는 가이드 영상을 만들어 주세요.

녹화 시작은 직접 승인하세요. 기본 결과는 커서 이동과 클릭 강조, 한국어 합성 음성, 고대비 자막을 담은 **narrated.mp4**와 SRT·VTT입니다. 원본과 검토 화면에는 가리기 전 내용이 남습니다. [개인정보 및 보관 안내](PRIVACY.md)를 확인하세요.

## 라이선스

Copyright (c) 2026 Gabeujin. 이 패키지의 자체 소스와 문서에는 [MIT 라이선스](LICENSE)를 적용한다. 소프트웨어의 사본 또는 상당 부분을 배포할 때 저작권 및 허가 고지를 보존한다. 녹화 자료와 별도 설치한 구성요소에는 각 권리 조건이 적용된다. [외부 구성요소 안내](THIRD_PARTY_NOTICES.md)를 참고한다.

## 처음 시연할 때

[사용 가이드와 모션 리포트](guide.html)에서 효과를 비교한다. [기능 JSON](runtime/guide.json)은 작업 이력 없이 열 수 있다. MCP stdio 연결 후 다음 요청을 사용한다.

~~~json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"presenter_guide","arguments":{}}}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"presenter_plan","arguments":{"control":"select"}}}
~~~

결과는 result.structuredContent.guide 또는 plan이다. control에는 text, select, radio만 사용한다. 입력값을 보내지 않는다. CLI는 python -B runtime/studio.py guide를 사용한다. 한 글자씩 입력하고 선택 과정을 강조하는 방식이 기본이다. 실제 입력과 클릭은 호스트가 수행한다. 옵션 창에서 바꾼 typing, selection은 다음 시연부터 적용한다. graphic은 현재 영상부터 적용한다. 작업 중인 대화의 맥락은 호스트가 제공하는 범위만 사용한다.

## 녹화와 편집

정상 종료한 녹화에만 확인한 options 전체를 전달한다. 취소한 자료는 남지만 다시 stop을 호출해도 제작할 수 없다. 기존 영상은 해당 버전의 원본과 편집 기록이 온전할 때 revise로 편집한다. 종료 상태가 없는 구형 원본을 새 녹화로 간주하지 않는다.

패널과 기본 폼에서 설정 충돌이 나면 새 폼을 연다. 직접 presenter_apply를 호출할 때는 변경 전 설정을 expected에 넣는다. 설정을 비교하고 교체할 때 사용자 설정 폴더의 빈 잠금 파일을 사용한다. 검토 화면에서는 좌우 방향키로 한 프레임씩 이동한다.

## 녹화 시작과 종료

Windows용 Python의 tkinter가 필요하다. 창을 최대화하고 안전한 동선을 먼저 확인한다. record에서 사용자가 예를 누른 경우에만 녹화한다. 30초 무응답이면 취소한다. stop은 로컬 영상 옵션을 열고 입력이 전혀 없으면 30초 후 표시한 기본값으로 제작한다. 편집 중에는 자동 제작하지 않는다. 명시적으로 채팅 폼을 원하면 stop ID --mcp를 사용한다. 이때 host의 decline은 자동 제작으로 전환하지 않는다.

## 처음 사용할 때

- Windows x64, .NET Framework 4.8, Python 3.11 이상, FFmpeg(libx264)를 준비한다. FFmpeg는 PATH에 두는 것을 권장한다. Windows용 Python에서 `python -m pip install -r requirements.txt`로 영상 의존성을 준비한다. 클라우드 음성 합성에는 인터넷 연결이 필요하다. MCP 설정 서버에는 Python 표준 라이브러리만 필요하다.
- 소스를 수정할 때는 원본 폴더에서 작업한다. 설치 캐시를 직접 고치지 않는다. 개인 마켓플레이스의 plugins 목록에 아래 한 항목을 추가하되 기존 항목을 보존한다. 마켓플레이스 루트의 plugins/computer-use-presenter 폴더에 이 패키지를 둔다.

```json
{"name":"computer-use-presenter","source":{"source":"local","path":"./plugins/computer-use-presenter"},"policy":{"installation":"AVAILABLE","authentication":"ON_INSTALL"},"category":"Productivity"}
```

- Codex에서 로컬 마켓플레이스를 확인하고 `codex plugin add computer-use-presenter@personal`을 실행한다. personal은 실제 마켓 이름에 맞춘다. 새 대화에서 플러그인과 Computer Use를 선택한다. CLI에 화면 제어 도구가 없다면 이미 녹화된 자료의 로컬 편집과 옵션 설정만 사용한다.
- 진단은 `python -B runtime/studio.py build`와 `python -B tests/test_local.py`로 실행한다. 코드를 수정할 때는 녹화나 사용자 설정을 사용하지 않는 합성 테스트부터 실행한다.

## 대화 예시

| 용도 | 예시 요청 | 시작 설정 |
| --- | --- | --- |
| 사용 가이드 | 처음 사용하는 사람에게 입력 순서를 보여 줘 | guide · 1배속 |
| 신입 교육 | OJT 프리셋으로 각 항목을 천천히 보여 줘 | ojt · 0.75배속 |
| 기능 배포 | 이번에 추가된 버튼을 빠르게 소개해 줘 | release · 1.18배속 |
| 제품 소개 | 제품 소개 프리셋으로 화면 이동을 길게 이어 줘 | intro · 0.93배속 |

프리셋은 시작점이다. 요청한 프리셋이 없으면 직전 설정으로 폼을 연다. 저장을 확정하면 열다섯 항목만 갱신한다. 개별 장면과 멘트는 영상마다 따로 조정한다. “두 번째 입력만 0.8배속으로 바꿔 줘”, “4초부터 2초간 왼쪽 입력란을 확대했다가 원래 구도로 돌아와 줘”, “7초에 3초간 멈추고 안내 문구를 넣어 줘”처럼 요청한다.

## 구성과 제한

- [사용 절차](skills/presenter-studio/SKILL.md)와 [데이터 경계](PRIVACY.md)를 함께 읽는다. 설정 변경은 MCP, 화면 제어는 호스트 Computer Use, 녹화와 렌더링은 Windows 로컬 프로세스가 담당한다. MCP 서버는 작업 폴더를 열지 않는다.
- 초기화 방식의 MCP(2025-11-25까지)를 사용한다. 2026-07-28 방식만 사용하는 호스트는 지원하지 않는다. MCP form 지원 시 elicitation/create를 사용한다. 미지원 호스트에서는 MCP Apps 패널, 둘 다 없으면 채팅에서 설정을 확인한다. 호스트마다 표시 형태가 다르다. 별도 연결이 없는 ChatGPT 웹에서는 PC의 로컬 도구를 사용할 수 없다. MCP 설정 서버는 로컬에서만 실행한다.
- 단일 창과 고정된 창 위치를 전제로 한다. 창 이동, 최소화, 보안 화면, 다른 창의 팝업, 혼합 배율에서는 중단 후 확인한다. 녹화는 최대 10분이며 무음이다. 출력 60fps는 편집 효과의 프레임률이다. 캡처는 최대 약 30fps이며 화면이 바뀔 때만 PNG를 쓴다. 고해상도·동영상 화면에서는 저장 공간 사용량에 주의한다.
- 직접 사용한 구성은 Python, NumPy, OpenCV, Pillow, FFmpeg 및 Windows WPF다. 외부 런타임과 바이너리를 동봉하지 않는다. 공개 전 저작권·라이선스 및 타사 구성요소 검토와 새 PC 실기기 테스트가 필요하다.


## 음성 선택

무료 사용 가능 여부를 먼저 확인한다. 로컬 WAV는 001.wav부터 순서대로 준비한다. Gemini는 GEMINI_API_KEY 또는 GOOGLE_API_KEY, OpenAI는 OPENAI_API_KEY를 프로세스 환경에서 읽는다. 비용 및 데이터 전송은 PRIVACY.md를 참고한다.

## 외부 음성 전송과 비용

미리듣기도 비용이 발생할 수 있습니다. 외부 합성은 매번 요청 수, 대사 글자 수, 예상 비용을 입력하고 승인해야 합니다. 같은 작업에서 대사와 모델, 목소리, 말투가 같으면 저장된 음성을 재사용합니다.

플러그인 루트에서 python -B runtime/doctor.py 로 실행 환경을 확인하세요. 첫 문장을 미리 듣거나 본편을 선택하세요. 한도 입력 예시는 2,100,0.05입니다. 이는 요청 2회, 대사 100자, 예상 0.05달러까지 허용합니다. 기본값은 모두 0입니다. 한 번에 최대 100문장, 총 8,000자, 문장당 500자, 예상 10달러로 제한합니다. 추정치는 대사와 말투의 UTF-8 바이트당 0.000001달러에 예상 재생 시간(4자당 1초 올림과 여유 2초)당 초당 0.00045달러를 더합니다. 제공자 요금, 실제 길이, 세금 등으로 청구액이 달라질 수 있습니다. 누적 한도는 제공자 계정에서 별도로 관리하세요. 비용을 허용할 수 없다면 자막이나 WAV 가져오기를 선택하세요.

## 기본 음성과 장면별 배정

첫 설치에서는 Windows 한국어 음성을 사용한다. 내레이션을 끄면 무음 영상과 자막을 만든다. 한국어 음성이 설치되지 않은 경우에도 유료 서비스로 전환하지 않는다. 기존 무음 설정은 유지한다.

플러그인 폴더에서 다음 명령을 실행한다. GUIDE는 story.json과 frames.json이 있는 영상 폴더, PLAN은 영상별 JSON 파일 경로다. init은 기존 설정을 덮어쓰지 않는다.

~~~text
python -B runtime/providers.py init
python -B runtime/providers.py list
python -B runtime/voices.py GUIDE --plan PLAN --check
python -B runtime/voices.py GUIDE --plan PLAN
~~~

사용자 설정은 %LOCALAPPDATA%/ComputerUsePresenter/providers.json에 둔다. 아래 예시처럼 profiles에 항목을 추가한다. windows와 mute는 예약된 이름이다. Windows의 rate는 -10부터 10까지이며 voice를 생략하면 한국어 음성을 찾는다. 외부 서비스의 style은 말투 지시다.

~~~json
{
  "profiles": {
    "slow": {"service":"Windows","rate":-2},
    "guide": {"service":"Gemini","model":"gemini-3.8-flash-tts","voice":"Kore","style":"차분하게 설명하세요."},
    "intro": {"service":"OpenAI","model":"gpt-4o-mini-tts","voice":"marin"},
    "other": {"service":"Compatible","model":"custom-tts","voice":"speaker1","keyEnv":"PRESENTER_COMPATIBLE_DEMO_KEY","estimateMicros":50000}
  }
}
~~~

마지막 예시는 해당 서비스를 실제로 사용할 때만 추가한다. Compatible은 HTTPS /v1/audio/speech에 Bearer 인증과 JSON input, model, voice, instructions, response_format을 받아 WAV를 반환하는 서비스용이다. 전용 환경변수 PRESENTER_COMPATIBLE_DEMO_HOST에는 포트나 경로 없이 신뢰하는 호스트 이름만 등록한다. 같은 접두사의 KEY에만 키를 넣는다. 내장 서비스에도 PRESENTER_OPENAI_ 또는 PRESENTER_GEMINI_로 시작하는 별도 환경변수 이름을 keyEnv에 지정할 수 있다. 키 원문은 저장하지 않는다.

추가 모델은 estimateMicros에 요청당 예상액을 백만분의 1달러 단위로 지정한다. 50000은 0.05달러다. 대사별 기본 추정치와 입력한 값 중 큰 값을 적용한다. 실제 청구액을 보장하지 않는다. 호환 여부와 요금은 서비스별로 확인한다.

영상별 배정표 예시

~~~json
{"default":"windows","steps":{"2":"guide","3":"intro","4":"mute","5":"slow"}}
~~~

실제 단계 번호만 지정한다. 생략한 단계는 default를 따른다. --check는 단계와 시간을 확인하며 합성을 실행하지 않는다. 새 버전은 GUIDE 옆에 생성한다. speech.json에서 발화 시각과 목소리를 확인한다. 시간이 부족한 장면은 자막만 남을 수 있다. 수동 선택과 미리듣기, WAV 가져오기는 --plan PLAN 대신 --choose를 사용한다. 장면 배정은 로컬 CLI와 이를 실행할 수 있는 에이전트에서 지원한다.
