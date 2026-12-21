## 채팅 폼을 지정한 경우에만 영상 옵션 확정

1. --mcp 종료 후 인수 없이 presenter_finish를 호출한다. 사용자가 특정 프리셋으로 시작하라고 한 경우만 preset으로 guide(가이드), ojt(신입 교육), release(기능 배포), intro(제품 소개)를 지정한다. 승인 전에 기본값을 바꾸지 않는다. MCP 호스트가 form을 지원하면 마지막 옵션을 기본값으로 묻는다. 사용자가 직전 설정으로 바로 만들라고 명시하면 presenter_defaults를 사용한다.
2. accepted면 반환된 options를 그대로 적용한다. cancel, decline, 오류는 저장·렌더링 없이 멈춘다. needs_form이면 동일한 preset 인수를 유지해 presenter_panel을 호출하고 실제 제출 전까지 기다린다. 패널에서 확인 후 전달된 설정 또는 presenter_defaults 재조회값을 쓴다. 화면에 패널이 표시되지 않으면 호스트 입력 폼 또는 채팅으로 기존 값과 변경할 값을 받고 사용자 확인 후 presenter_apply에 열한 필드와 저장 전 presenter_defaults로 읽은 기존 설정 사본을 expected로 보낸다. conflict면 새 값을 확인한 뒤 다시 묻는다. 새 요청인지 이전 확정값을 쓰는지 구분한다. 단일 영상 수정은 설정에 저장하지 않는다.
3. 로컬 실행 가능 시 `render ID`에 UTF-8 JSON 표준 입력을 전달한다. 예를 들어 {"options":확정한_전체_옵션,"steps":{"2":{"speed":0.8,"motion":"cinematic","anchor":0.2,"caption":"입력한 내용을 확인해요"}}} 형태다. 입력 객체는 실제 유효한 JSON으로 만들고 셸 문자열에 사용자 문구를 삽입하지 않는다. PowerShell 7의 ConvertTo-Json -Depth 10 -Compress를 이용할 수 있다. 완료 시 영상·검토 페이지·미확인 항목을 보고한다. 도구가 텍스트만 반환해도 화면에 폼이 떴다고 추정하지 않는다.
4. ChatGPT 등 로컬 프로세스가 없는 클라이언트에서는 연결된 설정 도구만 사용한다. 녹화, 파일 접근, 업로드를 시도하지 않는다. 같은 Windows PC의 Codex에서 설정을 읽어 렌더링하도록 안내한다. 서버는 설정 이외의 작업을 수행하지 않는다.

## 대화로 편집하기

- 구간 효과는 revise의 JSON 배열에 {"kind":"graphic","at":2,"seconds":1.5,"effect":"underline"}처럼 넣는다. brackets, underline, orbit, plain 중 선택한다. 현재 프레임의 단계 대상을 따라가며 정지 멘트와 겹치지 않게 한다. 겹치는 그래픽은 마지막 지시가 우선이다. motion.json과 frames.json을 대조한다.

- 카메라 콘티는 revise에 [{"kind":"camera","at":3,"seconds":2,"x":0.3,"y":0.45,"zoom":1.35}]처럼 전달한다. x와 y는 원본 화면의 왼쪽 위부터 측정한 0~1 비율이고 zoom은 1~2다. 지정한 구간의 35% 동안 이동하고 30% 유지 후 35%에 걸쳐 기존 동선으로 돌아온다. 다른 카메라 지시나 기존 정지 구간과 겹치지 않도록 검토한다. 같은 요청 안의 정지 멘트는 카메라 경로가 계산된 후 적용한다.

- 전체 또는 단계별 옵션을 다룬다. speed 0.5~2, motion smooth/cinematic/steady, zoom 1~1.65, transition 0.35~2초, style midnight/ice/mono, dim 0~85%, pointer ripple/dot/none, labels true/false. 입력 강조 위치 anchor는 0~1이며 왼쪽에서 오른쪽으로 이동한다. caption과 anchor는 단계 전용이다. 속도는 시작·마무리와 명시적 정지를 제외한 단계에 적용한다. 단계별 조정은 원본에서 새 버전을 만든다. 이전 조정이 필요한 경우 해당 story.json의 steps를 대조하고 반영한다.
- 검토 단계에서는 review.html과 해당 버전의 frames.json, timeline.json, story.json을 확인한다. `revise ID guide-버전`에 예시처럼 JSON 배열을 표준 입력으로 보낸다. [{"at":4,"seconds":3,"text":"안내 문구","bg":"#C92138","fg":"#FFFFFF","position":"center"}]. top/center/bottom 중 지정한다. 기준 버전 초 또는 0부터 시작하는 프레임 번호÷60을 사용한다. 기존 파일은 덮어쓰지 않는다. 속도를 다시 조정하면 기존 멘트는 원본 시각으로 새 편집본에 재매핑하여 다시 삽입한다. 편집 전후 시간과 실제 결과를 검증한다.
- 영상 파일과 메타데이터에는 화면 및 업무 내용이 포함될 수 있다. 개인 설정에 경로·업무 문구·최근 사용 목록을 적지 않는다. 배포에는 플러그인 코드 폴더만 사용한다.

- 분할 시 최초 클릭 이전의 가장 최근 유효 프레임을 포함한다. 처음과 마지막 화면을 다시 확인한다. 원본을 덮어쓰지 않는다.
- 안내 문구에 첨부, 서류함, 선택, 확정 등 실제 동작을 적는다. 완료를 관찰한 경우에만 마지막 result에 ‘접수 완료’, ‘취소 완료’, ‘저장 완료’처럼 확인된 상태를 짧게 적는다. 민감한 번호를 추가하지 않는다. 미확인 결과는 그대로 기록한다.
- pointer none은 가상 커서를 숨긴다. motion steady는 카메라와 커서 이동을 없앤다. graphic plain은 첨부와 완료 장식을 생략한다. 영상에서 커서 도착과 선택 후 상태를 함께 검토한다.

- 카메라가 이동하는 동안 각 안내의 위치를 자동으로 계산한다. presenter_panel에서 강조 모양을 선택하고 cursorSize(0.6~1.8), travel(0.9~2), curve(0~0.45)를 조절한다. 그래픽은 관찰한 문맥과 행동 문구로 구분한다. 오류·주의·승인 화면은 실제 관찰한 상태를 context에 명시한다.
