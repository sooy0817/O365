# Langfuse 검증 운영안

## 실행 환경

프로젝트는 Python 3.12를 사용한다.

```powershell
py -m pip --python .venv install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

`requirements.txt`는 직접 의존성, `requirements.lock.txt`는 재현 가능한 전체 설치 버전이다.

## Langfuse 설정

기본값은 비활성화다. 키가 없거나 `LANGFUSE_ENABLED=false`이면 모든 tracing 코드는 no-op으로 동작한다.

```dotenv
LANGFUSE_ENABLED=true
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_TRACING_ENVIRONMENT=development
LANGFUSE_CAPTURE_CONTENT=false
LANGFUSE_ID_SALT=private-random-value
```

`LANGFUSE_CAPTURE_CONTENT=false`에서는 요청 본문과 LangChain callback 상세 trace를 보내지 않고 Router 결과, fallback 여부, payload type 같은 최소 메타데이터만 전송한다. 개발용 fixture와 Tool 선택까지 상세히 확인할 때만 `true`로 설정한다.

다음 정보는 항상 마스킹한다.

- access token 및 refresh token
- link code
- Authorization 값
- client secret
- 이메일 주소

사용자와 대화 식별자는 원문 대신 salt가 적용된 SHA-256 일부 값으로 전송한다.

## Router fixture 검증

```powershell
.\.venv\Scripts\python.exe -m scripts.trace_router_fixtures
```

`tests/fixtures/routing_cases.json`의 12개 사례를 실제 Router 모델로 실행한다. 종료 코드가 0이고 `12/12 passed`여야 한다.

## Calendar smoke test

기본 메시지는 읽기 전용인 `오늘 일정 알려줘`다. `--link-code`를 생략하면 가장 최근에 연결된 인증 세션을 사용한다.

```powershell
.\.venv\Scripts\python.exe -m scripts.trace_calendar_smoke
```

특정 인증 세션을 사용하려면 다음처럼 실행한다.

```powershell
.\.venv\Scripts\python.exe -m scripts.trace_calendar_smoke --link-code YOUR_CODE
```

## 정식 Dataset 승격 기준

아래 조건을 만족한 뒤 Router fixture를 Langfuse 정식 Dataset/Experiment로 승격한다.

1. Router fixture가 3회 연속 12/12를 통과한다.
2. Calendar 읽기 시나리오가 20회 이상 잘못된 fallback 없이 동작한다.
3. 오늘·내일·이번 주·특정 날짜·완료·미완료 일정 payload가 계약을 유지한다.
4. 일정 생성 시 승인 전에 생성 Tool이 호출되는 사례가 0건이다.
5. Router 및 Calendar trace에서 미마스킹된 인증정보가 발견되지 않는다.

정식 Dataset에는 입력 메시지, 활성 도메인, 기대 도메인, 기대 Tool, 기대 payload type을 저장한다. 실제 access token, link code, 사용자 ID 및 일정 본문은 저장하지 않는다.

## 2026-06-23 기준 검증 결과

- 첫 Router 실제 실행: 11/12 통과
- 발견한 문제: `응, 진행해줘`가 GENERAL로 분류됨
- 자연어 승인 판별기를 적용한 뒤에도 Router fixture: 12/12 통과
- 실제 `오늘 일정 알려줘`: Calendar Router/Agent/Tool 전체 경로 성공
- Langfuse 원격 전송: 프로젝트 키 미설정으로 보류
