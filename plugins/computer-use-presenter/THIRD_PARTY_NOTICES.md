# 외부 구성요소 안내

이 폴더에는 아래 실행 환경과 라이브러리의 설치 파일을 포함하지 않는다. [MIT 라이선스](LICENSE)는 Computer Use Presenter 자체 코드와 문서에 적용한다. 녹화한 화면, 영상에 쓰인 콘텐츠, 글꼴, 별도 설치한 프로그램의 권리는 각각 확인한다.

| 용도 | 설치 항목과 확인할 문서 |
| --- | --- |
| 실행과 오버레이 | [Python](https://docs.python.org/3/license.html), Windows, .NET Framework 및 시스템 글꼴은 각 설치본의 조건을 따른다. |
| 영상 처리 | [NumPy](https://numpy.org/doc/stable/license.html), [Pillow](https://pillow.readthedocs.io/en/stable/about.html), [opencv-python](https://pypi.org/project/opencv-python/)은 [requirements.txt](requirements.txt)로 별도 설치한다. 설치한 배포본에 포함된 라이브러리와 고지도 확인한다. |
| MP4 인코딩 | 외부 [FFmpeg](https://ffmpeg.org/legal.html) 실행 파일의 libx264 인코더를 사용한다. libx264를 활성화한 빌드를 함께 배포할 계획이라면 GPL 적용 범위, 실제 빌드 옵션, 소스 제공 및 고지 의무를 먼저 검토한다. |

이 목록은 설치 환경을 안내한다. 추후 외부 바이너리나 글꼴을 추가할 때는 해당 버전의 라이선스와 고지 원문을 별도로 확인한다.
